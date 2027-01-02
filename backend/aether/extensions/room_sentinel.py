"""Room Sentinel (`room-sentinel.aext`): watches a phone camera in the home network and says when a person comes.

Pictures live only in memory and never leave this computer. The addresses are checked here, not in the page: only
devices in the local network are allowed, a name is resolved and checked before every connection, and the connection
goes to exactly the checked address, without redirects or a proxy.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import quote, unquote, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from aether.config.secrets import SecretStore
from aether.database.sqlite_store import SQLiteStore

EXTENSION_ID = "room-sentinel"
MODEL_FILE = "model/person.onnx"
SETTING_CONFIG = "extensions.room_sentinel.config"
# An address may contain a password, so both are kept with the API keys and not in SQLite.
_ADDRESS_SECRETS = {"camera_url": "room_sentinel_camera_url", "webhook_url": "room_sentinel_webhook_url"}
_HIDDEN = "•••"

PHRASES = {"pl": "Ktoś idzie.", "en": "Someone is coming."}
CONFIRMING_FRAMES = 2
MAX_HISTORY = 10
MAX_BACKOFF_SECONDS = 30.0
_CONNECT_SECONDS = 4.0
_READ_SECONDS = 5.0
_MAX_PICTURE_BYTES = 8 * 1024 * 1024
# The page asks for every next picture; without that nothing is encoded for it.
_PREVIEW_WANTED_SECONDS = 3.0

_LAN = tuple(ipaddress.ip_network(net) for net in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12", "127.0.0.1/32"))
_LOCAL_NAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+local")
_PORTS = {"http": 80, "https": 443, "rtsp": 554}

_logger = logging.getLogger("aether.extensions.room_sentinel")


class SentinelError(ValueError):
    """The request cannot be done, or the camera does not work; the message is shown to the user."""


# --- addresses -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LanAddress:
    scheme: str
    host: str
    port: int
    path: str
    user: str | None = None
    password: str | None = field(default=None, repr=False)

    def url(self, host: str, *, credentials: bool = False) -> str:
        login = ""
        if credentials and self.user is not None:
            login = quote(self.user, safe="") + (f":{quote(self.password, safe='')}" if self.password else "") + "@"
        return f"{self.scheme}://{login}{host}:{self.port}{self.path}"


def parse_lan_url(url: str, schemes: tuple[str, ...]) -> LanAddress:
    """Accept only a device in the home network: a private IPv4 address, 127.0.0.1 or a ``.local`` name."""
    text = url.strip()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as exc:
        raise SentinelError("Nieprawidłowy adres.") from exc
    if parts.scheme not in schemes:
        raise SentinelError(f"Adres musi zaczynać się od {' albo '.join(f'{scheme}://' for scheme in schemes)}.")
    if re.search(r"[\s\\\x00-\x1f\x7f]", text) or port == 0:
        raise SentinelError("Nieprawidłowy adres.")
    host = (parts.hostname or "").lower()
    if not _is_lan_ip(host) and not _LOCAL_NAME.fullmatch(host):
        raise SentinelError(
            "Dozwolone są tylko urządzenia w sieci domowej: 192.168.x.x, 10.x.x.x, od 172.16.x.x do 172.31.x.x, "
            "127.0.0.1 albo nazwa z końcówką .local."
        )
    return LanAddress(
        scheme=parts.scheme,
        host=host,
        port=port or _PORTS[parts.scheme],
        path=(parts.path or "/") + (f"?{parts.query}" if parts.query else ""),
        user=unquote(parts.username) if parts.username is not None else None,
        password=unquote(parts.password) if parts.password is not None else None,
    )


def _is_lan_ip(host: str) -> bool:
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        return False
    return any(address in network for network in _LAN)


def resolve_lan(host: str) -> str:
    """The address to connect to. A ``.local`` name that points outside the home network is refused."""
    if _is_lan_ip(host):
        return host
    try:
        found = {str(item[4][0]) for item in socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)}
    except OSError as exc:
        raise SentinelError("Nie znaleziono urządzenia o tej nazwie w sieci domowej.") from exc
    if not found or not all(_is_lan_ip(address) for address in found):
        raise SentinelError("Ta nazwa wskazuje adres spoza sieci domowej, więc połączenie zostało zablokowane.")
    return min(found)


def _without_password(url: str) -> str:
    login = urlsplit(url).netloc.rpartition("@")[0]
    user, colon, _ = login.partition(":")
    return url.replace(f"//{login}@", f"//{user}:{_HIDDEN}@", 1) if colon else url


def _client(**options: Any) -> httpx.Client:
    # A proxy from the environment would carry the request outside the home network.
    return httpx.Client(trust_env=False, follow_redirects=False, **options)


# --- settings and requests -----------------------------------------------------------------------


class SentinelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    camera_url: str = Field(default="", max_length=500)
    webhook_url: str = Field(default="", max_length=500)
    confidence: float = Field(default=0.55, ge=0.3, le=0.9)
    cooldown: int = Field(default=20, ge=5, le=120)
    fps: int = Field(default=2, ge=1, le=5)
    phrase: str = Field(default="", max_length=120)  # empty: PHRASES in the language of the interface
    speak_in_dnd: bool = False
    silent: bool = False
    clear_snapshot: bool = True


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StatusOp(_Op):
    op: Literal["status"]


class ConfigOp(_Op):
    op: Literal["config"]
    config: SentinelConfig


class StartOp(_Op):
    op: Literal["start"]
    camera: str = Field(..., max_length=300)  # as shown in the question, so the consent cannot reach another camera


class StopOp(_Op):
    op: Literal["stop"]


class FrameOp(_Op):
    op: Literal["frame"]
    after: int = Field(default=0, ge=0)
    preview: bool = True


class ClearOp(_Op):
    op: Literal["clear"]


class SentinelArgs(BaseModel):
    """Arguments of the ``room_sentinel`` action."""

    model_config = ConfigDict(extra="forbid")

    request: StatusOp | ConfigOp | StartOp | StopOp | FrameOp | ClearOp = Field(..., discriminator="op")


# --- finding people ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Person:
    confidence: float
    box: tuple[float, float, float, float]  # left, top, right, bottom as parts of the picture


class PersonDetector:
    """NanoDet-Plus on the CPU. It knows 80 kinds of objects; only the first one, a person, is ever read."""

    SIZE = 416
    STRIDES = (8, 16, 32)

    def __init__(self, model: Path | None = None, *, session: Any = None) -> None:
        if session is None:
            import onnxruntime  # type: ignore[import-untyped]

            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 2
            options.log_severity_level = 3
            assert model is not None
            session = onnxruntime.InferenceSession(model.read_bytes(), options, providers=["CPUExecutionProvider"])
        self._session = session

    def find(self, image: Any, threshold: float) -> list[Person]:
        """People in a BGR picture, the most certain first."""
        import cv2
        import numpy as np

        height, width = image.shape[:2]
        scale = self.SIZE / max(height, width)
        inner = (max(1, round(width * scale)), max(1, round(height * scale)))
        canvas = np.zeros((self.SIZE, self.SIZE, 3), np.float32)
        canvas[: inner[1], : inner[0]] = cv2.resize(image, inner, interpolation=cv2.INTER_AREA)
        canvas = (canvas - (103.53, 116.28, 123.675)) / (57.375, 57.12, 58.395)
        tensor = canvas.astype(np.float32).transpose(2, 0, 1)[None]
        outputs = self._session.run(None, {self._session.get_inputs()[0].name: tensor})
        scores = {out.shape[1]: out[0] for out in outputs if out.shape[2] == 80}
        sides = {out.shape[1]: out[0] for out in outputs if out.shape[2] == 32}

        boxes: list[list[float]] = []
        certain: list[float] = []
        for stride in self.STRIDES:
            columns = self.SIZE // stride
            person = scores[columns**2][:, 0]
            for index in np.flatnonzero(person >= threshold):
                # The distance to each side is given as a distribution over 0-7 strides.
                spread = sides[columns**2][index].reshape(4, 8)
                chance = np.exp(spread - spread.max(axis=1, keepdims=True))
                left, top, right, bottom = (chance / chance.sum(axis=1, keepdims=True)) @ np.arange(8) * stride
                x = (index % columns) * stride + (stride - 1) / 2
                y = (index // columns) * stride + (stride - 1) / 2
                boxes.append([float(x - left), float(y - top), float(left + right), float(top + bottom)])
                certain.append(float(person[index]))
        if not boxes:
            return []

        def part(value: float, whole: int) -> float:
            return round(min(1.0, max(0.0, value / whole)), 4)

        kept = np.asarray(cv2.dnn.NMSBoxes(boxes, certain, threshold, 0.6)).flatten()
        people = [
            Person(
                round(certain[i], 3),
                (
                    part(boxes[i][0], inner[0]), part(boxes[i][1], inner[1]),
                    part(boxes[i][0] + boxes[i][2], inner[0]), part(boxes[i][1] + boxes[i][3], inner[1]),
                ),
            )
            for i in kept
        ]  # fmt: skip
        return sorted(people, key=lambda found: -found.confidence)


class AlertGate:
    """A person must be seen in consecutive pictures, and alerts keep a distance in time."""

    def __init__(self) -> None:
        self._in_a_row = 0
        self._last = float("-inf")

    def forget_pictures(self) -> None:
        self._in_a_row = 0

    def update(self, seen: bool, now: float, cooldown: float) -> bool:
        self._in_a_row = self._in_a_row + 1 if seen else 0
        if self._in_a_row < CONFIRMING_FRAMES or now - self._last < cooldown:
            return False
        self._last = now
        return True


# --- cameras -------------------------------------------------------------------------------------


class Camera(Protocol):
    def frames(self) -> Iterator[Callable[[], Any]]:
        """Every picture as it comes, not decoded yet: most of them are skipped."""
        ...

    def interrupt(self) -> None:
        """Called from another thread: the connection ends at once, or before the next picture."""
        ...


def split_mjpeg(chunks: Iterator[bytes]) -> Iterator[bytes]:
    """JPEG pictures from a multipart stream, by Content-Length when the camera gives it."""
    data = b""
    for chunk in chunks:
        data += chunk
        while (start := data.find(b"\xff\xd8")) >= 0:
            length = re.search(rb"content-length:\s*(\d{1,9})", data[:start], re.IGNORECASE)
            if length:
                end = start + int(length[1])
            else:
                mark = data.find(b"\xff\xd9", start + 2)
                end = mark + 2 if mark >= 0 else len(data) + 1
            if end - start > _MAX_PICTURE_BYTES:
                raise SentinelError("Kamera wysyła za duże obrazy.")
            if len(data) < end:
                break
            yield data[start:end]
            data = data[end:]
        if len(data) > _MAX_PICTURE_BYTES + 65536:
            raise SentinelError("Kamera wysyła za duże obrazy.")


class MjpegCamera:
    def __init__(self, address: LanAddress, *, transport: httpx.BaseTransport | None = None) -> None:
        self._address = address
        self._transport = transport
        self._socket: socket.socket | None = None
        self._interrupted = False

    def frames(self) -> Iterator[Callable[[], Any]]:
        address = self._address
        login = httpx.BasicAuth(address.user, address.password or "") if address.user is not None else None
        timeout = httpx.Timeout(_READ_SECONDS, connect=_CONNECT_SECONDS)
        with (
            _client(timeout=timeout, transport=self._transport) as client,
            client.stream(
                "GET", address.url(resolve_lan(address.host)), auth=login,
                headers={"Host": f"{address.host}:{address.port}", "User-Agent": "AETHER"},
            ) as answer,
        ):  # fmt: skip
            stream = answer.extensions.get("network_stream")
            self._socket = stream.get_extra_info("socket") if stream is not None else None
            if self._interrupted:
                return
            if answer.status_code == 401:
                raise SentinelError("Kamera wymaga loginu i hasła: http://login:hasło@adres:port/video")
            if answer.status_code != 200:
                raise SentinelError(f"Kamera odpowiedziała błędem {answer.status_code}. Sprawdź adres.")
            if "multipart" not in answer.headers.get("content-type", ""):
                raise SentinelError("Pod tym adresem nie ma strumienia MJPEG. W IP Webcam adres kończy się na /video.")
            for picture in split_mjpeg(answer.iter_bytes()):
                yield lambda picture=picture: _decode_jpeg(picture)

    def interrupt(self) -> None:
        self._interrupted = True
        if self._socket is not None:
            try:
                self._socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # already closed


def _decode_jpeg(picture: bytes) -> Any:
    import cv2
    import numpy as np

    return cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR)


class RtspCamera:
    def __init__(self, address: LanAddress) -> None:
        self._address = address
        self._interrupted = False

    def frames(self) -> Iterator[Callable[[], Any]]:
        import cv2

        url = self._address.url(resolve_lan(self._address.host), credentials=True)
        limits = [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, int(_CONNECT_SECONDS * 1000),
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, int(_READ_SECONDS * 1000),
        ]  # fmt: skip
        capture = cv2.VideoCapture(url, cv2.CAP_FFMPEG, limits)
        try:
            if not capture.isOpened():
                raise SentinelError("Nie udało się otworzyć strumienia RTSP. Sprawdź adres, login i hasło.")
            while not self._interrupted and capture.grab():
                yield lambda: capture.retrieve()[1]
        finally:
            capture.release()

    def interrupt(self) -> None:
        self._interrupted = True


def open_camera(address: LanAddress) -> Camera:
    return RtspCamera(address) if address.scheme == "rtsp" else MjpegCamera(address)


# --- the watch -----------------------------------------------------------------------------------


@dataclass(slots=True)
class _Detection:
    id: int
    at: float
    confidence: float
    jpeg: bytes | None

    def view(self) -> dict[str, Any]:
        picture = base64.b64encode(self.jpeg).decode("ascii") if self.jpeg else None
        return {"id": self.id, "at": self.at, "confidence": self.confidence, "jpeg": picture}


@dataclass(slots=True)
class _Run:
    """One period of watching. After ``stop`` is set nothing of it may be shown, said or sent."""

    address: LanAddress
    detector: Any
    stop: threading.Event = field(default_factory=threading.Event)
    camera: Camera | None = None
    thread: threading.Thread | None = None


def _snapshot(image: Any, person: Person) -> bytes | None:
    """The person in a violet frame with some of the room around, so a distant one can be seen in a small picture."""
    import cv2

    height, width = image.shape[:2]
    left, right = (round(x * width) for x in person.box[::2])
    top, bottom = (round(y * height) for y in person.box[1::2])
    tall = min(height, max(round((bottom - top) * 1.4), height // 3))
    wide = min(width, max(round((right - left) * 1.4), tall * 16 // 9))
    x = min(max(0, (left + right - wide) // 2), width - wide)
    y = min(max(0, (top + bottom - tall) // 2), height - tall)
    part = image[y : y + tall, x : x + wide].copy()
    line = max(1, wide // 160)
    cv2.rectangle(part, (left - x, top - y), (right - x, bottom - y), (232, 117, 146), line)  # #9275E8 in BGR
    return _encode(part, 480)


def _encode(image: Any, width: int) -> bytes | None:
    import cv2

    if image.shape[1] > width:
        size = (width, round(image.shape[0] * width / image.shape[1]))
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    done, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 72])
    return data.tobytes() if done else None


class RoomSentinel:
    def __init__(
        self,
        store: SQLiteStore,
        secrets: SecretStore,
        *,
        model_path: Callable[[], Path | None],
        speak: Callable[[str, str], None],
        quiet: Callable[[], bool],
        language: Callable[[], str],
        voice_enabled: Callable[[], bool] = lambda: True,
        camera: Callable[[LanAddress], Camera] = open_camera,
        detector: Callable[[Path], Any] = PersonDetector,
        webhook_transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._store = store
        self._secrets = secrets
        self._model_path = model_path
        self._speak = speak
        self._quiet = quiet
        self._language = language
        self._voice_enabled = voice_enabled
        self._open = camera
        self._new_detector = detector
        self._webhook_transport = webhook_transport
        self._clock = clock
        self._changed = threading.Condition()
        self._run: _Run | None = None
        self._state: Literal["off", "connecting", "watching", "reconnecting"] = "off"
        self._error: str | None = None
        self._webhook_error: str | None = None
        self._config: SentinelConfig | None = None
        self._history: list[_Detection] = []  # newest first
        self._alert: _Detection | None = None
        self._next_id = 0
        self._frame: dict[str, Any] | None = None
        self._seq = 0
        self._preview_until = float("-inf")

    # -- settings ----------------------------------------------------------------------------

    def config(self) -> SentinelConfig:
        if self._config is None:
            try:
                saved = json.loads(self._store.get_setting(SETTING_CONFIG) or "{}")
                addresses = {name: self._secrets.get_secret(secret) or "" for name, secret in _ADDRESS_SECRETS.items()}
                self._config = SentinelConfig(**saved | addresses)
            except (ValueError, TypeError, ValidationError):
                self._config = SentinelConfig()
        return self._config

    def save(self, new: SentinelConfig) -> None:
        old = self.config()
        addresses = {}
        for name, schemes in (("camera_url", ("http", "rtsp")), ("webhook_url", ("http", "https"))):
            url, before = getattr(new, name).strip(), getattr(old, name)
            # The page never gets a saved password, so it sends back the marker.
            if before and url == _without_password(before):
                url = before
            if url:
                parse_lan_url(url, schemes)
                if f":{_HIDDEN}@" in url:
                    raise SentinelError("Po zmianie adresu wpisz hasło jeszcze raz.")
            addresses[name] = url
        new = new.model_copy(update=addresses | {"phrase": " ".join(new.phrase.split())})
        for name, secret in _ADDRESS_SECRETS.items():
            if addresses[name] and addresses[name] != getattr(old, name):
                self._secrets.set_secret(secret, addresses[name])
            elif not addresses[name] and getattr(old, name):
                self._secrets.delete_secret(secret)
        self._store.set_setting(SETTING_CONFIG, new.model_dump_json(exclude=set(_ADDRESS_SECRETS)))
        self._config = new
        if new.camera_url != old.camera_url:
            self.stop()  # the consent was given for the other camera
        if new.clear_snapshot:
            with self._changed:
                for item in self._history:
                    if item is not self._alert:
                        item.jpeg = None

    def delete_data(self) -> None:
        """Called when the extension is removed together with its data."""
        self.stop(clear=True)
        for name, secret in _ADDRESS_SECRETS.items():
            if getattr(self.config(), name):
                self._secrets.delete_secret(secret)
        self._store.set_setting(SETTING_CONFIG, "{}")
        self._config = None

    # -- requests of the page ----------------------------------------------------------------

    def handle(self, args: SentinelArgs) -> dict[str, Any]:
        match args.request:
            case ConfigOp(config=config):
                self.save(config)
            case StartOp(camera=camera):
                self.start(camera)
            case StopOp():
                self.stop()
            case ClearOp():
                self.clear()
            case FrameOp(after=after, preview=preview):
                return self._next_frame(after) if preview else self._brief()
        return self.status()

    def camera_host(self) -> str:
        """Where the watch would connect; shown in the question about consent."""
        url = self.config().camera_url
        if not url:
            raise SentinelError("Najpierw podaj adres kamery.")
        address = parse_lan_url(url, ("http", "rtsp"))
        return f"{address.host}:{address.port}"

    def status(self) -> dict[str, Any]:
        config = self.config()
        shown = {name: _without_password(getattr(config, name)) for name in _ADDRESS_SECRETS}
        with self._changed:
            history = [item.view() for item in self._history]
        return self._brief() | {
            "config": config.model_dump() | shown,
            "camera": self.camera_host() if config.camera_url else None,
            "history": history,
            "voice_enabled": self._voice_enabled(),
        }

    def _brief(self) -> dict[str, Any]:
        with self._changed:
            return {
                "state": self._state, "error": self._error, "webhook_error": self._webhook_error,
                # Changes when a detection or its picture comes or goes; then the page asks for the whole history.
                "marks": [[item.id, item.jpeg is not None] for item in self._history],
            }  # fmt: skip

    def _next_frame(self, after: int, *, timeout: float = 1.0) -> dict[str, Any]:
        with self._changed:
            self._preview_until = self._clock() + _PREVIEW_WANTED_SECONDS
            fresh = lambda: self._frame is not None and self._frame["seq"] != after  # noqa: E731
            self._changed.wait_for(lambda: fresh() or self._run is None, timeout)
            frame = self._frame if fresh() else None
        return self._brief() | {"frame": frame}

    # -- alerts for the Orb ------------------------------------------------------------------

    def wait_for_alert(self, shown: int, *, timeout: float = 5.0) -> dict[str, Any]:
        """Answers as soon as there is another alert than the one on the screen, or none any more."""
        with self._changed:
            different = lambda: (self._alert.id if self._alert else 0) != shown  # noqa: E731
            if self._run is not None:
                self._changed.wait_for(lambda: different() or self._run is None, timeout)
            return {"watching": self._run is not None, "alert": self._alert.view() if self._alert else None}

    def close_alert(self, alert_id: int) -> None:
        with self._changed:
            if self._alert is not None and self._alert.id == alert_id:
                if self.config().clear_snapshot:
                    self._alert.jpeg = None
                self._alert = None
                self._changed.notify_all()

    def clear(self) -> None:
        """Forget every detection and every picture."""
        with self._changed:
            self._history = []
            self._alert = None
            self._changed.notify_all()

    # -- start and stop ----------------------------------------------------------------------

    def check_start(self, camera: str) -> None:
        if camera != self.camera_host():
            raise SentinelError("Adres kamery zmienił się. Spróbuj jeszcze raz.")

    def start(self, camera: str) -> None:
        self.check_start(camera)
        address = parse_lan_url(self.config().camera_url, ("http", "rtsp"))
        model = self._model_path()
        if model is None or not model.is_file():
            raise SentinelError("Brakuje modelu wykrywania osób. Zainstaluj to rozszerzenie ponownie.")
        try:
            detector = self._new_detector(model)
        except ImportError as exc:
            raise SentinelError("Brakuje modułu wykrywania obrazu (onnxruntime lub OpenCV) w środowisku AETHER.") from exc
        except Exception as exc:
            _logger.warning("Person model could not be loaded: %s", type(exc).__name__)
            raise SentinelError("Nie udało się wczytać modelu wykrywania osób. Zainstaluj to rozszerzenie ponownie.") from exc
        run = _Run(address, detector)
        run.thread = threading.Thread(target=self._watch, args=(run,), name="aether-room-sentinel", daemon=True)
        with self._changed:
            self.stop()
            self._run = run
            self._state, self._error, self._webhook_error = "connecting", None, None
        run.thread.start()

    def stop(self, *, clear: bool = False, wait: float = 0.0) -> None:
        """Break the connection now. With ``clear`` (Kill-Switch) also forget all pictures and detections."""
        with self._changed:
            run, self._run = self._run, None
            self._state, self._error, self._frame = "off", None, None
            if run is not None:
                run.stop.set()
            self._changed.notify_all()
        if clear:
            self.clear()
        if run is not None:
            if run.camera is not None:
                run.camera.interrupt()
            if wait and run.thread is not None:
                run.thread.join(wait)

    # -- the thread --------------------------------------------------------------------------

    def _set_state(self, run: _Run, state: Literal["watching", "reconnecting"], error: str | None = None) -> None:
        with self._changed:
            if self._run is run:
                self._state, self._error = state, error
                self._changed.notify_all()

    def _watch(self, run: _Run) -> None:
        gate = AlertGate()
        backoff = 1.0
        while not run.stop.is_set():
            camera = run.camera = self._open(run.address)
            error = "Kamera przerwała połączenie."
            pictures = camera.frames()
            try:
                due = float("-inf")
                gate.forget_pictures()
                first = True
                for decode in pictures:
                    if run.stop.is_set():
                        return
                    if first:
                        first, backoff = False, 1.0
                        self._set_state(run, "watching")
                    now = self._clock()
                    if now < due:
                        continue
                    due = now + 1 / self.config().fps
                    image = decode()
                    if image is not None:
                        self._look(run, gate, image, now)
            except SentinelError as exc:
                error = str(exc)
            except httpx.TimeoutException:
                error = "Kamera nie odpowiada. Sprawdź, czy telefon jest w sieci Wi-Fi."
            except httpx.HTTPError:
                error = "Nie udało się połączyć z kamerą. Sprawdź adres i czy aplikacja w telefonie działa."
            except Exception as exc:
                # Without the message: it could contain the address with a password.
                _logger.warning("Room Sentinel: %s while watching", type(exc).__name__)
                error = "Nie udało się odczytać obrazu z kamery."
            finally:
                pictures.close()  # type: ignore[attr-defined]
            self._set_state(run, "reconnecting", error)
            run.stop.wait(backoff)
            backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)

    def _look(self, run: _Run, gate: AlertGate, image: Any, now: float) -> None:
        config = self.config()
        people = run.detector.find(image, config.confidence)
        preview = _encode(image, 640) if now < self._preview_until else None
        alarm = gate.update(bool(people), now, config.cooldown)
        snapshot = _snapshot(image, people[0]) if alarm else None
        with self._changed:
            if run.stop.is_set():
                return
            if preview:
                self._seq += 1
                self._frame = {
                    "seq": self._seq,
                    "jpeg": base64.b64encode(preview).decode("ascii"),
                    "people": [{"confidence": person.confidence, "box": person.box} for person in people],
                }
            if alarm:
                if self._alert is not None and config.clear_snapshot:
                    self._alert.jpeg = None
                self._next_id += 1
                self._alert = _Detection(self._next_id, time.time(), people[0].confidence, snapshot)
                self._history = [self._alert, *self._history][:MAX_HISTORY]
            self._changed.notify_all()
        if alarm:
            self._announce(run, config)

    def _announce(self, run: _Run, config: SentinelConfig) -> None:
        language = "en" if self._language() == "en" else "pl"
        phrase = config.phrase or PHRASES[language]
        if config.webhook_url:
            threading.Thread(
                target=self._send_webhook, args=(run, config.webhook_url, phrase), name="aether-sentinel-webhook", daemon=True
            ).start()
        if config.silent or not self._voice_enabled() or (self._quiet() and not config.speak_in_dnd):
            return
        if run.stop.is_set():
            return
        try:
            self._speak(phrase, language)
        except Exception as exc:
            _logger.warning("Room Sentinel could not speak: %s", type(exc).__name__)

    def _send_webhook(self, run: _Run, url: str, phrase: str) -> None:
        """Only words, never the picture. The headers are the ones of ntfy: low priority makes no sound."""
        error = None
        try:
            address = parse_lan_url(url, ("http", "https"))
            target = address.url(resolve_lan(address.host))
            login = httpx.BasicAuth(address.user, address.password or "") if address.user is not None else None
            if run.stop.is_set():
                return
            with _client(timeout=_CONNECT_SECONDS, transport=self._webhook_transport) as client:
                answer = client.post(
                    target, content=f"{phrase} ({time.strftime('%H:%M:%S')})".encode(), auth=login,
                    headers={
                        "Host": f"{address.host}:{address.port}", "User-Agent": "AETHER", "Title": "AETHER Room Sentinel",
                        "Priority": "low", "Content-Type": "text/plain; charset=utf-8",
                    },
                    extensions={"sni_hostname": address.host},
                )  # fmt: skip
            if not answer.is_success:
                error = f"Webhook odpowiedział błędem {answer.status_code}."
        except SentinelError as exc:
            error = str(exc)
        except (httpx.HTTPError, OSError):
            error = "Webhook nie odpowiada."
        with self._changed:
            if self._run is run:
                self._webhook_error = error

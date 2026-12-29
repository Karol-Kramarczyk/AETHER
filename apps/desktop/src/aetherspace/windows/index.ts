import { ChatIcon, ClipboardIcon, ClockIcon, GaugeIcon, PenIcon } from "../../components/icons";
import { AetherSpaceWindowRegistry } from "../registry";
import { BoardWindow } from "./BoardWindow";
import { CardWindow } from "./CardWindow";
import { HudWindow } from "./HudWindow";
import { SystemWindow } from "./SystemWindow";
import { TimerWindow } from "./TimerWindow";

export function createDefaultRegistry(): AetherSpaceWindowRegistry {
  return new AetherSpaceWindowRegistry()
    .register({
      id: "hud",
      title: "AETHER",
      label: "AETHER",
      icon: ChatIcon,
      defaultSize: { width: 380, height: 380 },
      minSize: { width: 300, height: 280 },
      component: HudWindow,
    })
    .register({
      id: "board",
      title: "Tablica",
      label: "Tablica",
      icon: PenIcon,
      defaultSize: { width: 600, height: 440 },
      minSize: { width: 340, height: 280 },
      seeThrough: true,
      component: BoardWindow,
    })
    .register({
      id: "timer",
      title: "Timer",
      label: "Timer",
      icon: ClockIcon,
      defaultSize: { width: 400, height: 350 },
      minSize: { width: 320, height: 280 },
      component: TimerWindow,
    })
    .register({
      id: "system",
      title: "Monitor systemu",
      label: "System",
      icon: GaugeIcon,
      defaultSize: { width: 340, height: 330 },
      minSize: { width: 280, height: 240 },
      component: SystemWindow,
    })
    .register({
      id: "card",
      title: "Schowek i dokument",
      label: "Schowek",
      icon: ClipboardIcon,
      defaultSize: { width: 380, height: 340 },
      minSize: { width: 300, height: 260 },
      component: CardWindow,
    });
}

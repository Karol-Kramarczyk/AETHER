const TEXT_EXTENSIONS = [".txt", ".md", ".pdf", ".docx", ".csv", ".json", ".log"];
const CODE_EXTENSIONS = [".py", ".js", ".ts", ".tsx", ".rs", ".cpp", ".c", ".html", ".css", ".sql"];
const IMAGE_EXTENSIONS = [".png", ".jpg", ".jpeg", ".webp"];
export const DOCUMENT_EXTENSIONS = [...TEXT_EXTENSIONS, ...CODE_EXTENSIONS, ...IMAGE_EXTENSIONS];
export const MAX_DOCUMENT_BYTES = 10 * 1024 * 1024;

export type FileKind = "image" | "code" | "document";
/** What to do with a dropped file; `index` leads to the folders searched by /ask-docs. */
export type DropIntent = "ocr" | "summarize" | "find_bugs" | "explain" | "question" | "index";
export type FolderDropAction = "largest" | "organize" | "index";

const STANDARD_FOLDERS: Record<string, string> = {
  downloads: "Pobrane",
  pobrane: "Pobrane",
  desktop: "Pulpit",
  pulpit: "Pulpit",
  documents: "Dokumenty",
  dokumenty: "Dokumenty",
};

/** Recognize standard user folder names dropped onto the chat (Downloads/Pobrane, Desktop/Pulpit, Documents/Dokumenty). */
export function standardFolderLabel(name: string): string | null {
  return STANDARD_FOLDERS[name.trim().toLowerCase()] ?? null;
}

/** Detect when a dropped DataTransfer item is a directory rather than an individual file. */
export function isLikelyDroppedFolder(file: File, isDirectoryEntry = false): boolean {
  if (isDirectoryEntry) {
    return true;
  }
  return !file.type && file.size === 0 && !/\.[a-z0-9]{1,10}$/i.test(file.name);
}

export function fileKind(name: string): FileKind {
  const has = (list: string[]) => list.some((ext) => name.toLowerCase().endsWith(ext));
  return has(IMAGE_EXTENSIONS) ? "image" : has(CODE_EXTENSIONS) ? "code" : "document";
}

/** Quick client-side check; the backend validates again, including blocked secret files. */
export function documentFileError(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!DOCUMENT_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return `Nieobsługiwany typ pliku. Dozwolone: ${DOCUMENT_EXTENSIONS.join(", ")}.`;
  }
  if (file.size > MAX_DOCUMENT_BYTES) {
    return "Plik jest za duży. Limit to 10 MB.";
  }
  return file.size === 0 ? "Plik jest pusty." : null;
}

export function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Nie udało się odczytać pliku."));
    reader.onload = () => {
      const url = String(reader.result);
      resolve(url.slice(url.indexOf(",") + 1));
    };
    reader.readAsDataURL(file);
  });
}

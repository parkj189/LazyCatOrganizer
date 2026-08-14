export function basename(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

export function dirname(path: string): string {
  const parts = path.split(/[\\/]/);
  parts.pop();
  return parts.join("\\");
}

// Ports of ui/confirm_dialog.py's validation helpers, kept word-for-word
// equivalent so the same input is accepted/rejected the same way.

export function formatSize(numBytes: number): string {
  let size = numBytes;
  const units = ["B", "KB", "MB", "GB"];
  for (let i = 0; i < units.length; i++) {
    const unit = units[i];
    if (size < 1024 || unit === "GB") {
      return unit === "B" ? `${size.toFixed(0)} B` : `${size.toFixed(1)} ${unit}`;
    }
    size /= 1024;
  }
  return `${size.toFixed(1)} TB`;
}

const ILLEGAL_NAME_CHARS = new Set(['<', '>', ':', '"', '|', '?', '*']);
const RESERVED_NAMES = new Set([
  "CON", "PRN", "AUX", "NUL",
  ...Array.from({ length: 9 }, (_, i) => `COM${i + 1}`),
  ...Array.from({ length: 9 }, (_, i) => `LPT${i + 1}`),
]);

// Checks ONE path segment (no separators) for Windows-illegal characters,
// reserved device names, or a trailing dot/space. Returns a human-readable
// reason it's invalid, or null if it's fine.
export function illegalNameReason(segment: string): string | null {
  if ([...segment].some((ch) => ILLEGAL_NAME_CHARS.has(ch))) {
    return 'can\'t contain any of: < > : " | ? *';
  }
  if (segment !== segment.replace(/[ .]+$/, "")) {
    return "can't end with a space or a period";
  }
  if (RESERVED_NAMES.has(segment.split(".")[0].toUpperCase())) {
    return `"${segment}" is a reserved Windows name`;
  }
  return null;
}

// Turns user-typed text like "Finance/Invoices" into a safe backslash-joined
// relative path with one or more nested segments (so a brand-new folder can
// itself contain a brand-new subfolder). Returns null if empty or if it
// tries to escape the parent.
export function normalizeNewFolderPath(raw: string): string | null {
  const trimmed = raw.trim().replace(/^[/\\]+|[/\\]+$/g, "");
  if (!trimmed) return null;
  const parts = trimmed.split(/[/\\]+/).filter(Boolean);
  if (parts.length === 0 || parts.some((p) => p === "." || p === "..")) return null;
  return parts.join("\\");
}

// A folder *rename* is a single new name, not a path. Returns "" (no
// rename), the clean name, or null if invalid (contains a path separator).
export function normalizeRename(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  if (trimmed.includes("/") || trimmed.includes("\\") || trimmed === "." || trimmed === "..") {
    return null;
  }
  return trimmed;
}

export function normCasePath(path: string): string {
  return path.trim().replace(/\/+$|\\+$/, "").toLowerCase();
}

export function joinPath(parent: string, relative: string): string {
  const trimmedParent = parent.replace(/[/\\]+$/, "");
  return `${trimmedParent}\\${relative}`;
}

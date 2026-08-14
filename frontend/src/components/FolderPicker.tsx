import { useMemo, useState } from "react";

interface FolderPickerProps {
  candidates: string[];
  value: string;
  onChange: (value: string) => void;
}

// Shows the candidate starting from whichever path segment the user is
// currently (possibly partway through) typing, dropping the ancestor
// segments they've already typed past - e.g. typing "C:\Users\you"
// shows "...\you\...", not the full "C:\Users\you\...". With
// nothing typed yet, falls back to just the last segment ("...\Documents")
// so the list is still readable before you've typed anything. Full path is
// always in the title tooltip regardless.
function displayLabel(path: string, query: string): string {
  const pathSegments = path.split(/[\\/]+/).filter(Boolean);
  const trimmedQuery = query.trim();
  const querySegments = trimmedQuery ? trimmedQuery.split(/[\\/]+/).filter(Boolean) : [];
  // Segments before the one currently being typed (the last query segment
  // may still be incomplete, so it doesn't count as "already typed past").
  const typedDepth = Math.max(0, querySegments.length - 1);
  const depth = typedDepth > 0 && typedDepth < pathSegments.length ? typedDepth : Math.max(0, pathSegments.length - 1);
  if (depth === 0) return path;
  return `...\\${pathSegments.slice(depth).join("\\")}`;
}

// Port of confirm_dialog.py's _build_folder_picker: a text entry that
// filters a list of candidate folders as you type, or lets you pick one
// from the list directly.
export default function FolderPicker({ candidates, value, onChange }: FolderPickerProps) {
  const [focused, setFocused] = useState(false);

  const query = value.trim();

  const matches = useMemo(() => {
    const lowerQuery = query.toLowerCase();
    const filtered = lowerQuery ? candidates.filter((c) => c.toLowerCase().includes(lowerQuery)) : candidates;
    return filtered.slice(0, 30);
  }, [candidates, query]);

  return (
    <div className="folder-picker">
      <input
        type="text"
        className="folder-picker__input"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => window.setTimeout(() => setFocused(false), 150)}
        placeholder="Type or pick a folder..."
      />
      {focused && matches.length > 0 && (
        <ul className="folder-picker__list">
          {matches.map((path) => (
            <li key={path}>
              <button
                type="button"
                className="folder-picker__option"
                title={path}
                onMouseDown={(e) => {
                  e.preventDefault();
                  onChange(path);
                }}
              >
                {displayLabel(path, query)}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

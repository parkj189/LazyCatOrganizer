import { useEffect, useState } from "react";
import type { HistoryEntry } from "../types";
import { basename } from "../utils";

const ACTION_LABELS: Record<string, string> = {
  moved: "Moved",
  deleted: "Deleted",
  skipped: "Skipped",
  failed: "Failed",
  undone: "Undone",
};

interface HistoryPanelProps {
  refreshKey: number;
}

export default function HistoryPanel({ refreshKey }: HistoryPanelProps) {
  const [entries, setEntries] = useState<HistoryEntry[]>([]);
  const [undoable, setUndoable] = useState<HistoryEntry | null>(null);
  const [undoing, setUndoing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const fetchHistory = () => {
      // window.pywebview.api is injected asynchronously - it isn't
      // guaranteed to exist yet on first mount, only after pywebview fires
      // "pywebviewready". Calling it too early throws and (since this runs
      // in an effect on the app's very first render) crashes the whole tree.
      if (!window.pywebview?.api) return;
      window.pywebview.api.get_history(10).then((result) => {
        if (cancelled) return;
        setEntries(result.entries);
        setUndoable(result.undoable);
      });
    };
    if (window.pywebview?.api) {
      fetchHistory();
    } else {
      window.addEventListener("pywebviewready", fetchHistory, { once: true });
    }
    return () => {
      cancelled = true;
      window.removeEventListener("pywebviewready", fetchHistory);
    };
  }, [refreshKey]);

  const handleUndo = () => {
    setUndoing(true);
    window.pywebview.api.undo().finally(() => {
      setUndoing(false);
      window.pywebview.api.get_history(10).then((result) => {
        setEntries(result.entries);
        setUndoable(result.undoable);
      });
    });
  };

  if (entries.length === 0) {
    return (
      <div className="history-panel history-panel--empty">
        <p>Nothing organized yet.</p>
      </div>
    );
  }

  return (
    <div className="history-panel">
      {undoable && (
        <button
          type="button"
          className="btn btn--secondary history-panel__undo"
          disabled={undoing}
          onClick={handleUndo}
        >
          Undo last move
        </button>
      )}
      <ul className="history-panel__list">
        {entries.map((entry) => (
          <li key={`${entry.original_path}-${entry.timestamp}`} className="history-panel__item">
            <span className="history-panel__item-label">{ACTION_LABELS[entry.action] ?? entry.action}</span>
            <span className="history-panel__item-name" title={entry.original_path}>
              {basename(entry.original_path)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

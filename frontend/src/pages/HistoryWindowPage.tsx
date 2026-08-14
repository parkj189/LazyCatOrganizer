import { useEffect, useState } from "react";
import type { HistoryEntry } from "../types";
import { basename } from "../utils";

const ACTION_LABELS: Record<string, string> = {
  moved: "Moved",
  deleted: "Deleted",
  skipped: "Skipped",
  undone: "Undone",
  failed: "Failed",
};

function formatTimestamp(ts: string): string {
  return ts.slice(0, 19).replace("T", " ");
}

// Full port of ui/history_window.py into a normal (non-panel) window page.
export default function HistoryWindowPage() {
  const [entries, setEntries] = useState<HistoryEntry[]>([]);
  const [undoable, setUndoable] = useState<HistoryEntry | null>(null);
  const [undoing, setUndoing] = useState(false);
  const [error, setError] = useState("");

  const refresh = () => {
    window.pywebview.api.get_history(50).then((result) => {
      setEntries(result.entries);
      setUndoable(result.undoable);
    });
  };

  useEffect(() => {
    if (window.pywebview?.api) {
      refresh();
    } else {
      window.addEventListener("pywebviewready", refresh, { once: true });
      return () => window.removeEventListener("pywebviewready", refresh);
    }
  }, []);

  const handleUndo = () => {
    if (!undoable) return;
    setError("");
    setUndoing(true);
    window.pywebview.api
      .undo()
      .then((result) => {
        if (result.status === "failed") {
          setError(`Undo failed: ${result.error ?? "unknown error"}`);
          return;
        }
        refresh();
      })
      .finally(() => setUndoing(false));
  };

  return (
    <div className="window-page">
      <h1>Recent Activity</h1>
      <p className="window-page__subtitle">Everything LazyCatOrganizer has done to your downloads.</p>

      <div className="table-surface">
        <table className="history-table">
          <thead>
            <tr>
              <th>Time</th>
              <th>File</th>
              <th>Action</th>
              <th>Location</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((entry) => (
              <tr key={`${entry.original_path}-${entry.timestamp}`}>
                <td>{formatTimestamp(entry.timestamp)}</td>
                <td title={entry.original_path}>{basename(entry.original_path)}</td>
                <td>{ACTION_LABELS[entry.action] ?? entry.action}</td>
                <td title={entry.destination ?? entry.original_path}>
                  {entry.destination ?? entry.original_path}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="window-page__footer">
        <p className="window-page__status">
          {undoable
            ? `Can undo: ${basename(undoable.original_path)}`
            : "Nothing to undo (Recycle Bin moves must be restored from Explorer)"}
        </p>
        <button type="button" className="btn btn--secondary" disabled={!undoable || undoing} onClick={handleUndo}>
          Undo Last Move
        </button>
      </div>
      {error && <p className="suggestion-card__error">{error}</p>}
    </div>
  );
}

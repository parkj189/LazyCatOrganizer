import { useEffect, useRef, useState } from "react";
import type { DuplicatesEvent } from "../pywebview";
import type { DuplicateGroups } from "../types";

type ScanState = "scanning" | "done" | "failed";

// Full port of ui/duplicates_window.py into a normal (non-panel) window page.
export default function DuplicatesWindowPage() {
  const [scanState, setScanState] = useState<ScanState>("scanning");
  const [groups, setGroups] = useState<DuplicateGroups>({});
  const [seenCount, setSeenCount] = useState(0);
  const [errorMessage, setErrorMessage] = useState("");
  const groupsRef = useRef(groups);
  groupsRef.current = groups;

  const startScan = () => {
    setScanState("scanning");
    setSeenCount(0);
    window.pywebview.api.find_duplicates();
  };

  useEffect(() => {
    // Register the listener before triggering the scan, so a fast scan
    // can never finish and push its result before anything is listening -
    // the same race the panel's HistoryPanel hit with pywebviewready.
    window.onDuplicatesEvent = (event: DuplicatesEvent) => {
      if (event.type === "scan_progress") {
        setSeenCount(event.seen_count ?? 0);
      } else if (event.type === "scan_done") {
        setGroups(event.groups ?? {});
        setScanState("done");
      } else if (event.type === "scan_failed") {
        setErrorMessage(event.error ?? "Unknown error");
        setScanState("failed");
      }
    };
    if (window.pywebview?.api) {
      startScan();
    } else {
      window.addEventListener("pywebviewready", startScan, { once: true });
    }
    return () => {
      window.onDuplicatesEvent = undefined;
      window.removeEventListener("pywebviewready", startScan);
    };
    // Intentionally mount-only: startScan is re-created each render but
    // only needs to run once here; Rescan calls it directly via the button.
  }, []);

  const handleDelete = (path: string) => {
    window.pywebview.api.delete_duplicate_file(path).then((result) => {
      if (result.error) {
        setErrorMessage(`Couldn't delete ${path}: ${result.error}`);
        return;
      }
      setGroups(result.groups ?? {});
    });
  };

  const groupEntries = Object.entries(groups).sort(([, a], [, b]) =>
    a[0].split(/[\\/]/).pop()!.localeCompare(b[0].split(/[\\/]/).pop()!)
  );
  const totalFiles = groupEntries.reduce((sum, [, paths]) => sum + paths.length, 0);

  let status: string;
  if (scanState === "scanning") {
    status = seenCount > 0 ? `Scanning... ${seenCount.toLocaleString()} files checked so far` : "Scanning your folders for duplicates...";
  } else if (scanState === "failed") {
    status = `Scan failed: ${errorMessage}`;
  } else if (groupEntries.length > 0) {
    status = `Found ${groupEntries.length} set(s) of duplicates, ${totalFiles} files total.`;
  } else {
    status = "No duplicates found.";
  }

  return (
    <div className="window-page">
      <div className="window-page__header-row">
        <h1>Duplicate Files</h1>
        <button type="button" className="btn btn--secondary" disabled={scanState === "scanning"} onClick={startScan}>
          Rescan
        </button>
      </div>
      <p className={scanState === "failed" ? "suggestion-card__error" : "window-page__subtitle"}>{status}</p>

      <div className="table-surface duplicates-list">
        {scanState === "done" && groupEntries.length === 0 && (
          <p className="window-page__empty">No duplicate files found.</p>
        )}
        {groupEntries.map(([fileHash, paths]) => (
          <div key={fileHash} className="duplicate-group">
            <p className="duplicate-group__title">
              {paths[0].split(/[\\/]/).pop()} · {paths.length} copies
            </p>
            {paths.map((path) => (
              <div key={path} className="duplicate-row">
                <span className="duplicate-row__path" title={path}>
                  {path}
                </span>
                <div className="duplicate-row__buttons">
                  <button
                    type="button"
                    className="btn btn--secondary"
                    onClick={() => window.pywebview.api.reveal_in_explorer(path)}
                  >
                    Show in Folder
                  </button>
                  <button type="button" className="btn btn--secondary" onClick={() => handleDelete(path)}>
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

import { useMemo, useState } from "react";
import type { Decision, ProposalEvent } from "../types";
import FolderPicker from "./FolderPicker";
import {
  basename,
  dirname,
  formatSize,
  illegalNameReason,
  joinPath,
  normCasePath,
  normalizeNewFolderPath,
  normalizeRename,
} from "../utils";

type RadioAction = "existing" | "new" | "delete";

interface SuggestionCardProps {
  proposal: ProposalEvent;
  pendingCount: number;
  bulkEligibleCount: number;
  busy: boolean;
  onApprove: (decision: Decision) => void;
  onSkip: () => void;
  onApproveAllSuggested: () => void;
  onRevealInExplorer: (path: string) => void;
}

// Full port of ui/confirm_dialog.py's decision logic into the panel format -
// same fields, same validation, same pre-selection rules, same banners.
export default function SuggestionCard({
  proposal,
  pendingCount,
  bulkEligibleCount,
  busy,
  onApprove,
  onSkip,
  onApproveAllSuggested,
  onRevealInExplorer,
}: SuggestionCardProps) {
  const { summary, suggestion, existing_folders: existingFolders, duplicate_of: duplicateOf } = proposal;

  const initial = useMemo(() => {
    const aiAction = suggestion.action;
    let suggestedAction: string = aiAction;
    const suggestedTarget = suggestion.target_folder || "";
    const renameSuggestion = (suggestion.rename_folder_to || "").trim();

    const existingByNormcase = new Map(existingFolders.map((f) => [normCasePath(f), f]));
    let existingInitial = "";
    let folderNotFoundNote = "";
    if (suggestedAction === "move_existing") {
      const matched = suggestedTarget ? existingByNormcase.get(normCasePath(suggestedTarget)) : undefined;
      if (matched) {
        existingInitial = matched;
      } else if (suggestedTarget) {
        folderNotFoundNote =
          "The AI's suggested folder wasn't found among your existing folders - defaulting to creating it as new.";
        suggestedAction = "new_folder";
      } else {
        suggestedAction = "ask_user";
      }
    }
    if (!existingInitial && existingFolders.length > 0) {
      existingInitial = existingFolders[0];
    }

    let parentInitial: string;
    let newNameInitial: string;
    if (suggestedAction === "new_folder" && suggestedTarget) {
      parentInitial = dirname(suggestedTarget);
      newNameInitial = basename(suggestedTarget);
    } else {
      parentInitial = existingFolders[0] || "";
      newNameInitial = "";
    }

    // "skip" isn't a selectable destination anymore (the bottom Skip button
    // is the only way to skip now) - an ask_user/unmatched suggestion just
    // needs *some* reasonable default selected instead.
    let radioAction: RadioAction;
    if (duplicateOf) {
      radioAction = "delete";
    } else if (suggestedAction === "move_existing" && existingInitial) {
      radioAction = "existing";
    } else if (suggestedAction === "new_folder") {
      radioAction = "new";
    } else if (suggestedAction === "delete") {
      radioAction = "delete";
    } else {
      radioAction = existingFolders.length > 0 ? "existing" : "new";
    }

    return { aiAction, existingInitial, folderNotFoundNote, parentInitial, newNameInitial, renameSuggestion, radioAction };
  }, [suggestion, existingFolders, duplicateOf]);

  const [action, setAction] = useState<RadioAction>(initial.radioAction);
  const [existingFolder, setExistingFolder] = useState(initial.existingInitial);
  const [renameTo, setRenameTo] = useState(initial.renameSuggestion);
  const [newParent, setNewParent] = useState(initial.parentInitial);
  const [newName, setNewName] = useState(initial.newNameInitial);
  const [filename, setFilename] = useState(suggestion.suggested_filename || summary.name);
  const [error, setError] = useState("");
  const [validating, setValidating] = useState(false);

  const handleApprove = async () => {
    const trimmedFilename = filename.trim() || summary.name;
    if (trimmedFilename.includes("/") || trimmedFilename.includes("\\")) {
      setError("File name can't contain / or \\.");
      return;
    }
    const nameProblem = illegalNameReason(trimmedFilename);
    if (nameProblem) {
      setError(`File name ${nameProblem}.`);
      return;
    }

    if (action === "existing") {
      const folder = existingFolder.trim();
      setValidating(true);
      const valid = folder && (await window.pywebview.api.is_valid_folder(folder));
      setValidating(false);
      if (!valid) {
        setError("Please choose a folder from the list.");
        return;
      }
      const cleanRename = normalizeRename(renameTo);
      if (cleanRename === null) {
        setError("Folder rename can't contain / or \\ - just a plain name.");
        return;
      }
      if (cleanRename) {
        const renameProblem = illegalNameReason(cleanRename);
        if (renameProblem) {
          setError(`Folder rename ${renameProblem}.`);
          return;
        }
      }
      const decision: Decision = {
        action: "move",
        target_folder: folder,
        filename: trimmedFilename,
        rename_target_to: cleanRename || null,
      };
      onApprove(decision);
    } else if (action === "new") {
      const parent = newParent.trim();
      setValidating(true);
      const validParent = parent && (await window.pywebview.api.is_valid_folder(parent));
      setValidating(false);
      if (!validParent) {
        setError("Please choose a location for the new folder from the list.");
        return;
      }
      const relative = normalizeNewFolderPath(newName);
      if (!relative) {
        setError("Please enter a valid new folder name.");
        return;
      }
      for (const segment of relative.split("\\")) {
        const segmentProblem = illegalNameReason(segment);
        if (segmentProblem) {
          setError(`Folder name "${segment}" ${segmentProblem}.`);
          return;
        }
      }
      onApprove({ action: "move", target_folder: joinPath(parent, relative), filename: trimmedFilename, rename_target_to: null });
    } else {
      onApprove({ action: "delete" });
    }
  };

  const handleApproveAll = () => {
    const confirmed = window.confirm(
      `This will immediately apply the AI's own suggestion to ${bulkEligibleCount} file(s) - moving, ` +
        `deleting, or renaming folders as needed - without showing this form for each one. Files the AI ` +
        `wasn't confident about stay queued for individual review.\n\nContinue?`
    );
    if (confirmed) {
      onApproveAllSuggested();
    }
  };

  return (
    <div className="suggestion-card">
      <p className="suggestion-card__filename" title={summary.name}>
        {summary.name}
      </p>
      <p className="suggestion-card__meta">
        {formatSize(summary.size)} · {summary.ext || "no extension"}
      </p>
      {pendingCount > 0 && (
        <p className="suggestion-card__meta">
          {pendingCount} more {pendingCount === 1 ? "file is" : "files are"} waiting
        </p>
      )}

      {duplicateOf ? (
        <div className="banner banner--danger">
          <p className="banner__title">Duplicate detected</p>
          <p className="banner__body">Identical to a file you already have: {duplicateOf}</p>
          <button type="button" className="btn btn--secondary" onClick={() => onRevealInExplorer(duplicateOf)}>
            Show in Folder
          </button>
        </div>
      ) : initial.aiAction === "ask_user" ? (
        <div className="banner banner--warning">
          <p className="banner__title">AI isn't confident</p>
          <p className="banner__body">{suggestion.reason}</p>
        </div>
      ) : initial.folderNotFoundNote ? (
        <div className="banner banner--warning">
          <p className="banner__title">Folder not found</p>
          <p className="banner__body">{initial.folderNotFoundNote}</p>
          {suggestion.reason && <p className="banner__body">Original AI reasoning: {suggestion.reason}</p>}
        </div>
      ) : (
        <div className="banner">
          <p className="banner__title">AI suggestion</p>
          <p className="banner__body">{suggestion.reason}</p>
        </div>
      )}

      <p className="suggestion-card__label">Destination</p>

      <label className="radio-row">
        <input type="radio" checked={action === "existing"} onChange={() => setAction("existing")} />
        Move to existing folder
      </label>
      {action === "existing" && (
        <div className="suggestion-card__indent">
          <FolderPicker candidates={existingFolders} value={existingFolder} onChange={setExistingFolder} />
          <p className="suggestion-card__label suggestion-card__label--sub">Also rename that folder to (optional)</p>
          <input
            type="text"
            className="text-input"
            value={renameTo}
            onChange={(e) => setRenameTo(e.target.value)}
          />
        </div>
      )}

      <label className="radio-row">
        <input type="radio" checked={action === "new"} onChange={() => setAction("new")} />
        Create new folder
      </label>
      {action === "new" && (
        <div className="suggestion-card__indent">
          <p className="suggestion-card__label suggestion-card__label--sub">Location</p>
          <FolderPicker candidates={existingFolders} value={newParent} onChange={setNewParent} />
          <p className="suggestion-card__label suggestion-card__label--sub">
            New folder name - nest categories with / (e.g. Finance/Invoices)
          </p>
          <input type="text" className="text-input" value={newName} onChange={(e) => setNewName(e.target.value)} />
        </div>
      )}

      <label className="radio-row">
        <input type="radio" checked={action === "delete"} onChange={() => setAction("delete")} />
        {duplicateOf ? "Move to Recycle Bin (duplicate)" : "Move to Recycle Bin"}
      </label>

      <p className="suggestion-card__label">File name</p>
      <input type="text" className="text-input" value={filename} onChange={(e) => setFilename(e.target.value)} />

      {error && <p className="suggestion-card__error">{error}</p>}

      <div className="suggestion-card__buttons">
        {pendingCount > 0 && (
          <button
            type="button"
            className="btn btn--secondary btn--full"
            disabled={busy || validating}
            onClick={handleApproveAll}
          >
            Approve All as Suggested
          </button>
        )}
        <div className="suggestion-card__buttons-row">
          <button type="button" className="btn btn--secondary" disabled={busy || validating} onClick={onSkip}>
            Skip
          </button>
          <button type="button" className="btn btn--primary" disabled={busy || validating} onClick={handleApprove}>
            {validating ? "Checking..." : "Approve"}
          </button>
        </div>
      </div>
    </div>
  );
}

// Mirrors organizer/classifier.py's SUGGESTION_TOOL schema exactly - keep in
// sync if that schema changes.
export type SuggestionAction = "move_existing" | "new_folder" | "delete" | "ask_user";

export interface Suggestion {
  action: SuggestionAction;
  target_folder: string;
  suggested_filename: string;
  reason: string;
  rename_folder_to?: string;
}

export interface FileSummary {
  name: string;
  ext: string;
  size: number;
  preview: string;
  image_base64?: string;
  image_media_type?: string;
}

// The three message shapes organizer/pipeline.py puts on result_queue.
export interface ProcessingStartedEvent {
  type: "processing_started";
  file_path: string;
}

export interface ProposalEvent {
  type: "proposal";
  file_path: string;
  summary: FileSummary;
  existing_folders: string[];
  suggestion: Suggestion;
  duplicate_of: string | null;
}

export interface BackendErrorEvent {
  type: "error";
  file_path: string;
  error: string;
}

export type BackendEvent = ProcessingStartedEvent | ProposalEvent | BackendErrorEvent;

// Mirrors what organizer/history.py's record()/read_recent() store and return.
export interface HistoryEntry {
  original_path: string;
  action: string;
  destination: string | null;
  filename?: string;
  reason?: string;
  timestamp: string;
  error?: string;
}

export type PanelStatus = "idle" | "thinking" | "awaiting_review" | "done" | "error";

export interface ActionResult {
  status: string;
  destination: string | null;
  error?: string;
}

// The shape actions.execute() expects - mirrors confirm_dialog.py's
// on_done(decision) contract exactly.
export type Decision =
  | { action: "move"; target_folder: string; filename: string; rename_target_to: string | null }
  | { action: "delete" }
  | { action: "skip" };

// hash -> list of file paths sharing that hash (organizer/index_db.py's
// find_duplicate_groups()).
export type DuplicateGroups = Record<string, string[]>;


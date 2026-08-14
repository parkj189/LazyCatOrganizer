import type { ActionResult, BackendEvent, Decision, DuplicateGroups, HistoryEntry, ProposalEvent } from "./types";

export interface DuplicatesEvent {
  type: "scan_progress" | "scan_done" | "scan_failed";
  seen_count?: number;
  groups?: DuplicateGroups;
  error?: string;
}

interface PywebviewApi {
  approve(proposal: ProposalEvent, decision: Decision): Promise<ActionResult>;
  deny(proposal: ProposalEvent): Promise<ActionResult>;
  approve_all_suggested(proposals: ProposalEvent[]): Promise<ActionResult[]>;
  reveal_in_explorer(path: string): Promise<void>;
  is_valid_folder(path: string): Promise<boolean>;
  get_history(limit?: number): Promise<{ entries: HistoryEntry[]; undoable: HistoryEntry | null }>;
  undo(): Promise<{ status: string; error?: string }>;
  toggle_pause(): Promise<{ paused: boolean }>;
  quit(): Promise<void>;
  find_duplicates(): Promise<void>;
  delete_duplicate_file(path: string): Promise<{ groups?: DuplicateGroups; error?: string }>;
}

declare global {
  interface Window {
    pywebview: {
      api: PywebviewApi;
    };
    // Called by Python via window.evaluate_js() whenever result_queue gets a
    // new message - see ui/app.py's _pump_events(). Only exists on the main panel.
    onBackendEvent?: (event: BackendEvent) => void;
    // Called by Python via window.evaluate_js() during a duplicate scan -
    // see ui/app.py's _scan_duplicates()/_push(). Only exists on the
    // duplicates window.
    onDuplicatesEvent?: (event: DuplicatesEvent) => void;
  }
}

export {};

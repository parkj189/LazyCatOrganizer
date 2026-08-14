import { useCallback, useEffect, useRef, useState } from "react";
import Mascot from "./components/Mascot";
import StatusText from "./components/StatusText";
import SuggestionCard from "./components/SuggestionCard";
import HistoryPanel from "./components/HistoryPanel";
import type { BackendEvent, Decision, PanelStatus, ProposalEvent } from "./types";
import { basename } from "./utils";
import "./App.css";

interface Transient {
  kind: "done" | "error";
  message: string;
}

const TRANSIENT_DURATION_MS = 1400;

function App() {
  const [pendingProposals, setPendingProposals] = useState<ProposalEvent[]>([]);
  const [processingFiles, setProcessingFiles] = useState<Set<string>>(new Set());
  const [transient, setTransient] = useState<Transient | null>(null);
  const [actionInFlight, setActionInFlight] = useState(false);
  const [paused, setPaused] = useState(false);
  const [historyRefreshKey, setHistoryRefreshKey] = useState(0);

  // Registering window.onBackendEvent here, once, is the whole bridge:
  // ui/app.py's background thread calls window.evaluate_js() with a call to
  // this function every time organizer/pipeline.py's result_queue gets a
  // new message - see UI_PLAN.md §5.
  useEffect(() => {
    const handleEvent = (event: BackendEvent) => {
      if (event.type === "processing_started") {
        setProcessingFiles((prev) => new Set(prev).add(event.file_path));
      } else if (event.type === "proposal") {
        setProcessingFiles((prev) => {
          const next = new Set(prev);
          next.delete(event.file_path);
          return next;
        });
        setPendingProposals((prev) => [...prev, event]);
      } else if (event.type === "error") {
        setProcessingFiles((prev) => {
          const next = new Set(prev);
          next.delete(event.file_path);
          return next;
        });
        setTransient({ kind: "error", message: `Couldn't analyze ${basename(event.file_path)}` });
      }
    };
    window.onBackendEvent = handleEvent;
    return () => {
      window.onBackendEvent = undefined;
    };
  }, []);

  // Transient (done/error) states are a brief flourish, not a place to sit -
  // they clear themselves and fall through to whatever the transition rule
  // says comes next (UI_PLAN.md §3).
  const transientTimer = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!transient) return;
    window.clearTimeout(transientTimer.current);
    transientTimer.current = window.setTimeout(() => setTransient(null), TRANSIENT_DURATION_MS);
    return () => window.clearTimeout(transientTimer.current);
  }, [transient]);

  const currentProposal = pendingProposals[0] ?? null;

  const resolveCurrentProposal = useCallback((message: string, kind: Transient["kind"] = "done") => {
    setPendingProposals((prev) => prev.slice(1));
    setTransient({ kind, message });
    setHistoryRefreshKey((k) => k + 1);
  }, []);

  const handleApprove = useCallback(
    (decision: Decision) => {
      if (!currentProposal || actionInFlight) return;
      setActionInFlight(true);
      window.pywebview.api
        .approve(currentProposal, decision)
        .then((result) => {
          if (result.status === "failed") {
            resolveCurrentProposal(result.error ?? "That failed.", "error");
          } else if (result.status === "moved") {
            resolveCurrentProposal(`Moved to ${basename(result.destination ?? "")}`);
          } else {
            resolveCurrentProposal("Done!");
          }
        })
        .finally(() => setActionInFlight(false));
    },
    [currentProposal, actionInFlight, resolveCurrentProposal]
  );

  const handleSkip = useCallback(() => {
    if (!currentProposal || actionInFlight) return;
    setActionInFlight(true);
    window.pywebview.api
      .deny(currentProposal)
      .then(() => resolveCurrentProposal("Skipped"))
      .finally(() => setActionInFlight(false));
  }, [currentProposal, actionInFlight, resolveCurrentProposal]);

  // "Approve All as Suggested": the current proposal plus every OTHER
  // queued one, except ask_user ones - those stay queued for individual
  // review, since the AI itself flagged them as not confident.
  const handleApproveAllSuggested = useCallback(() => {
    if (!currentProposal || actionInFlight) return;
    const rest = pendingProposals.slice(1);
    const eligible = [currentProposal, ...rest.filter((p) => p.suggestion.action !== "ask_user")];
    setActionInFlight(true);
    window.pywebview.api
      .approve_all_suggested(eligible)
      .then(() => {
        setPendingProposals(rest.filter((p) => p.suggestion.action === "ask_user"));
        setTransient({ kind: "done", message: `Approved ${eligible.length} file(s)` });
        setHistoryRefreshKey((k) => k + 1);
      })
      .finally(() => setActionInFlight(false));
  }, [currentProposal, pendingProposals, actionInFlight]);

  const handleRevealInExplorer = useCallback((path: string) => {
    window.pywebview.api.reveal_in_explorer(path);
  }, []);

  const handleTogglePause = useCallback(() => {
    window.pywebview.api.toggle_pause().then((result) => setPaused(result.paused));
  }, []);

  const handleQuit = useCallback(() => {
    window.pywebview.api.quit();
  }, []);

  // See UI_PLAN.md §3's transition rule: a finished proposal always wins
  // (never interrupted by a background file that's still processing), and
  // `thinking` only ever fills a genuine gap when nothing is ready yet.
  let status: PanelStatus;
  if (transient) {
    status = transient.kind;
  } else if (currentProposal) {
    status = "awaiting_review";
  } else if (processingFiles.size > 0) {
    status = "thinking";
  } else {
    status = "idle";
  }

  const processingFileName = processingFiles.size > 0 ? basename(Array.from(processingFiles)[0]) : null;

  const pendingCount = Math.max(0, pendingProposals.length - 1);
  const bulkEligibleCount =
    1 + pendingProposals.slice(1).filter((p) => p.suggestion.action !== "ask_user").length;

  return (
    <div className="panel">
      <div className="panel__controls">
        <button
          type="button"
          className="icon-btn"
          onClick={handleTogglePause}
          title={paused ? "Resume watching" : "Pause watching"}
        >
          {paused ? "▶" : "⏸"}
        </button>
        <button type="button" className="icon-btn" onClick={handleQuit} title="Quit">
          {"✕"}
        </button>
      </div>

      <div className="panel__top">
        <div className="panel__carpet" />
        <Mascot status={status} />
        <StatusText
          status={status}
          currentFileName={processingFileName}
          transientMessage={transient?.message ?? null}
        />
      </div>

      <div className="panel__bottom">
        {status === "awaiting_review" && currentProposal && (
          <SuggestionCard
            key={currentProposal.file_path}
            proposal={currentProposal}
            pendingCount={pendingCount}
            bulkEligibleCount={bulkEligibleCount}
            busy={actionInFlight}
            onApprove={handleApprove}
            onSkip={handleSkip}
            onApproveAllSuggested={handleApproveAllSuggested}
            onRevealInExplorer={handleRevealInExplorer}
          />
        )}
        {status === "idle" && <HistoryPanel refreshKey={historyRefreshKey} />}
      </div>
    </div>
  );
}

export default App;

import type { PanelStatus } from "../types";

interface StatusTextProps {
  status: PanelStatus;
  currentFileName: string | null;
  transientMessage: string | null;
}

function baseMessage(status: PanelStatus, currentFileName: string | null): string {
  switch (status) {
    case "idle":
      return "Waiting for a download...";
    case "thinking":
      return currentFileName ? `Looking at ${currentFileName}...` : "Thinking...";
    case "awaiting_review":
      return "Found something!";
    case "done":
      return "Done!";
    case "error":
      return "Something went wrong.";
  }
}

export default function StatusText({ status, currentFileName, transientMessage }: StatusTextProps) {
  const text = transientMessage ?? baseMessage(status, currentFileName);
  return <p className="status-text">{text}</p>;
}

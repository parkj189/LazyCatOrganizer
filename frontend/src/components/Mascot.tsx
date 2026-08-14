import type { PanelStatus } from "../types";

// Placeholder poses only - real character art is a deliberately deferred,
// pure asset swap (see UI_PLAN.md §6.6). Swapping these for real sprites
// later means changing this map only, nothing else in the component tree.
const POSE_EMOJI: Record<PanelStatus, string> = {
  idle: "\u{1F431}", // resting cat
  thinking: "\u{1F43E}", // paw prints - "rolling the ball"
  awaiting_review: "\u{1F63C}", // alert/smirking cat
  done: "\u{1F638}", // happy cat
  error: "\u{1F640}", // startled cat
};

interface MascotProps {
  status: PanelStatus;
}

export default function Mascot({ status }: MascotProps) {
  return (
    <div className={`mascot mascot--${status}`} aria-hidden="true">
      <span className="mascot__pose">{POSE_EMOJI[status]}</span>
    </div>
  );
}

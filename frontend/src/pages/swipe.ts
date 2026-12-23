export type SwipeOutcome = "keep" | "skip" | "none";

export interface SwipeMove {
  /** Sideways distance in px. Right is positive. */
  dx: number;
  /** Vertical distance in px. */
  dy: number;
  /** Time the finger was down, in ms. */
  ms: number;
  /** Width of the card in px. */
  width: number;
}

const MAX_DISTANCE = 120;
const WIDTH_SHARE = 0.35;
const FAST_SPEED = 0.5;
const FAST_MIN_DISTANCE = 48;

/** Decides what a finished swipe means. Mostly vertical moves never count. */
export function swipeOutcome({ dx, dy, ms, width }: SwipeMove): SwipeOutcome {
  const sideways = Math.abs(dx);
  if (sideways <= Math.abs(dy)) return "none";
  const far = sideways >= Math.min(MAX_DISTANCE, width * WIDTH_SHARE);
  const fast = sideways >= FAST_MIN_DISTANCE && sideways / Math.max(ms, 1) > FAST_SPEED;
  if (!far && !fast) return "none";
  return dx > 0 ? "keep" : "skip";
}

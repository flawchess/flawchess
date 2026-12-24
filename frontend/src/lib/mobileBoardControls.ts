/**
 * mobileBoardControls — a tiny cross-tree store for "a page below the layout
 * wants the mobile bottom bar to show board controls instead of the main nav
 * buttons" (Train free-move mode, matching the /analysis
 * mobile footer's board-controls treatment).
 *
 * A module-level store (not context) because the writer and the reader live
 * in unrelated subtrees: `ProtectedLayout` (App.tsx) wraps the router
 * `Outlet`, so it cannot receive props/context from a page component below
 * it. Mirrors `lib/playActive.ts`'s shape and rationale.
 */

import { useEffect, useSyncExternalStore } from 'react';

/** One step of a Train mode's rules, as the bottom bar shows it (Phase 282 D-35). */
export interface RulesBarStep {
  /** testid segment of the mode. */
  slug: 'blunder-check' | 'threat-check' | 'sparring';
  /** True on the last step, whose button starts the session or closes the rules. */
  isLast: boolean;
  nextLabel: string;
}

export interface MobileBoardControls {
  onBack: () => void;
  onForward: () => void;
  /**
   * Optional because the bot game's
   * four-action payload (Resign/Back/Forward/More) has no reset control.
   * Every other publisher (Train, Analysis, Openings) still supplies it.
   */
  onReset?: () => void;
  onFlip: () => void;
  canGoBack: boolean;
  canGoForward: boolean;
  /** Optional alongside `onReset` — see that field's comment. */
  canReset?: boolean;
  /**
   * Presence (not a default) is the signal
   * `MobileBottomBar` uses to swap in the bot game's four-action bar instead
   * of the shared `BoardControls` row — deliberately NOT given a NOOP
   * default below, unlike every other field, because a default would make
   * `onResign != null` true for every publisher and always render the bot
   * bar.
   */
  onResign?: () => void;
  /** Bot game only: the More menu's "Back to bots". Published together with `onResign`. */
  onLeave?: () => void;
  /** What that entry says when the game was not opened from the bots page (Sparring). */
  leaveLabel?: string;
  /**
   * The Train reveal bar: presence of `onNext` selects
   * `TrainRevealActionBar` in `MobileBottomBar`, ahead of the bot-game branch.
   * Like `onResign`, deliberately NOT given a NOOP default. `analyzeTo` is the
   * source game's analysis URL (null: no Analyze button), `onAnalyzeClick` fires
   * the Analyze analytics + reveal cache. Callbacks must be referentially
   * stable so the publish effect does not re-run on every render.
   */
  onNext?: () => void;
  analyzeTo?: string | null;
  onAnalyzeClick?: () => void;
  /**
   * Train reveal only: true while the reveal tour's Analyze
   * step is active, so the fixed phone bar's Analyze button carries the shared
   * spotlight glow. Not in `NOOP_PAYLOAD`: absent means no spotlight.
   */
  spotlightAnalyze?: boolean;
  /** Train reveal only: true on the reveal tour's stepping step, so the fixed phone bar's
   * Back and Forward carry the spotlight glow. Absent means no spotlight. */
  spotlightStepping?: boolean;
  /**
   * A Train mode's rules stepper: presence selects `TrainRulesActionBar` (Back and Next only;
   * `onBack` and `onForward` step). Like `onNext`, deliberately NOT given a NOOP default, and
   * memoized by the publisher, since the publish effect depends on its identity.
   */
  rulesStep?: RulesBarStep;
}

const NOOP_PAYLOAD: MobileBoardControls = Object.freeze({
  onBack: () => {},
  onForward: () => {},
  onReset: () => {},
  onFlip: () => {},
  canGoBack: false,
  canGoForward: false,
  canReset: false,
});

let payload: MobileBoardControls | null = null;
const listeners = new Set<() => void>();

function setPayload(next: MobileBoardControls | null): void {
  if (payload === next) return;
  payload = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The published board-controls payload, or null when nothing is published. */
export function useMobileBoardControls(): MobileBoardControls | null {
  return useSyncExternalStore(subscribe, () => payload);
}

/**
 * What a publisher hands over: `onFlip` may be omitted by a bar that renders no
 * flip control (the Train reveal); the stored payload still carries the no-op.
 */
type PublishedBoardControls = Omit<MobileBoardControls, 'onFlip'> & { onFlip?: () => void };

/**
 * Publishes `controls` for the lifetime of the calling component (null while
 * unmounted, on unmount, or whenever the caller passes null — e.g. Train
 * leaving free-move mode). The effect's dependency array lists only the
 * destructured primitives/callbacks, never `controls` itself, whose identity
 * changes every render and would otherwise loop the store write against the
 * App re-render it triggers.
 */
export function usePublishMobileBoardControls(controls: PublishedBoardControls | null): void {
  const {
    onBack = NOOP_PAYLOAD.onBack,
    onForward = NOOP_PAYLOAD.onForward,
    onReset = NOOP_PAYLOAD.onReset,
    onFlip = NOOP_PAYLOAD.onFlip,
    canGoBack = NOOP_PAYLOAD.canGoBack,
    canGoForward = NOOP_PAYLOAD.canGoForward,
    canReset = NOOP_PAYLOAD.canReset,
    // No default — undefined is the meaningful "not the bot bar" value.
    onResign,
    onLeave,
    leaveLabel,
    // Same rule for the Train reveal bar's fields.
    onNext,
    analyzeTo,
    onAnalyzeClick,
    // The tour's Analyze-step glow; absent means no spotlight.
    spotlightAnalyze,
    spotlightStepping,
    rulesStep,
  } = controls ?? {};
  const hasControls = controls != null;

  useEffect(() => {
    if (!hasControls) return;
    setPayload({
      onBack,
      onForward,
      onReset,
      onFlip,
      canGoBack,
      canGoForward,
      canReset,
      onResign,
      onLeave,
      leaveLabel,
      onNext,
      analyzeTo,
      onAnalyzeClick,
      spotlightAnalyze,
      spotlightStepping,
      rulesStep,
    });
    return () => setPayload(null);
  }, [
    hasControls,
    onBack,
    onForward,
    onReset,
    onFlip,
    canGoBack,
    canGoForward,
    canReset,
    onResign,
    onLeave,
    leaveLabel,
    onNext,
    analyzeTo,
    onAnalyzeClick,
    spotlightAnalyze,
    spotlightStepping,
    rulesStep,
  ]);
}

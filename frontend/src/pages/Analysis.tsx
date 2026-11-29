/**
 * Analysis — standalone /analysis page.
 *
 * Default export (required by React.lazy — every other page uses a named export;
 * this is the intentional divergence).
 *
 * Composes:
 *   useAnalysisBoard  — branching move-tree board state
 *   useStockfishEngine — UCI WASM engine state
 *   EvalBar / EngineLines / VariationTree — analysis display components
 *   ChessBoard / BoardControls — board interaction
 *   EvalChart — below-board eval chart with slider (game mode)
 *
 * Security:
 *   ?line= guard: parseAnalysisLineParam degrades a malformed UCI line to its legal
 *     prefix (or empty) — a hand-typed bad URL can't crash the board.
 *   ?fen= guard: parseAnalysisFenParam chess.js-validates the decoded FEN,
 *     degrading a malformed/garbage value to null (free-play start) instead of crashing.
 *   NaN-guard on ?game_id= / ?ply= params — malformed → null → isGameMode false.
 *   Bounds guard on mainLine[ply] accesses — out-of-bounds → undefined → no-op.
 *
 * Engine: on by default; "Loading engine…" shown in eval area while WASM inits;
 *   board stays interactive throughout.
 *
 * Modes: ?line=<uci,uci,…> seeds free play with an opening main line (cursor at the end,
 *   navigable back to move 1); no line → bare start. ?fen=<encoded fen> additively seeds
 *   free play with an arbitrary mid-game FEN snapshot as the root (restored
 *   alongside ?line=, not a replacement — no navigable history back to move 1).
 *   ?game_id=X&ply=Y loads the full game at ply Y (game mode). Precedence when multiple
 *   params are present: game_id > fen > line. ?orientation=white|black additively orients
 *   the board in ANY free-play sub-mode; game mode ignores it and always
 *   orients from gameData.user_color. A manual flip still wins over either (hasAutoFlipped).
 *   There is no ?flaw_ply= tactic mode: clicking a
 *   move-list tactic chip grafts the PV as an in-tree sideline with a depth overlay.
 */

import { startTransition, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react';
import type { CSSProperties, RefObject } from 'react';
import { useNavigate } from 'react-router';
import { Chess } from 'chess.js';
import { getLastMove, getPosition, useAnalysisBoard } from '@/hooks/useAnalysisBoard';
import { PIECE_SLIDE_QUIET_MS, useMaiaQuietDuringSlide, useSlideSettledValue } from '@/hooks/analysis/useSlideSettledValue';
import { useAnalysisRouteParams } from '@/hooks/analysis/useAnalysisRouteParams';
import { useAnalysisEngineLines } from '@/hooks/analysis/useAnalysisEngineLines';
import { useAnalysisRouteSeeding } from '@/hooks/analysis/useAnalysisRouteSeeding';
import { useExplainBar } from '@/hooks/analysis/useExplainBar';
import { useExplainLineEntry } from '@/hooks/analysis/useExplainLineEntry';
import { AnalysisMoreMenu } from '@/components/analysis/AnalysisMoreMenu';
import { ExplainBar } from '@/components/analysis/ExplainBar';
import { resolveMoveInfo } from '@/lib/moveInfo';
import { useAnalysisBoardArrows } from '@/hooks/analysis/useAnalysisBoardArrows';
import { useStockfishEngine } from '@/hooks/useStockfishEngine';
import type { StockfishEngineState } from '@/hooks/useStockfishEngine';
import { useStockfishGradingEngine } from '@/hooks/useStockfishGradingEngine';
import { useMaiaEngine } from '@/hooks/useMaiaEngine';
import { nextLineFen } from '@/lib/nextLineFen';
import { onOff, trackFeature } from '@/lib/analytics';
import { cn } from '@/lib/utils';
import {
  useMaiaEloDefault,
  deriveRawDefault,
  clampToLadderBounds,
  FREE_PLAY_DEFAULT_ELO,
} from '@/hooks/useMaiaEloDefault';
import { useIsDesktop, useIsShorterThan } from '@/hooks/useIsDesktop';
import { useFlawChessEngine } from '@/hooks/useFlawChessEngine';
import type { FlawChessEngineState } from '@/hooks/useFlawChessEngine';
import { useEngineAssetStatus } from '@/hooks/useEngineAssets';
import { engineGateRequired } from '@/lib/engine/engineAssetProgress';
import { EngineReadyGate } from '@/components/bots/EngineReadyGate';
import { useUserProfile } from '@/hooks/useUserProfile';
import { useGameOverlay } from '@/hooks/useGameOverlay';
import { useLiveMoveFlaw } from '@/hooks/useLiveMoveFlaw';
import { useLiveFacepalm, withFacepalmMarker } from '@/hooks/analysis/useLiveFacepalm';
import { bestLineCandidate } from '@/lib/liveFacepalm';
import { useTacticLines, useLibraryGame } from '@/hooks/useLibrary';
import { buildGameAnalysisUrl, buildPositionShareUrl } from '@/lib/analysisUrl';
import type { PasteParseResult, PastedGameHeaders } from '@/lib/pastedGame';
import { buildAnalysisPgn, gamePgnHeaders } from '@/lib/pgn';
import { takePastedGameHandoff } from '@/lib/pastedGameHandoff';
import { EvalBar } from '@/components/analysis/EvalBar';
import {
  setEngineToggle,
  useEngineDisplaySettings,
  useEngineToggles,
  useJumpOwnMovesOnly,
} from '@/lib/engineSettings';
import { computeFastForwardStops } from '@/lib/fastForwardStops';
import type { FlawSeverity } from '@/types/library';
import { useFastForward, FAST_FORWARD_ANIMATION_MS } from '@/hooks/useFastForward';
import { lineHasVisibleMotif } from '@/lib/tacticOrientation';
import { TEMPERATURE_DEFAULT } from '@/components/analysis/TemperatureSelector';
import type { HoveredQualityMove } from '@/components/analysis/MaiaMoveQualityBar';
import { ChessBoard } from '@/components/board/ChessBoard';
import type { SquareMarker } from '@/components/board/ChessBoard';
import {
  BOARD_MAX_WIDTH,
  BOARD_EVAL_BARS_ALLOWANCE_PX,
  EVAL_SLIDER_SLACK_PX,
  DESKTOP_BOARD_SIZE_REDUCTION_PX,
} from '@/components/board/boardSize';
import {
  AnalysisPlayerBar,
  BoardHeaderRow,
  BoardFooterRow,
} from '@/components/analysis/AnalysisPlayerBar';
import {
  BoardControls,
  VariationTreePanel,
  EvalChartPanel,
  TagsPanel,
  EloSelectorPanel,
  FlawChessCard,
  MoveListHeaderContent,
  HumanTab,
  FlawChessTab,
  MobileEngineLines,
  EvalTab,
  MovesTab,
  StatsTab,
  AnalysisTabs,
} from '@/components/analysis/AnalysisTabs';
import { takeoverBoardBlockMaxWidth } from '@/lib/analysisTakeoverBoard';
import { BoardRow, DesktopBoardStage } from '@/components/analysis/AnalysisBoardStage';
import {
  StockfishCard,
  MovesCard,
  DesktopMaiaPanel,
  PasteModalNode,
} from '@/components/analysis/AnalysisDesktopCards';
import {
  forkPlyForOrientation,
  flawKey,
  bestSanFromPv,
  findFocusedFlaw,
  type PendingFlaw,
} from '@/lib/analysisTactics';
import {
  MOVE_HIGHLIGHT_GOOD,
  STOCKFISH_ACCENT,
  MAIA_ACCENT,
  FLAWCHESS_ENGINE_ACCENT,
} from '@/lib/theme';
import { selectCandidatesByMass, nearestByElo } from '@/lib/moveQuality';
import {
  sideToMoveFromFen,
  terminalPositionEval,
  type MoverColor,
} from '@/lib/liveFlaw';
import type { NodeId, MoveNode } from '@/hooks/useAnalysisBoard';
import type { MoveCurvePoint } from '@/hooks/useMaiaEngine';
import { GEM_MAIA_MAX_PROB, LIVE_EVAL_CACHE_MAX } from '@/lib/gemMove';
import { useGemSweep } from '@/hooks/useGemSweep';
import { selectSweepCandidates, type SweepCandidate } from '@/lib/gemSweep';
import { useAnalysisGemMarkers } from '@/hooks/analysis/useAnalysisGemMarkers';
import { useBoardStageSize } from '@/hooks/analysis/useBoardStageSize';

// ─── Constants ────────────────────────────────────────────────────────────────

const STARTING_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

/** Synthetic eval-bar depth for a terminal (checkmate/draw) position — clears EvalBar's
 *  mate-display gate (depth >= 8) so a decisive terminal eval fills the bar. */
const TERMINAL_EVAL_DEPTH = 99;

/** Eval-bar fill for "dead equal" / "no data at all" — the midpoint of EvalBar's
 *  white-fraction scale, matching what its own cp sigmoid returns for 0. Named
 *  because it is the last resort of the left bar's precedence chain and the draw
 *  case of a terminal position, and a bare 0.5 repeated across those expressions
 *  is exactly the magic number the root CLAUDE.md forbids. */
const EVAL_BAR_NEUTRAL_FRACTION = 0.5;

/** Below this width the page renders its mobile takeover layout. Set to Tailwind's `md`
 *  (768px) — MUST stay in sync with the shell's height-lock unlock band in ProtectedLayout
 *  (App.tsx uses `md:max-desk3col:` so [0,768) stays locked for the takeover's footer chain,
 *  [768,1200) scrolls for the two-column layout). Note this is now above the shell's `sm`
 *  chrome breakpoint (640px). The app frame switches at lg (1024px), so below it the page
 *  page has no header and renders the phone footer, in the takeover and in the mid-range
 *  two-column layout alike (see `hasPhoneFooter`). */
const MOBILE_BREAKPOINT_PX = 768;

/** The shortest screen on which the two-column layout (below lg) pins its phone footer: the
 *  footer with its clearance and the top padding (84px), the rows around the board (138px in
 *  game mode) and the board's 280px floor (useBoardStageSize). Shorter ones are phones held
 *  sideways: pinned, the footer would leave less height than the board needs, so it stays in
 *  flow there and the page scrolls.
 *
 *  Bug fix (Galaxy Z Fold8 landscape with a larger display zoom, 816x528 inside the OS bars):
 *  this used the `short` variant (560px), so the foldable scrolled like a phone. */
const MID_PINNED_FOOTER_MIN_HEIGHT_PX = 502;
/** The two-column layout's phone footer, pinned like the app's bottom tab bar. */
const MID_PINNED_FOOTER_CLASS = 'fixed inset-x-0 bottom-0 z-40';
/** Bottom padding that lets the page end above the pinned footer (71px tall plus the safe area),
 *  with a 5px gap. useBoardStageSize reads it back as the footer's share of the height. */
const MID_PINNED_FOOTER_CLEARANCE_CLASS = 'pb-safe-offset-19';
/** The tab panel's height when it fills the screen down to the pinned footer: the viewport less
 *  MID_PINNED_FOOTER_CLEARANCE_CLASS (0.5rem + 4.75rem) and the safe areas. */
const MID_PHONE_FOOTER_PANEL_HEIGHT =
  '100dvh - 5.25rem - env(safe-area-inset-top, 0px) - env(safe-area-inset-bottom, 0px)';

/** The desk3col grid breakpoint (mirrors `--breakpoint-desk3col: 1200px` in index.css):
 *  at/above this width the locked desktop 3-column grid engages; between
 *  MOBILE_BREAKPOINT_PX and this width the page uses the mid-range two-column layout
 *  (board + eval chart | tabbed panel). Same literal as
 *  useBoardStageSize.ts's BOARD_WIDTH_LOCK_MIN_PX, kept as its own
 *  named constant since it gates a different concern (which layout tree renders, not the
 *  board's height lock). */
const DESK3COL_BREAKPOINT_PX = 1200;

/** Fixed width (px) of each side-panel grid track. Mirrors the `360px` literals in the
 *  `desk3col:grid-cols-[360px_1fr_360px]` template and `desk3col:w-[360px]` columns below. */
const SIDE_COLUMN_WIDTH_PX = 360;
/** Gutter (px) between the three desktop columns — mirrors the grid's `gap-4`. */
const DESKTOP_GRID_GAP_PX = 16;
/** Max width of the desktop 3-column grid: two side panels + two gutters + the board group
 *  at its ceiling (board max + flanking eval bars + the two slider-slack margins). Past this
 *  the grid stops stretching and centers itself, so extra viewport width falls to the window
 *  margins instead of inflating the fluid center track and pulling the side panels away from
 *  the board. */
const DESKTOP_GRID_MAX_WIDTH_PX =
  SIDE_COLUMN_WIDTH_PX * 2 +
  DESKTOP_GRID_GAP_PX * 2 +
  (BOARD_MAX_WIDTH - DESKTOP_BOARD_SIZE_REDUCTION_PX) +
  BOARD_EVAL_BARS_ALLOWANCE_PX +
  EVAL_SLIDER_SLACK_PX * 2;

/**
 * Floor for the free-run Stockfish MultiPV. The free run's
 * `pvLines[0]` and `pvLines[1]` feed the second-move injection into
 * the FlawChess search (`extraRootMoves`), so the floor of 2 keeps
 * `engine.pvLines[1]` present at every display setting. The free run also
 * feeds the grading union and is the only Stockfish source when Maia and
 * FlawChess are both off (grading disabled), so its width must additionally
 * cover max(Stockfish lines, Stockfish arrows) for the card and arrows to
 * reach N.
 */
const ANALYSIS_FREE_RUN_MIN_MULTIPV = 2;

/**
 * The single shared empty-array
 * reference returned from every "nothing to inject" branch of the
 * `extraRootMoves` state below. Load-bearing because `useFlawChessEngine`
 * treats an `extraRootMoves` identity change as "restart the search", while
 * `engine.pvLines`' array reference changes on EVERY Stockfish `info` line
 * during the ~1.5-2s window before the free run commits. A fresh `[]`
 * literal on those branches would abort and restart the FlawChess search
 * continuously and the first search would never complete — there
 * must be exactly ONE such array in the module.
 */
const NO_EXTRA_ROOT_MOVES: string[] = [];

/**
 * The output the two free-running engine hooks hold right after they clear it for
 * a new position, with stable array identities (see STALE VIEW at the
 * `useStockfishEngine` call).
 */
const CLEARED_STOCKFISH_OUTPUT: Pick<StockfishEngineState, 'evalCp' | 'evalMate' | 'pvLines' | 'depth'> = {
  evalCp: null,
  evalMate: null,
  pvLines: [],
  depth: 0,
};
const CLEARED_FLAWCHESS_OUTPUT: Pick<
  FlawChessEngineState,
  'rankedLines' | 'nodesEvaluated' | 'budgetExhausted'
> = { rankedLines: [], nodesEvaluated: 0, budgetExhausted: false };

/** Stable empty marker list for the board while the page state lags the board (see `boardIsAhead`). */
const NO_SQUARE_MARKERS: SquareMarker[] = [];

type AnalysisLayoutMode = 'mobile' | 'mid' | 'desktop';

/**
 * Which of the three analysis layouts to render, chosen by viewport width:
 *   • 'mobile'  (< MOBILE_BREAKPOINT_PX)   — full tab takeover, board on top.
 *   • 'mid'     (MOBILE..desk3col)         — two equal columns: board |
 *                                             tabbed panel (Moves | Eval | Maia | FlawChess | Stats).
 *   • 'desktop' (>= desk3col)              — the locked 3-column grid.
 * Driven by JS (not CSS) so the board / eval-chart / variation-tree mount EXACTLY once —
 * a CSS `hidden` split would duplicate their stable `id`/`data-testid`s and the engine board.
 * Exactly one of the three return branches renders, so those shared nodes never coexist.
 */
function useAnalysisLayoutMode(): AnalysisLayoutMode {
  const compute = (): AnalysisLayoutMode => {
    if (typeof window === 'undefined') return 'desktop';
    if (window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT_PX - 1}px)`).matches) return 'mobile';
    if (window.matchMedia(`(max-width: ${DESK3COL_BREAKPOINT_PX - 1}px)`).matches) return 'mid';
    return 'desktop';
  };
  const [mode, setMode] = useState<AnalysisLayoutMode>(compute);
  useEffect(() => {
    const mqMobile = window.matchMedia(`(max-width: ${MOBILE_BREAKPOINT_PX - 1}px)`);
    const mqMid = window.matchMedia(`(max-width: ${DESK3COL_BREAKPOINT_PX - 1}px)`);
    const update = () => setMode(compute());
    mqMobile.addEventListener('change', update);
    mqMid.addEventListener('change', update);
    return () => {
      mqMobile.removeEventListener('change', update);
      mqMid.removeEventListener('change', update);
    };
  }, []);
  return mode;
}

// ─── Root-ply helper ──────────────────────────────────────────────────────────

/**
 * Derive the ply offset of a position from its FEN.
 * rootPly = (fullmoveNumber - 1) * 2 + (sideToMove === 'b' ? 1 : 0)
 * Used by EngineLines (startPly) and VariationTree (rootPly) to produce
 * correct move-number labels for opening-position entries.
 */
function fenToRootPly(fen: string | undefined): number {
  if (!fen) return 0;
  const parts = fen.split(' ');
  const side = parts[1];
  const fullmove = parts[5];
  if (side === undefined || fullmove === undefined) return 0;
  const ply = (Number(fullmove) - 1) * 2 + (side === 'b' ? 1 : 0);
  return Number.isNaN(ply) ? 0 : ply;
}

/**
 * Walk children from `rootNodeId` following the lowest-id child chain until it leaves
 * `pvNodeIds` — the ordered node array of an open tactic line. Module-scope pure
 * function for the same React Compiler reason as findFocusedFlaw in lib/analysisTactics.ts.
 */
function buildFocusedPvLine(
  nodes: Map<NodeId, MoveNode>,
  pvNodeIds: Set<NodeId>,
  rootNodeId: NodeId,
): NodeId[] {
  const chain: NodeId[] = [];
  let id: NodeId | undefined = rootNodeId;
  while (id !== undefined && pvNodeIds.has(id)) {
    chain.push(id);
    let lowest: NodeId | undefined;
    for (const node of nodes.values()) {
      if (node.parentId === id && (lowest === undefined || node.id < lowest)) lowest = node.id;
    }
    id = lowest;
  }
  return chain;
}

// ─── Page ────────────────────────────────────────────────────────────────────

/**
 * Default-exported Analysis page (required by React.lazy in App.tsx).
 * Reachable by authenticated users inside ProtectedLayout.
 * ?line= seeds a free-play opening main line; empty/malformed → standard start.
 * ?game_id=&ply= enters game mode (full game at initial ply).
 * ?fen=: additively seeds a free-play mid-game FEN snapshot root;
 *   precedence game_id > fen > line when multiple params are present.
 */
export default function Analysis() {
  const navigate = useNavigate();

  // Everything the page learns from the URL alone (useAnalysisRouteParams.ts).
  // autoOrientation stays local below — it needs gameData, which needs gameId
  // from THIS hook, see useAnalysisRouteParams.ts's header for the ordering reason.
  const { lineSans, rootFenSeed, urlOrientation, gameId, initialPly, isGameMode } =
    useAnalysisRouteParams();

  const layoutMode = useAnalysisLayoutMode();
  const isMobile = layoutMode === 'mobile';
  const isMid = layoutMode === 'mid';
  // Below lg the app shell has no header on this page (the nav header shows from lg), so the
  // page renders the phone footer, whose More menu holds the exit and settings.
  const isDesktopFrame = useIsDesktop();
  const hasPhoneFooter = isMobile || (isMid && !isDesktopFrame);
  const isTooShortToPinFooter = useIsShorterThan(MID_PINNED_FOOTER_MIN_HEIGHT_PX);
  const hasPinnedFooter = isMid && hasPhoneFooter && !isTooShortToPinFooter;

  // The same non-dismissible gate Bots.tsx mounts,
  // now on the analysis board too. The lazy initializer form is load-bearing
  // and mirrors useBotGame's `live` state: it evaluates the cache-miss
  // predicate exactly once, at mount, so the gate cannot reappear later when
  // the store's asset entries change (a mid-session WebGPU-to-wasm refetch
  // resets an asset's progress and would otherwise re-open a gate the user
  // has already passed).
  //
  // The three engine switches persist in the engineSettings
  // store (all three default ON), so they are read above the gate initializer.
  // Bug-fix note: the gate is non-dismissible and only closes once every required
  // asset is done, but an asset only downloads while an engine that uses it is on.
  // With a persisted-off engine and missing seen flags (an unsupported device
  // whose probe never runs, or a newly added asset id) the gate would never
  // close, so it opens at mount only when all three engines are on. The all-on
  // default keeps the original cold-start behavior.
  const {
    stockfish: engineEnabled,
    maia: maiaEnabled,
    flawChess: flawChessEnabled,
  } = useEngineToggles();
  const [engineGateOpen, setEngineGateOpen] = useState(
    () => engineGateRequired() && engineEnabled && maiaEnabled && flawChessEnabled,
  );

  // Every engine on/off switch (desktop cards and mobile tabs) persists
  // through the store and reports through these handlers. Tracking lives ONLY here,
  // so hydrating a stored value from storage sends no event. All three
  // engines default ON and persist across visits.
  const handleStockfishToggle = useCallback((on: boolean): void => {
    setEngineToggle('stockfish', on);
    trackFeature('toggle', { target: 'engine-stockfish', value: onOff(on) });
  }, []);
  const handleMaiaToggle = useCallback((on: boolean): void => {
    setEngineToggle('maia', on);
    trackFeature('toggle', { target: 'engine-maia', value: onOff(on) });
  }, []);
  const handleFlawChessToggle = useCallback((on: boolean): void => {
    setEngineToggle('flawChess', on);
    trackFeature('toggle', { target: 'engine-flawchess', value: onOff(on) });
  }, []);
  // Per-engine line counts from the settings store, read
  // ONCE here and threaded to the cards / reconciliation hook as props and
  // options (the presentational components never read the store themselves).
  const { fcLines, fcArrows, sfLines, sfArrows } = useEngineDisplaySettings();
  // The fast-forward run state, LIFTED up here rather than read
  // off `fastForward.isRunning`. The useFastForward call sits further down
  // (it needs `evalChartPly`), but the consumers that must react to a run are the
  // engine hooks declared just below this line — and hooks cannot be reordered
  // around that. So the hook pushes its run state upward through
  // `onRunningChange` instead of the page pulling it downward.
  //
  // This is NOT a circular dependency: the setter flows down into useFastForward,
  // the value flows up, and useFastForward reads none of the engines. It is also
  // NOT a render loop: each transition is a one-shot true/false write from an
  // event handler or a timer callback, never from render.
  const [fastForwardRunning, setFastForwardRunning] = useState(false);
  const [boardFlipped, setBoardFlipped] = useState(false);

  // Multi-line tactic state (move-list tactic-chip expansion → flat in-tree
  // sideline). Ephemeral in-memory, not URL-encoded.
  //
  // openLines — every currently GRAFTED tactic line, keyed by flawKey(ply, orientation).
  // pendingFlaw — the line currently being opened, awaiting its PV fetch. Only one
  // open action is in flight at a time (clicks are sequential); once its
  // fetch arrives, the graft effect below records it into openLines and clears this.
  const [openLines, setOpenLines] = useState<
    Map<string, { rootNodeId: NodeId; ply: number; orientation: 'missed' | 'allowed' }>
  >(() => new Map());
  const [pendingFlaw, setPendingFlaw] = useState<PendingFlaw | null>(null);

  // Desktop-only hover-highlight from the tags panel onto
  // the eval chart's markers — mirrors LibraryGameCard's highlightedPlies. Not passed
  // on mobile (the chart lives on a different tab there).
  const [tagsHighlightedPlies, setTagsHighlightedPlies] = useState<Set<number> | null>(null);

  // The moves of the move-quality bar's currently-hovered segment
  // (SAN + severity color), drawn as board arrows. Null when nothing is hovered.
  const [hoveredQualityMoves, setHoveredQualityMoves] = useState<HoveredQualityMove[] | null>(null);

  // The paste-a-FEN-or-PGN modal. Held open in every
  // mode, including ?game_id= game mode — no gating on isGameMode.
  const [pasteModalOpen, setPasteModalOpen] = useState(false);

  // The ephemeral (unsaved) pasted-PGN headers + the
  // side the user selected, driving the ephemeral player-info render and the
  // board's orientation. Cleared whenever the board is reset or a real
  // ?game_id= game loads (an explicit "Analyze
  // full game" save navigates there, which is a fresh page load, but this also
  // covers any future same-session transition). Never persisted.
  const [pastedHeaders, setPastedHeaders] = useState<{
    headers: PastedGameHeaders;
    userColor: 'white' | 'black';
  } | null>(null);

  // ── All hooks (unconditional, React rules) ────────────────────────────────────

  const {
    state: liveBoardState,
    position: boardPosition,
    lastMove: boardLastMove,
    makeMove,
    goBack,
    goForward,
    goToNode,
    loadMainLine,
    isOnMainLine,
    insertPvLine,
    playUciLine,
    deleteSubtree,
    clearAllSidelines,
    isOnPvLine,
    containerRef,
  } = useAnalysisBoard(STARTING_FEN);

  // Performance fix (slow piece slide while the engines work): the board is driven
  // by the LIVE tree state (`boardPosition` / `boardLastMove`), everything else on
  // this page by a DEFERRED copy of it. A navigation used to render this whole page
  // three times in one task (the navigation itself, then twice more for the state
  // the four engine hooks reset from their effects) before the browser could paint
  // the first frame of the slide, and the engines' result commits then kept landing
  // inside it. Now the urgent render only moves the pieces; the page catches up in
  // a deferred render React can interrupt, and the engine restart follows that.
  // All tree fields come from the same deferred object, so they stay consistent
  // with each other. Board overlays computed from the deferred state are hidden
  // while it lags (`boardIsAhead`), so no arrow of the previous position is ever
  // drawn on the new one.
  const pageBoardState = useDeferredValue(liveBoardState);
  const { currentNodeId, nodes, mainLine, pvNodeIds, nextId, rootFen } = pageBoardState;
  const position = getPosition(pageBoardState);
  const lastMove = useMemo(() => getLastMove(pageBoardState), [pageBoardState]);
  const boardIsAhead = pageBoardState !== liveBoardState;

  // Bug fix (piece slide jerky at its start and end on phones, smooth on cached
  // positions and during a fast-forward run). Two parts:
  //
  // 1. Maia inference is held for the length of the slide (`holdMaiaDispatch`).
  //    This is the part that fixed it on the phone: with WebGPU the inference
  //    shares the GPU with the compositor drawing the slide. Pausing only the
  //    three engines below, even from the urgent render, changed nothing there.
  //    The hold sits at the shared worker's dispatch point, so it also stalls the
  //    FlawChess search's policy calls, and it needs no render: the Maia hook
  //    keeps its `fen`, so a cached position still shows its chart at once.
  // 2. Stockfish, the FlawChess Engine and the grading engine stay idle until
  //    the slide is over, through the same `fen: null` suppression as a
  //    fast-forward run (see FAST-FORWARD SUPPRESSION below). This is NOT what
  //    made the slide smooth; it is kept so that lines and arrows appear once
  //    the piece has landed, not while it moves. `settledBoardPosition` follows
  //    the LIVE board position once it has been unchanged for the length of a
  //    slide. It is compared with the page's deferred `position`, so the urgent
  //    render that starts the slide does no engine work (comparing with the live
  //    position tripled the keypress-to-slide delay).
  useMaiaQuietDuringSlide(boardPosition);
  const settledBoardPosition = useSlideSettledValue(boardPosition, PIECE_SLIDE_QUIET_MS);
  const pieceSliding = settledBoardPosition !== position;
  const enginesSuppressed = fastForwardRunning || pieceSliding;

  // Engine hook must run unconditionally (React rules).
  // The standalone Stockfish search runs whenever its own switch (`engineEnabled`)
  // is on, independently of the FlawChess Engine: the two engines pick very
  // different moves (objective vs practical-for-you), so the user sees both. The
  // Stockfish card shows Stockfish's own top lines with depth deepening live,
  // alongside the separate FlawChess Engine card. Cost: two concurrent Stockfish
  // searches (this standalone WASM + the engine's worker pool).
  //
  // FAST-FORWARD SUPPRESSION — the shared explanation for all
  // four live engine hooks on this page (this one, `maia`, `flawChessEngine` and
  // `grading`); the other three cross-reference this block.
  //
  // Each of those hooks carries a 150ms RAPID_STEP_DEBOUNCE_MS with a
  // `sinceLast > RAPID_STEP_DEBOUNCE_MS` fire-immediately branch
  // (useStockfishEngine, useMaiaEngine, useFlawChessEngine, useStockfishGradingEngine). setTimeout is
  // never early, so at any FAST_FORWARD_STEP_MS above that 150ms window (the
  // cadence is 200ms) `sinceLast` ALWAYS exceeds the
  // window and the immediate branch wins on every replayed ply, deterministically
  // — four fresh searches per ply. That per-ply engine load is what delays the
  // replay's own timer callbacks and makes the move sounds arrive unevenly, so
  // suppressing it is load-bearing for the fix, not an optimisation.
  //
  // The lever is the `fen` INPUT, never the `enabled` flag. `enabled` owns
  // Worker/provider lifecycle — its cleanup terminates the Stockfish workers, tears
  // down the whole FlawChess MCTS provider + pool, and releases Maia's shared-worker
  // lease — so flipping it per run would re-initialise three engines on every press,
  // strictly MORE main-thread work than the searches being suppressed. `enabled` is
  // also the user-facing switch state the card headers and their "engine off"
  // placeholders read, so reassigning it would visibly flip the switches mid-replay.
  // Every one of these hooks documents `fen: null` as "keeps the engine idle (no
  // analyze/go sent)" while leaving the Worker warm — that is exactly what is wanted.
  //
  // RAPID_STEP_DEBOUNCE_MS itself is deliberately NOT retuned: the fix is
  // suppression for the duration of a run, not a different debounce.
  //
  // STALE VIEW: the hook clears its output from an effect, one
  // commit after its `fen` changes. That commit used to run before the browser
  // could paint; now that the page follows the board in a deferred render it may
  // paint first, which would draw the previous position's arrows and lines on the
  // new one. So until the hook's `currentFen` matches the `fen` passed in, this
  // page reads the cleared state the hook is about to commit anyway.
  const engineFen = engineEnabled && !enginesSuppressed ? position : null;
  const liveEngine = useStockfishEngine({
    fen: engineFen,
    enabled: engineEnabled,
    multiPv: Math.max(ANALYSIS_FREE_RUN_MIN_MULTIPV, sfLines, sfArrows),
  });
  const engine =
    liveEngine.currentFen === engineFen
      ? liveEngine
      : { ...liveEngine, ...CLEARED_STOCKFISH_OUTPUT, currentFen: engineFen };

  // focusedFlaw: the open (or pending) line the board is currently "in" — its subtree
  // contains currentNodeId, OR its fork node equals currentNodeId (so the depth arrow
  // shows while parked at a just-opened line's fork). pendingFlaw is checked first: as
  // soon as it's set, handlePvChipClick also navigates to its fork
  // node, so this always matches BEFORE any previously-focused line would.
  const focusedFlaw = useMemo(
    () => findFocusedFlaw(isGameMode, currentNodeId, pendingFlaw, openLines, mainLine, nodes),
    [isGameMode, currentNodeId, pendingFlaw, openLines, mainLine, nodes],
  );

  // focusedPvLine: the ordered node array of the focused line — replaces the old
  // singleton pvLine as the input to the overlay memos below. Empty while the line is
  // still pending (not yet grafted) or when nothing is focused.
  const focusedPvLine = useMemo<NodeId[]>(() => {
    if (focusedFlaw == null) return [];
    const line = openLines.get(flawKey(focusedFlaw));
    if (line == null) return [];
    return buildFocusedPvLine(nodes, pvNodeIds, line.rootNodeId);
  }, [focusedFlaw, openLines, nodes, pvNodeIds]);

  // Contextual PV fetch: lazy-fetch for inline chip expansion (unconditional hook call).
  // Keyed on pendingFlaw when a line is being opened, else the focused (already-open)
  // line — react-query caches per (gameId, ply), so re-focusing an already-opened line
  // is a cache hit, not a re-fetch.
  const fetchFlaw = pendingFlaw ?? focusedFlaw;
  const {
    data: contextualTacticData,
    isFetching: contextualPending,
    isError: contextualError,
  } = useTacticLines(gameId, fetchFlaw?.ply ?? null, fetchFlaw != null && isGameMode);

  // Game-by-id fetch for full-game mode (existing endpoint, no new backend).
  // Unconditional hook call; enabled only when isGameMode (gameId is null otherwise).
  // `live: true` polls while analysis is pending/leased so a
  // freshly-enqueued bot game's eval chart appears in place once the job lands.
  const { data: gameData, isError: gameError } = useLibraryGame(
    isGameMode ? gameId : null,
    { live: true },
  );

  // This is "the EVAL DATA is ready", not "the game is ready" —
  // an unanalyzed game-mode card arrives with moves + phase_transitions but
  // eval_series/flaw_markers stay null, so the move list and board render from
  // gameData.moves while evalChartReady stays false. HOISTED here — the
  // background sweep's start effect needs this as its
  // readiness gate, and it must fire on the FALSE -> TRUE transition (a bot game
  // opened mid-tier-1-analysis), which this same `useLibraryGame({ live: true })`
  // poll already delivers. Single declaration; every other consumer below
  // (evalPending, the eval-chart render, the sweep) reads this ONE const.
  const evalChartReady =
    isGameMode &&
    gameId != null &&
    gameData?.eval_series != null &&
    gameData.flaw_markers != null &&
    gameData.phase_transitions != null &&
    gameData.moves != null;

  // The sweep is "armed" the moment evalChartReady flips true for
  // THIS gameId — same render, no one-tick delay (reading evalChartReady
  // directly avoids waiting on an effect to catch up; that delay is fine for
  // bookkeeping but not for the READINESS signal itself, which must fire the
  // instant the evals land, not one render later). `armedGameId` is sticky
  // protection against evalChartReady flickering false again for a game
  // already confirmed ready (e.g. a stale poll tick) — it never GATES the
  // initial transition. Reactive React state, not a ref: this project's lint
  // config (react-hooks/refs) forbids reading ref.current during render, and
  // `sweepArmedForGame` below is read during render.
  const [armedGameId, setArmedGameId] = useState<number | null>(null);
  useEffect(() => {
    if (!evalChartReady || gameId == null || armedGameId === gameId) return;
    setArmedGameId(gameId);
  }, [evalChartReady, gameId, armedGameId]);
  const sweepArmedForGame = gameId != null && (evalChartReady || armedGameId === gameId);

  // Per-ply STORED gem/great tier, straight from
  // EvalPoint.best_move_tier/maia_prob — the backend's authoritative
  // classify_best_move output. ply -> {tier, maiaProb}; only entries
  // with a non-null best_move_tier are kept (a null tier on a
  // stored row is a real "not gem/great" verdict, never "unknown"). Empty for
  // an unanalyzed game or free play (eval_series null).
  const storedGemGreatByPly = useMemo<Map<number, { tier: 'gem' | 'great'; maiaProb: number }>>(() => {
    const map = new Map<number, { tier: 'gem' | 'great'; maiaProb: number }>();
    const series = gameData?.eval_series;
    if (series == null) return map;
    // The analyzed board INTENTIONALLY shows BOTH players' stored gems/greats:
    // opponent gems are valuable study
    // context on the board, and resolveMarkerFor's byOpponent path renders the
    // "Your opponent found a gem move!" popover for them. This is DISTINCT from the
    // user-only badges/eval-chart dots/cycling (plyOwnership.isUserPly) —
    // those are "your gems/greats" stats, the board is a study surface. So NO user
    // filter here: every point with a non-null best_move_tier is kept (a
    // null tier is a real "not gem/great" verdict, never "unknown").
    for (const point of series) {
      // Narrow explicitly to 'gem'/'great' (not just
      // maia_prob != null) — best_move_tier's type now also includes
      // 'best'/'good', which maia_prob is never populated for,
      // but TS can't infer that runtime invariant from the maia_prob check alone.
      if (
        (point.best_move_tier === 'gem' || point.best_move_tier === 'great') &&
        point.maia_prob != null
      ) {
        map.set(point.ply, { tier: point.best_move_tier, maiaProb: point.maia_prob });
      }
    }
    return map;
  }, [gameData?.eval_series]);

  // Per-ply STORED best/good tier, straight from
  // EvalPoint.best_move_tier — mirrors storedGemGreatByPly's shape/no-user-filter
  // convention above (the board intentionally shows BOTH players' badges, a
  // study surface, not a "your stats" surface) but keeps only 'best'/'good'
  // (never 'gem'/'great', which storedGemGreatByPly already owns). maia_prob is
  // always null for best/good so there is no maia_prob filter
  // here, unlike storedGemGreatByPly.
  const storedBestGoodByPly = useMemo<Map<number, 'best' | 'good'>>(() => {
    const map = new Map<number, 'best' | 'good'>();
    const series = gameData?.eval_series;
    if (series == null) return map;
    for (const point of series) {
      if (point.best_move_tier === 'best' || point.best_move_tier === 'good') {
        map.set(point.ply, point.best_move_tier);
      }
    }
    return map;
  }, [gameData?.eval_series]);

  // True once this game's
  // eval_series is loaded — every EvalPoint on an analyzed game's eval_series
  // carries best_move_tier (defaulting null), so eval_series
  // readiness IS "this game has been checked for stored gem/great data"; a
  // null tier on a given mainline ply is the real, authoritative answer,
  // never "not yet checked" (row-absence is authoritative). Reuses
  // the STICKY `sweepArmedForGame` signal (not the possibly-flickering
  // `evalChartReady`) so this can never transiently flip false mid-poll. Both
  // live gem mechanisms below (`needParentGemGrade`, `useGemSweep`'s
  // `enabled`) gate on this so neither one re-derives a verdict the stored
  // path already owns.
  const gameHasStoredBestMoveData = sweepArmedForGame;

  // Free-play ELO default source — read from useUserProfile(), never useAuth().user
  // (no rating field there, cf. beta-gating memory).
  const { data: userProfile } = useUserProfile();

  // "You are here" ELO for the Maia surfaces, derived from game-mode
  // rating-at-game-time or the free-play blitz anchor, with user-override precedence.
  const { selectedElo, setSelectedElo, defaultElo, resetToDefault } = useMaiaEloDefault({
    isGameMode,
    gameData,
    profile: userProfile,
    // Default the ELO to whoever is to move — the opponent's rating on their
    // moves — so the Maia surfaces reflect the actual decision-maker.
    sideToMove: sideToMoveFromFen(position),
  });

  // The gem rung is a property of the GAME, not of
  // the view — pinned to whichever color actually made the move
  // (rating-at-game-time), never the reactive ELO slider. `selectedElo`
  // above keeps driving the live exploration overlay (Maia chart, WDL bar,
  // FlawChess Engine) exactly as before; this helper is read ONLY by the gem
  // detection block and the background sweep, so a single
  // source of truth exists for "what rung was this ply detected at" and a
  // slider nudge can never invalidate it. Reuses `deriveRawDefault` /
  // `clampToLadderBounds` (exported by useMaiaEloDefault.ts) rather
  // than re-deriving the `*_lichess_blitz ?? raw` fallback chain a second time.
  const pinnedEloForMover = useCallback(
    (mover: MoverColor): number =>
      clampToLadderBounds(deriveRawDefault(isGameMode, gameData, userProfile, mover) ?? FREE_PLAY_DEFAULT_ELO),
    [isGameMode, gameData, userProfile],
  );

  // Whose move the analysed position is — drives the Maia verdict's you/opponent
  // framing. False in free play (no opponent).
  const isOpponentToMove =
    isGameMode && gameData?.user_color != null && sideToMoveFromFen(position) !== gameData.user_color;

  // Play a named move from the Maia verdict prose as a free move.
  // The prose SANs are legal at the current position; resolve to from/to and hand
  // to makeMove, which advances into the existing line or forks a sideline.
  const playProseMove = (san: string): void => {
    try {
      const move = new Chess(position).move(san);
      if (move) makeMove(move.from, move.to);
    } catch {
      // SAN no longer legal (position changed under the prose) — ignore.
    }
  };

  // Maia-3 human-move model: full per-ELO curve + WDL for the
  // current position, no server round-trip. Gated on the Maia
  // card's own header switch (`maiaEnabled`); lazy loading is otherwise
  // already satisfied by the route-level React.lazy covering this whole page.
  // Note: this hook holds its OWN priority lease on the shared Maia worker
  // (the underlying Worker is shared with the
  // FlawChess Engine's own internal maiaQueue, but each keeps a
  // separate lease/cache/single-in-flight discipline) — turning this switch
  // off releases only this lease and must not starve the FlawChess Engine's
  // own `priority: false` policy source.
  // `fen: fastForwardRunning ? null : position` — this hook gates only via
  // `enabled` and otherwise passes the position unconditionally, so the run
  // suppression is the sole condition here. See the FAST-FORWARD SUPPRESSION
  // block at the `useStockfishEngine` call above for why the lever is `fen`.
  // `prefetchFen`: the next ply on the current line gets
  // its exact selected-ELO rung inferred right after the live position's (one
  // ~200 ms wasm inference), so stepping forward lands on a cache hit for the
  // eval bar and the FlawChess Engine's root policy instead of a fresh
  // inference. Computed inline (a string, cheap O(mainline) lookup). Needs no
  // fast-forward gate of its own: the hook never prefetches while `fen` is null.
  const maia = useMaiaEngine({
    fen: fastForwardRunning ? null : position,
    enabled: maiaEnabled,
    selectedElo,
    prefetchFen: nextLineFen(nodes, currentNodeId, mainLine),
  });

  // Session-only policy-temperature state, plain
  // useState mirroring the ELO slider's no-persistence behavior (no
  // localStorage/URL param) — resets to TEMPERATURE_DEFAULT on every page load.
  const [temperature, setTemperature] = useState(TEMPERATURE_DEFAULT);

  // The free run's settled disagreement moves fed
  // into the FlawChess root, exactly once per position. The VALUE is derived
  // by the effect further down (placed after `freeRunCommitted` and after
  // `flawChessEngine` itself exist, since it reads this hook's own output —
  // a feedback edge a `useMemo` cannot express, hence `useState` here rather
  // than a memo). `injectedForPositionRef` is the per-position exactly-once
  // latch that effect reads/writes.
  const [extraRootMoves, setExtraRootMoves] = useState<string[]>(NO_EXTRA_ROOT_MOVES);
  const injectedForPositionRef = useRef<string | null>(null);

  // FlawChess Engine (client-side MCTS search core):
  // gated on its own header switch (`flawChessEnabled`), independent of the
  // Stockfish and Maia switches. `selectedElo` is shared for both colors.
  // `temperature` reshapes
  // the root-mover's-own-side Maia policy before search and composes with the
  // findability ranking automatically (buildRankedLines reads child.prior).
  // `&& !fastForwardRunning`: see the FAST-FORWARD SUPPRESSION block at the
  // `useStockfishEngine` call above. `enabled` is untouched on purpose — it owns
  // the MCTS provider + worker pool lifecycle ("created once per enabled-lifetime").
  // Read through the same stale view as `engine` above (see STALE VIEW there).
  const flawChessFen = flawChessEnabled && !enginesSuppressed ? position : null;
  const liveFlawChessEngine = useFlawChessEngine({
    fen: flawChessFen,
    enabled: flawChessEnabled,
    elo: selectedElo,
    policyTemperature: temperature,
    extraRootMoves,
  });
  const flawChessEngine =
    liveFlawChessEngine.currentFen === flawChessFen
      ? liveFlawChessEngine
      : { ...liveFlawChessEngine, ...CLEARED_FLAWCHESS_OUTPUT, currentFen: flawChessFen };

  // Ply the move list top-aligns on first open: the plain entry ply, which is the node the
  // board navigates to. A deep link never opens a tactic line on its own (it used to, when
  // the entry ply carried a user tactic chip): that parked the board in a hypothetical
  // sideline, one ply early for a missed tactic, so Back/Forward stepped through moves that
  // were never played. Tactic lines now open only from a chip or the Explain bar.
  const initialAlignPly = initialPly ?? 0;

  // Orient the board to the player's color once. ONE
  // orientation source for BOTH modes: game mode learns the player's colour
  // from the backend (gameData.user_color), free play learns it from the URL
  // (?orientation=), so a bot game played as Black opens black-side-up. Black
  // games/lines open flipped; manual flips afterward win permanently
  // (hasAutoFlipped guard, inside useAnalysisRouteSeeding).
  const autoOrientation = isGameMode ? (gameData?.user_color ?? null) : urlOrientation;

  // Board-seeding effects (useAnalysisRouteSeeding.ts):
  // the six effects that imperatively seed board state via loadMainLine/
  // goToNode/insertPvLine in response to the URL/game-mode inputs above.
  // seededKey/pasteHandoffConsumed are returned because ONE more effect below
  // (the Import-tab paste-handoff consume effect) still reads/writes them.
  // Explain landing: fork preview, then the better move (missed lines).
  const enterExplainLine = useExplainLineEntry(currentNodeId, goToNode);
  const { seededKeyRef, pasteHandoffConsumedRef } = useAnalysisRouteSeeding({
    isGameMode,
    gameId,
    initialPly,
    lineSans,
    rootFenSeed,
    autoOrientation,
    gameData,
    pendingFlaw,
    contextualTacticData,
    openLines,
    mainLine,
    nextId,
    loadMainLine,
    goToNode,
    insertPvLine,
    enterExplainLine,
    setBoardFlipped,
    setPendingFlaw,
    setOpenLines,
  });

  // ── Derived values ────────────────────────────────────────────────────────────

  // Stockfish card loading skeleton — spins only while the standalone Stockfish
  // WASM is still initializing (the search runs independently
  // of the FlawChess Engine, so this does not depend on flawChessEnabled).
  const engineLoading = engineEnabled && !engine.isReady;
  // Mirrors engineLoading: true only while the FlawChess Engine's WorkerPool/
  // MaiaQueue are still spinning up. `isReady`
  // is backed by real asset readiness (both providers' `whenReady()`
  // settling), not merely by provider construction — so this flag is honest
  // for the same reason `engineLoading` above always was.
  const flawChessLoading = flawChessEnabled && !flawChessEngine.isReady;

  // The gate's own read of the unconditional asset bundle — the
  // page's ONLY store read (download progress lives exclusively in the gate modal).
  //
  // Bug fix: don't call the full `useEngineAssets(requiredEngineAssets())` for a
  // SINGLE boolean use below (`status !== 'unsupported'`): that subscribes the whole
  // page to every per-chunk download notification, re-rendering the board, charts
  // and every panel on the order of a thousand-plus times during a 45.7 MB
  // cold-start download. `useEngineAssetStatus()` returns just the status
  // PRIMITIVE, so `useSyncExternalStore`'s `Object.is` check skips the
  // re-render on a byte-only progress tick — only a real status transition
  // (idle -> downloading -> ready/failed/unsupported) re-renders this page.
  // `EngineReadyGate` (mounted below) still gets full byte-level progress via
  // its own internal `useEngineAssets` call — this narrowing does not touch
  // that.
  const engineAssetStatus = useEngineAssetStatus();

  const rootPly = fenToRootPly(rootFen);
  const currentPly = fenToRootPly(position);

  const canGoForward = useMemo(() => {
    for (const node of nodes.values()) {
      if (node.parentId === currentNodeId) return true;
    }
    return false;
  }, [nodes, currentNodeId]);

  // MovesByRatingChart emphasis: the SAN of the move that reached
  // the current node — true for both game mode (the played main-line/PV move) and
  // free play (the last move the user played), since both read the same node field.
  const playedSan = currentNodeId !== null ? (nodes.get(currentNodeId)?.san ?? null) : null;

  // MovesByRatingChart emphasis: the engine's current top-line first move, converted
  // to SAN at the current position. Prefer the standalone Stockfish top move (its
  // objective best); when Stockfish is off but the FlawChess Engine is on, fall back
  // to the top practical candidate so the best-move highlight still shows.
  const bestSan = useMemo(() => {
    const uci = engineEnabled
      ? (engine.pvLines[0]?.moves[0] ?? null)
      : flawChessEnabled
        ? (flawChessEngine.rankedLines[0]?.rootMove ?? null)
        : null;
    return bestSanFromPv(position, uci);
  }, [position, engineEnabled, engine.pvLines, flawChessEnabled, flawChessEngine.rankedLines]);

  // The 0.95-cumulative-mass candidate set at the
  // selected ELO, unioned with {bestSan, playedSan} — computed ONCE here and
  // consumed as one contributor to the grading union below (unionSans), plus
  // passed to the chart (as shownSans), replacing MovesByRatingChart's own
  // top-6-by-peak cap.
  // Must follow whichever rungs the chart is currently drawing, or the selected
  // series and the drawn rungs disagree — never gate this on maia.isLadderComplete.
  const shownSans = useMemo(
    () => selectCandidatesByMass(maia.perElo, selectedElo, playedSan, bestSan),
    [maia.perElo, selectedElo, playedSan, bestSan],
  );

  // Raw Maia move-probability-by-SAN
  // map at the selected ELO, computed ONCE here (the SAME rung the chart displays via
  // nearestByElo) and passed down to FlawChessAgreementVerdict as `rawProbBySan` — the verdict
  // gate must never call nearestByElo independently, so the prose can never contradict the chart.
  // Keeping this live is what
  // preserves the "SAME rung the chart displays" invariant above. For a
  // selectedElo roughly midway between two coarse rungs, the nearest rung
  // nearestByElo picks can shift once when the fill pass lands — that is the
  // invariant working as designed, not drift.
  const rawProbBySan = useMemo(
    () => nearestByElo(maia.perElo, selectedElo)?.moveProbabilities ?? {},
    [maia.perElo, selectedElo],
  );

  // The FC card's own top-`fcLines` displayed SANs,
  // converted from their root UCI moves — the FlawChess Engine's contribution
  // to the shared grading union below. Empty (a no-op contributor) whenever
  // the FC card is off, so the union reflects only active consumers.
  const flawChessDisplayedSans = useMemo(() => {
    if (!flawChessEnabled) return [];
    const sans: string[] = [];
    for (const line of flawChessEngine.rankedLines.slice(0, fcLines)) {
      const san = bestSanFromPv(position, line.rootMove);
      if (san !== null) sans.push(san);
    }
    return sans;
  }, [flawChessEnabled, flawChessEngine.rankedLines, position, fcLines]);

  // The free run has "committed" a bestmove for
  // the current position once it has at least one PV line and is no longer
  // mid-search. `pvLines` is cleared to `[]` on every FEN change and
  // `isAnalyzing` flips false only on a non-stale bestmove (useStockfishEngine.ts),
  // so this pairing never reads a stale prior-position PV as committed.
  const freeRunCommitted = engine.pvLines.length > 0 && !engine.isAnalyzing;

  // The deduplicated, sorted union of the Maia chart's shownSans, the FC card's
  // displayed SANs, and — once the free run has committed a bestmove for this
  // position — EVERY root SAN of the free run (its width is
  // max(2, SF lines, SF arrows), so with a wide setting the card and arrows
  // rank over all of them). This closes the "no uncovered displayed move"
  // gap: the grading union now contains everything the Stockfish card shows,
  // not just what Maia/FlawChess independently surface. Sorted + deduped via the SAME single `Array.from(new
  // Set(...)).sort()` (mirroring the grading hook's own candidatesKey pattern)
  // so a re-throttle of the SAME top moves produces the same array and does
  // not re-trigger the search.
  const unionSans = useMemo(() => {
    const maiaSans = maiaEnabled ? shownSans : [];
    const fcSans = flawChessEnabled ? flawChessDisplayedSans : [];
    const freeRunSans: string[] = [];
    if (freeRunCommitted) {
      for (const line of engine.pvLines) {
        const san = bestSanFromPv(position, line.moves[0] ?? null);
        if (san !== null) freeRunSans.push(san);
      }
    }
    return Array.from(new Set([...maiaSans, ...fcSans, ...freeRunSans])).sort();
  }, [maiaEnabled, shownSans, flawChessEnabled, flawChessDisplayedSans, freeRunCommitted, engine.pvLines, position]);

  // Supply the free run's settled root
  // first-moves (UCIs) to the FlawChess search exactly once per position, on
  // genuine disagreement only. Distinct from `unionSans` above in TWO
  // load-bearing ways: (1) stays in raw UCI form (SearchBudget.extraRootMoves
  // is `string[]` of UCIs, not SANs), and (2) MUST return the SAME shared
  // `NO_EXTRA_ROOT_MOVES` reference on every no-op branch — this value feeds
  // `useFlawChessEngine`'s search-restart effect deps (unionSans does not),
  // so an unstable identity here would abort+restart the FlawChess search on
  // every Stockfish info-line update during the ~1.5-2s pre-commit window.
  useEffect(() => {
    // (1) Latch reset: navigating away (or back) to a DIFFERENT position
    // clears the per-position latch so a revisited position can inject again.
    if (injectedForPositionRef.current !== null && injectedForPositionRef.current !== position) {
      injectedForPositionRef.current = null;
    }
    // (2a) Bug fix: with a side disabled, that
    // hook's `fen` prop is `null` (see the `engineEnabled && !fastForwardRunning ? position : null` /
    // `flawChessEnabled && !fastForwardRunning ? position : null` call sites above), so its
    // `currentFen` pins to `null` forever, the (2b) staleness guard below
    // returns on every run, and step (4)'s sentinel reset is unreachable —
    // a previously latched extraRootMoves array kept feeding every subsequent
    // position's search budget even while that side stayed off. Placed
    // BEFORE the (2) latch check (a latched position must still reset) but
    // clears the latch too, so re-enabling can inject afresh; nothing can
    // latch while disabled since this branch returns before step (3). Reuses
    // the SAME identity-preserving updater step (4) uses, so the shared
    // NO_EXTRA_ROOT_MOVES reference contract holds.
    if (!engineEnabled || !flawChessEnabled) {
      injectedForPositionRef.current = null;
      setExtraRootMoves((prev) => (prev === NO_EXTRA_ROOT_MOVES ? prev : NO_EXTRA_ROOT_MOVES));
      return;
    }

    // (2) Latch check: the exactly-once guarantee. Without this, a
    // later rankedLines update that now contains the injected move would look
    // like "nothing missing", reset extraRootMoves to the sentinel, and
    // restart the search a second time — oscillating.
    if (injectedForPositionRef.current === position) return;

    // (2b) Staleness guard: this effect fires in the
    // SAME passive-effect flush as useFlawChessEngine's and useStockfishEngine's
    // OWN FEN-reset effects (both declared earlier in this component's body).
    // A `setState` call inside those sibling effects does not retroactively
    // update the closure values THIS effect already captured from the
    // just-completed render — so the moment `position` changes, this
    // effect's closure can still hold `flawChessEngine.rankedLines` /
    // `engine.pvLines` from the PREVIOUS position while `position` itself is
    // already the new value. `bestSanFromPv`'s incidental legality check
    // below is not a reliable staleness guard on its own — a stale UCI is
    // often ALSO legal in the new position (e.g. a sibling-branch navigation
    // that preserves side-to-move parity), which would otherwise let step
    // (3) compute `missing` from stale data and permanently latch a spurious
    // candidate for the new position. Bail out here whenever either hook's
    // `currentFen` has not yet caught up to `position`; this same effect
    // re-fires (via the `engine.pvLines/flawChessEngine.rankedLines` deps
    // below) once each hook's own reset — and eventually its real re-search
    // commit — lands for the new position.
    if (flawChessEngine.currentFen !== position || engine.currentFen !== position) {
      return;
    }

    // (3) Compute `next`.
    let next: string[] = NO_EXTRA_ROOT_MOVES;
    if (flawChessEnabled && freeRunCommitted && flawChessEngine.rankedLines.length > 0) {
      const organicUcis = new Set(flawChessEngine.rankedLines.map((line) => line.rootMove));
      const candidateUcis = [engine.pvLines[0]?.moves[0], engine.pvLines[1]?.moves[0]].filter(
        (uci): uci is string => uci !== undefined,
      );
      const missing = candidateUcis.filter(
        (uci) => bestSanFromPv(position, uci) !== null && !organicUcis.has(uci),
      );
      if (missing.length > 0) next = Array.from(new Set(missing)).sort();
    }

    // (4) Commit.
    if (next === NO_EXTRA_ROOT_MOVES) {
      setExtraRootMoves((prev) => (prev === NO_EXTRA_ROOT_MOVES ? prev : NO_EXTRA_ROOT_MOVES));
    } else {
      injectedForPositionRef.current = position;
      setExtraRootMoves(next);
    }
    // Accepted cost (documented, not a bug to fix): on navigating AWAY from a
    // position that had an injection, extraRootMoves resets to the sentinel,
    // and because useFlawChessEngine debounces its FEN the reset can reach
    // the hook up to one debounce window (RAPID_STEP_DEBOUNCE_MS) before the
    // new FEN does — producing one extra abort+restart of a search that is
    // about to be superseded anyway. Deliberately not engineered away.
  }, [
    engineEnabled,
    flawChessEnabled,
    freeRunCommitted,
    engine.pvLines,
    engine.currentFen,
    flawChessEngine.rankedLines,
    flawChessEngine.currentFen,
    position,
  ]);

  // The shared grading run is
  // gated on EITHER display consumer being active — fen/enabled are always
  // paired on this same condition below so the worker is never alive-but-
  // positionless.
  const gradingEnabled = maiaEnabled || flawChessEnabled;

  // A SECOND, independent
  // Stockfish worker that grades the FC∪Maia candidate union via one
  // searchmoves-restricted MultiPV search. This shared run powers BOTH
  // the Moves-by-Rating chart (via qualityBySan) and the FC card's reconciled
  // evals (via evalLookup below), so it is gated on `maiaEnabled ||
  // flawChessEnabled` (gradingEnabled). It never touches the `engine`
  // (useStockfishEngine) instance or its consumers.
  // `&& !fastForwardRunning`: the grading run is a FOURTH live engine and
  // carries the identical 150ms fire-immediately branch, so it resonates with the
  // replay cadence exactly like the three named in the FAST-FORWARD SUPPRESSION
  // block at the `useStockfishEngine` call above. Leaving it out would leave the
  // uneven-move-sound cause partly unfixed. `enabled` stays paired with
  // `gradingEnabled` alone, so the worker is never alive-but-positionless in any
  // state that outlives a run.
  const grading = useStockfishGradingEngine({
    fen: gradingEnabled && !enginesSuppressed ? position : null,
    candidateSans: unionSans,
    enabled: gradingEnabled,
  });

  // Engine-line reconciliation cluster (useAnalysisEngineLines.ts):
  // from the shared grading run's result to the
  // single reconciled argmax + move-quality map every display consumer on
  // the page reads instead of re-deriving its own.
  const {
    reconciledBestSan,
    reconciledStockfishLine,
    reconciledBestEval,
    reconciledRankedLines,
    flawChessRankedLinesForVerdict,
    reconciledPvLines,
    qualityBySanWithGem,
    engineTopLines,
  } = useAnalysisEngineLines({
    position,
    currentNodeId,
    nodes,
    mainLine,
    isOnMainLine,
    bestSan,
    freeRunCommitted,
    flawChessEnabled,
    engine,
    flawChessEngine,
    maia,
    grading,
    pinnedEloForMover,
    storedGemGreatByPly,
    gameHasStoredBestMoveData,
    fcLineCount: fcLines,
    // Arrows beyond the card's line count still read the same ranking
    // (EngineLines slices to sfLines for display).
    sfRankCount: Math.max(sfLines, sfArrows),
  });

  // ── Derived values (game mode — new) ─────────────────────────────────────────

  // Eval-chart sync ply: the board's current main-line ply, or the
  // fork point (nearest main-line ancestor) when off the main line. Drives the eval-
  // chart slider so navigating the move list / board keeps the chart in sync; on a
  // sideline it parks the slider at the position the sideline branches from, which is
  // also the natural starting point for scrubbing back onto the main line.
  const evalChartPly = useMemo<number | null>(() => {
    if (!isGameMode || currentNodeId === null) return null;
    if (isOnMainLine(currentNodeId)) {
      const idx = mainLine.indexOf(currentNodeId);
      return idx >= 0 ? idx : null;
    }
    let id: NodeId | null = nodes.get(currentNodeId)?.parentId ?? null;
    while (id !== null) {
      if (isOnMainLine(id)) {
        const idx = mainLine.indexOf(id);
        return idx >= 0 ? idx : null;
      }
      id = nodes.get(id)?.parentId ?? null;
    }
    return null;
  }, [isGameMode, currentNodeId, mainLine, nodes, isOnMainLine]);

  // Per-side remaining clock at the current position. eval_series
  // carries the mover's remaining clock per ply (even ply = White, odd = Black,
  // 0-based on moves — same convention as game_positions.ply and mainLine indexing).
  // Walk up to the current ply, keeping the latest clock seen for each side.
  // clock_seconds is null for imports without %clk (e.g. some chess.com games), so
  // that side simply shows no clock.
  const playerClocks = useMemo<{ white: number | null; black: number | null }>(() => {
    const series = gameData?.eval_series;
    if (!isGameMode || series == null) return { white: null, black: null };
    const ply = evalChartPly ?? -1;
    let white: number | null = null;
    let black: number | null = null;
    for (const point of series) {
      if (point.ply > ply) break; // eval_series is ply-ascending
      if (point.clock_seconds == null) continue;
      if (point.ply % 2 === 0) white = point.clock_seconds;
      else black = point.clock_seconds;
    }
    return { white, black };
  }, [isGameMode, gameData?.eval_series, evalChartPly]);

  // Fast-forward stop set: blunder/mistake and gem/great plies. Both sides by
  // default, matching the board's both-sides highlight display; narrowed to the
  // user's plies when the Jump setting is on. Highlight display is untouched,
  // only the Jump stops are filtered (see computeFastForwardStops).
  const jumpOwnMovesOnly = useJumpOwnMovesOnly();
  const fastForwardStopPlies = useMemo<Set<number>>(() => {
    if (!isGameMode) return new Set<number>();
    return computeFastForwardStops({
      flawMarkers: gameData?.flaw_markers,
      evalSeries: gameData?.eval_series,
      userColor: gameData?.user_color,
      ownMovesOnly: jumpOwnMovesOnly,
    });
  }, [isGameMode, gameData?.flaw_markers, gameData?.eval_series, gameData?.user_color, jumpOwnMovesOnly]);

  // evalChartPly (not a raw currentPly) is deliberate: from a sideline it
  // resolves to the fork point, so a fast-forward started from a sideline
  // resumes along the main line and leaves the sideline in the tree one
  // click away — the same behavior the eval-chart scrub already has.
  const fastForward = useFastForward({
    enabled: isGameMode,
    mainLine,
    currentNodeId,
    currentPly: evalChartPly,
    stopPlies: fastForwardStopPlies,
    goToNode,
    onRunningChange: setFastForwardRunning,
  });

  // Multi-active chip highlight: every currently OPEN or
  // pending-open chip's key, so multiple tactic chips can read "on" simultaneously
  // (flat siblings) instead of a single activePvNodeId/activePvOrientation match.
  const activePvKeys = useMemo<Set<string>>(() => {
    const keys = new Set<string>();
    for (const key of openLines.keys()) keys.add(key);
    if (pendingFlaw != null) keys.add(flawKey(pendingFlaw));
    return keys;
  }, [openLines, pendingFlaw]);

  // Contextual overlay PV ply (0 = fork position, 1+ = steps into the focused PV).
  const contextualCurrentPly =
    currentNodeId !== null ? focusedPvLine.indexOf(currentNodeId) + 1 : 0;

  // onStoredLine for contextual overlay: true only when on the PV sideline itself.
  const contextualOnStoredLine = currentNodeId !== null && isOnPvLine(currentNodeId);

  // Game-mode overlay: precomputed blue best-move arrow + tactic depth
  // overlay + eval bar, with the live engine supplying only the grey 2nd-best line.
  // The eval-bar passthrough params (engineEvalCp/
  // Mate/Depth) are `reconciledBestEval`'s fields, not the raw free-run
  // eval, so no evalLookup bypass reads the unreconciled value. Off the main
  // line, useGameOverlay's own enginePassthrough branch surfaces these
  // unchanged; on the main line the precomputed game eval wins.
  const gameOverlay = useGameOverlay({
    enabled: isGameMode,
    engineEnabled,
    evalSeries: gameData?.eval_series,
    flawMarkers: gameData?.flaw_markers,
    mainLine,
    currentNodeId,
    isOnMainLine,
    lastMove,
    enginePvLines: engine.pvLines,
    engineEvalCp: reconciledBestEval.evalCp,
    engineEvalMate: reconciledBestEval.evalMate,
    engineDepth: reconciledBestEval.depth,
  });

  // ── Live free-move classification ────────────────────────────────────
  // Cache each position's COMPLETED engine eval (white POV) keyed by FEN. The engine
  // only sets evalCp/evalMate once a search finishes (null while analyzing), so a
  // non-null value here is a depth-complete eval for the current position. Held in
  // state (not a ref) so reading it during render is legitimate; updates are
  // low-frequency (one per completed ~1.5s search) and no-op when unchanged.
  const [engineEvalByFen, setEngineEvalByFen] = useState<
    Map<string, { cp: number | null; mate: number | null }>
  >(() => new Map());
  useEffect(() => {
    if (!engineEnabled) return;
    if (engine.evalCp == null && engine.evalMate == null) return;
    setEngineEvalByFen((prev) => {
      const existing = prev.get(position);
      if (existing && existing.cp === engine.evalCp && existing.mate === engine.evalMate) {
        return prev; // unchanged — skip the re-render
      }
      const next = new Map(prev);
      next.set(position, { cp: engine.evalCp, mate: engine.evalMate });
      // Rough FIFO cap (Map preserves insertion order) so a long session can't grow it
      // without bound.
      if (next.size > LIVE_EVAL_CACHE_MAX) {
        const oldest = next.keys().next().value;
        if (oldest !== undefined) next.delete(oldest);
      }
      return next;
    });
  }, [position, engine.evalCp, engine.evalMate, engineEnabled]);

  // A per-FEN retention cache for the
  // Maia curve, mirroring engineEvalByFen exactly — useMaiaEngine only exposes
  // CURRENT-position data, but gem detection (C1: hard-to-find) needs the PARENT
  // position's Maia curve once the user has navigated to the child. Retained
  // while each position is current; read back below (parentFen-keyed) once it's
  // the parent. Maia is fast and reliably wins the navigation race, so caching it
  // is safe; the Stockfish grade (C2) is instead fetched on demand per node (see
  // the gem block below) rather than cached per FEN, which would race.
  const [maiaCurveByFen, setMaiaCurveByFen] = useState<Map<string, MoveCurvePoint[]>>(
    () => new Map(),
  );
  useEffect(() => {
    // This cache feeds gem detection, a
    // WAIT-FOR-COMPLETE consumer — writing an 11-rung coarse curve here would
    // poison a later classification. Don't use `perElo.length === 0` as the
    // completeness proxy (a non-empty curve may be a coarse partial one); gate
    // on the explicit flag.
    if (!maiaEnabled || !maia.isLadderComplete) return;
    // Bug fix: useMaiaEngine clears its result one commit
    // AFTER `position` changes, so on the navigation commit `maia.perElo`
    // still holds the PARENT's curve — writing it under the child's FEN would
    // poison the cache (a rapid two-step navigation then classifies the
    // grandchild's arrival move against the wrong position's policy map).
    // Only cache when the hook says the curve belongs to the shown position.
    if (maia.resultFen !== position) return;
    setMaiaCurveByFen((prev) => {
      const existing = prev.get(position);
      if (existing === maia.perElo) return prev; // unchanged (stable ref) — skip re-render
      const next = new Map(prev);
      next.set(position, maia.perElo);
      if (next.size > LIVE_EVAL_CACHE_MAX) {
        const oldest = next.keys().next().value;
        if (oldest !== undefined) next.delete(oldest);
      }
      return next;
    });
  }, [position, maia.perElo, maia.resultFen, maia.isLadderComplete, maiaEnabled]);

  // FEN of the position BEFORE the current move — the live classifier's "best before".
  const parentFen = useMemo<string | null>(() => {
    if (currentNodeId === null) return null;
    const node = nodes.get(currentNodeId);
    if (!node) return null;
    if (node.parentId === null) return rootFen;
    return nodes.get(node.parentId)?.fen ?? rootFen;
  }, [currentNodeId, nodes, rootFen]);

  // Mainline ply index of the CURRENT node, or
  // -1 for free-variation nodes / no selection. Shared by the sweep's "already
  // resolved this ply?" check, needParentGemGrade's double-work guard below, and
  // both marker memos' book/sweep-gem gates — one computation, several readers.
  //
  // Bug fix (Explain bar): this used to gate on isOnMainLine(), which reads the board's
  // stateRef — synced AFTER render. On the commit where loadMainLine lands the ref still
  // held the empty previous tree, so the memo cached -1 and never recomputed when the
  // cursor already sat on the target node (deep link to the last ply). indexOf on the
  // render's own mainLine is the same test (-1 when absent) without the stale read.
  const currentMainlinePly = useMemo(
    () => (currentNodeId !== null ? mainLine.indexOf(currentNodeId) : -1),
    [currentNodeId, mainLine],
  );

  // Contextual Explain bar (SEED-208): prefetch, state and handlers live in the hook.
  const explainBarControls = useExplainBar({
    isGameMode,
    gameId,
    flawMarkers: gameData?.flaw_markers,
    landingPly: currentMainlinePly,
    pendingFlaw,
    focusedFlaw,
    openLines,
    fastForwardRunning,
    nodes,
    currentNodeId,
    mainLine,
    goToNode,
    goForward,
    goBack,
    deleteSubtree,
    enterExplainLine,
    setPendingFlaw,
    setOpenLines,
  });

  // Live classification applies only to freely-played moves off the precomputed line:
  // any node that is NOT a game main-line node (game mode) and NOT a grafted PV node
  // (those are best-play lines). In free-play mode every played node qualifies.
  const liveFlawActive =
    currentNodeId !== null &&
    !(isGameMode && isOnMainLine(currentNodeId)) &&
    !isOnPvLine(currentNodeId);

  const parentEval = parentFen != null ? engineEvalByFen.get(parentFen) ?? null : null;

  // Deterministic eval for a terminal (checkmate/draw) displayed position — the live
  // engine reports an ambiguous `mate 0` there, which read as the 0.5 midpoint and
  // graded a mating move as a blunder. Drives both the live
  // classification below and the right eval bar.
  const terminalEval = useMemo(() => terminalPositionEval(position), [position]);

  // Game-over state of the shown position, for the FlawChess card's terminal row
  // terminalPositionEval reports checkmate as a mate score and a
  // draw as cp 0; a terminal root has no legal moves so the engine ranks nothing.
  const flawChessTerminalOutcome: 'checkmate' | 'draw' | null =
    terminalEval == null ? null : terminalEval.mate != null ? 'checkmate' : 'draw';

  const liveFlaw = useLiveMoveFlaw({
    active: liveFlawActive,
    parentFen,
    parentEval,
    // On a checkmate the child position is decisive for the mover, so the mating move
    // reads clean (green) instead of a blunder; a genuine stalemate-when-winning still
    // flags because its cp-0 child correctly drops the mover's expected score.
    childEvalCp: terminalEval ? terminalEval.cp : engine.evalCp,
    childEvalMate: terminalEval ? terminalEval.mate : engine.evalMate,
    lastMove,
  });

  // Persist each freely-played node's live blunder/mistake classification, keyed by node id.
  // Two purposes: (1) the move-list glyph stays on EVERY sideline move
  // the user has stepped through, not just the current one; (2) it caches the per-node
  // classification so returning to an earlier sideline move re-shows its icon without waiting
  // on the live engine to re-grade it. (The eval VALUE is already cached by FEN in
  // engineEvalByFen above; this caches the derived classification per node.)
  const [liveFlawByNode, setLiveFlawByNode] = useState<Map<NodeId, FlawSeverity>>(
    () => new Map(),
  );
  useEffect(() => {
    if (!liveFlawActive || currentNodeId === null) return;
    const severity = liveFlaw.squareMarkers[0]?.severity;
    // Only blunder/mistake paint a glyph; skip while still pending (squareMarkers is empty
    // until both parent and child evals complete) or when the move grades clean/inaccuracy.
    if (severity !== 'blunder' && severity !== 'mistake') return;
    setLiveFlawByNode((prev) => {
      if (prev.get(currentNodeId) === severity) return prev; // unchanged — skip re-render
      const next = new Map(prev);
      next.set(currentNodeId, severity);
      // FIFO cap (Map preserves insertion order) mirrors the eval-cache bound.
      if (next.size > LIVE_EVAL_CACHE_MAX) {
        const oldest = next.keys().next().value;
        if (oldest !== undefined) next.delete(oldest);
      }
      return next;
    });
  }, [liveFlawActive, currentNodeId, liveFlaw]);

  // Phase 266: a sideline blunder also gets a facepalm score and type, like a stored one. The
  // hook reads the lines and Maia curves the board already has and asks the server once per
  // (position, move, rating).
  // Review fix: gate on the FINISHED search (`!isAnalyzing`), not on a non-null eval. The engine
  // commits eval and lines from the first info line, so the eval gate sent a one-move line: the
  // score came back null (and stuck) or read a missed win as zero. The engine empties `pvLines`
  // and sets `currentFen` in the same commit when the position changes, and new lines only arrive
  // while `isAnalyzing` is true, so this pairing is always the final line of `position`.
  const completedPv = useMemo(
    () =>
      engineEnabled && engine.currentFen === position && !engine.isAnalyzing && engine.pvLines.length > 0
        ? engine.pvLines[0]?.moves
        : undefined,
    [engineEnabled, engine.currentFen, engine.isAnalyzing, engine.pvLines, position],
  );
  // The shown position's line as the best line of the next move played from it: unlike the
  // refutation line it may come from a running search once that is deep enough, so a blunder
  // played before the 1.5 s search ends still gets a score (bestLineCandidate).
  const facepalmBestLine = useMemo(
    () =>
      engineEnabled && engine.currentFen === position
        ? bestLineCandidate(engine.pvLines[0], !engine.isAnalyzing)
        : undefined,
    [engineEnabled, engine.currentFen, engine.isAnalyzing, engine.pvLines, position],
  );
  const liveFacepalmByNode = useLiveFacepalm({
    isLiveBlunder: liveFlawActive && liveFlaw.squareMarkers[0]?.severity === 'blunder',
    currentNodeId,
    nodes,
    rootFen,
    parentFen,
    position,
    completedPv,
    bestLine: facepalmBestLine,
    maiaCurveByFen,
    // Partial ladders too (the complete-only cache above serves gem detection).
    currentMaiaCurve: maiaEnabled && maia.resultFen === position ? maia.perElo : undefined,
    pinnedEloForMover,
  });
  // The live flaw as drawn: its blunder marker becomes "???" at or above the facepalm cut.
  const liveFlawShown = useMemo(
    () => withFacepalmMarker(liveFlaw, currentNodeId !== null ? liveFacepalmByNode.get(currentNodeId) : undefined),
    [liveFlaw, currentNodeId, liveFacepalmByNode],
  );

  // Gem-move detection. Broader gate than
  // liveFlawActive — coverage is required on EVERY visited node, mainline AND free
  // variations, both colors — so this deliberately has NO isGameMode/isOnMainLine/
  // isOnPvLine exclusion.
  const gemActive = currentNodeId !== null && parentFen !== null;

  // The numbers behind a detected gem, surfaced in the move-list gem popover — the
  // ELO rung it was found at, the Maia probability of the move at that rung, and
  // whether the OPPONENT (not the user) played it (game mode only; switches the
  // popover heading).
  type GemDetail = { maiaProbability: number; elo: number; byOpponent: boolean };

  // Sticky per-node gem RESOLUTION. `has(nodeId)` means the node's arrival move has
  // been graded and resolved — the gate that stops us re-grading it. A non-null
  // value is a confirmed gem (shows the badge, carries its popover detail); an
  // explicit `null` is a graded-and-rejected node. Populated ONLY by the on-demand
  // parent-grade effect below — NOT a per-FEN grade cache.
  //
  // Don't cache the C2 grade per FEN: it would be written only when the parent's
  // grading pass COMPLETED while the parent was the current position. Play the move
  // before that finished and the parent — no longer current — was never graded
  // again, so the gem never showed. The grade is fetched on demand for the node
  // instead, so it appears regardless of timing.
  const [gemByNode, setGemByNode] = useState<Map<NodeId, GemDetail | null>>(() => new Map());

  // C1 (hard to find): the arrival move into the current node and its Maia
  // probability at the PARENT rung, read from the reliably-cached parent Maia curve
  // (Maia is fast and wins the navigation race). Cheap, so it gates whether we
  // bother spinning up a Stockfish pass on the parent at all — gems are rare by
  // construction, so this passes infrequently. The rung
  // is PINNED to the mover's own rating-at-game-time, not the reactive ELO
  // slider — a gem is a property of the game, not of the view, and pinning is
  // what makes a background sweep cacheable at all (otherwise every slider
  // nudge would invalidate the whole sweep).
  const gemC1 = useMemo<{ playedSan: string; maiaProbability: number } | null>(() => {
    if (!gemActive || currentNodeId === null || parentFen === null) return null;
    const playedSan = nodes.get(currentNodeId)?.san ?? null;
    if (playedSan === null) return null;
    const parentCurve = maiaCurveByFen.get(parentFen);
    if (parentCurve === undefined) return null; // parent Maia not cached yet — wait
    const pinnedElo = pinnedEloForMover(sideToMoveFromFen(parentFen));
    const maiaProbability = nearestByElo(parentCurve, pinnedElo)?.moveProbabilities[playedSan] ?? null;
    if (maiaProbability === null || maiaProbability > GEM_MAIA_MAX_PROB) return null;
    return { playedSan, maiaProbability };
  }, [gemActive, currentNodeId, parentFen, nodes, maiaCurveByFen, pinnedEloForMover]);

  // The sweep's resolved ply indices (synced
  // from `sweep.gemByPly` by an effect declared AFTER `sweep`, below), read by
  // needParentGemGrade to avoid re-grading a ply the sweep already answered.
  // React state — not sweep.gemByPly directly — breaks what would otherwise be
  // a circular dependency: needParentGemGrade also feeds the sweep's OWN
  // liveBusy input, so it cannot depend on the CURRENT render's sweep output;
  // reading a value the sync effect populated on a PRIOR commit is fine. State
  // (not a ref) because this project's lint config (react-hooks/refs) forbids
  // reading ref.current during render, and needParentGemGrade is read during
  // render — the sync effect's setState also means "the sweep just resolved
  // this ply" now genuinely re-renders, rather than silently going stale.
  const [sweepResolvedPlies, setSweepResolvedPlies] = useState<ReadonlySet<number>>(
    () => new Set(),
  );

  // Once the current node is
  // a MAINLINE ply of an ANALYZED game, the stored backend tier already owns
  // the verdict for it (present or authoritatively null) — the live-at-cursor
  // C2 confirmation (below) must never re-derive it. Off-mainline nodes
  // (currentMainlinePly === -1) have no stored row by construction and are
  // untouched by this gate.
  const currentNodeCoveredByStoredData = gameHasStoredBestMoveData && currentMainlinePly >= 0;

  // Grade the PARENT to confirm C2 (only good move) only when the arrival move is a
  // rare gem candidate (C1 passed) AND this node is not already resolved — by
  // the live path's own sticky cache, by the sweep, or
  // the stored backend tier.
  const needParentGemGrade =
    gemC1 !== null &&
    currentNodeId !== null &&
    !gemByNode.has(currentNodeId) &&
    !currentNodeCoveredByStoredData &&
    !(currentMainlinePly >= 0 && sweepResolvedPlies.has(currentMainlinePly));

  // Parent FEN of mainLine[i] — the position BEFORE
  // moves[i] was played. i===0 is the game's root position; MoveNode.fen is the
  // FEN AFTER the move (useAnalysisBoard.ts), so the parent is the PRECEDING
  // mainline node's fen. noUncheckedIndexedAccess-safe — an out-of-range i
  // degrades to null, never throws.
  const fenAtPly = useCallback(
    (i: number): string | null => {
      if (i === 0) return rootFen;
      const prevNodeId = mainLine[i - 1];
      if (prevNodeId === undefined) return null;
      return nodes.get(prevNodeId)?.fen ?? null;
    },
    [mainLine, nodes, rootFen],
  );

  // Free prefilter: the whole mainline's sweep-eligible candidates — pure
  // data, zero engine work, computed once per (game, eval data) change. Empty
  // whenever the eval data isn't ready (unanalyzed game, lazy path).
  const sweepCandidates = useMemo<SweepCandidate[]>(() => {
    if (!evalChartReady || gameData?.moves == null || gameData.eval_series == null) return [];
    return selectSweepCandidates(gameData.moves, gameData.eval_series, gameData.opening_ply_count, fenAtPly);
  }, [evalChartReady, gameData, fenAtPly]);

  // Each sweep candidate is classified at ITS OWN mover's pinned rung —
  // the SAME helper (pinnedEloForMover) the live gem path uses, so the sweep
  // and the live path can never classify the same ply at different rungs.
  const pinnedEloForPly = useCallback(
    (plyIndex: number): number => {
      const fen = fenAtPly(plyIndex);
      return fen === null ? FREE_PLAY_DEFAULT_ELO : pinnedEloForMover(sideToMoveFromFen(fen));
    },
    [fenAtPly, pinnedEloForMover],
  );

  // The user's color, narrowed from the wire's plain `string` to MoverColor —
  // null in free play (no game) or for a malformed value (never trusted as-is).
  const sweepUserColor: MoverColor | null =
    isGameMode && (gameData?.user_color === 'white' || gameData?.user_color === 'black')
      ? gameData.user_color
      : null;

  // The REAL "live engines are busy" signal the
  // sweep must yield to. Don't pass only `needParentGemGrade`: it is
  // true only while the rare live gem-C2 confirmation is pending, so the
  // yield-to-cursor guard would be inert and the sweep would fire a fresh Maia inference + a
  // Stockfish `go` on essentially every navigation, straight into whatever the
  // free-run / grading / Maia / FlawChess-pool engines were already doing. Every
  // term below is declared ABOVE this call and none depend on the sweep (no
  // circularity — see the sweepResolvedPlies note above). The live per-node
  // gem-grade (`gemGrading`) is declared AFTER this call, but `needParentGemGrade`
  // gates its very existence (`enabled: … && needParentGemGrade`), so including
  // needParentGemGrade here already covers the whole live-gem-grade window.
  const liveEnginesBusy =
    engine.isAnalyzing ||
    maia.isAnalyzing ||
    grading.isGrading ||
    flawChessEngine.isSearching ||
    needParentGemGrade;

  // The background gem sweep — its OWN
  // dedicated Maia + Stockfish worker instances (useGemSweep.ts),
  // never the live `maia`/`grading`/`gemGrading` instances above. `enabled`
  // requires the readiness transition to have armed for THIS game AND
  // the same grading-card gate the live path uses (no point sweeping when
  // neither Maia nor FlawChess panel wants gem data). `liveBusy` yields to ANY
  // busy live engine, honoring the documented contract on both
  // UseGemSweepOptions and SweepDispatchInput — the live path is the one thing
  // the sweep must never race for CPU.
  //
  // Fallback-only gate — `!gameHasStoredBestMoveData` — so the sweep never
  // re-sweeps a
  // mainline the stored backend data already owns. Because the sweep's own
  // candidates (`sweepCandidates` above) require `evalChartReady` to be
  // non-empty, and `gameHasStoredBestMoveData` mirrors that same readiness
  // signal, this makes the sweep structurally inert for any analyzed game's
  // mainline going forward — its dedicated-worker machinery is retained
  // as the documented free-play/no-stored-data
  // fallback (see useGemSweep.ts's file header).
  //
  // `&& !fastForwardRunning` closes a trap the engine
  // suppression above would otherwise spring. Nulling the four live engines'
  // `fen` drives `liveEnginesBusy` to FALSE, and that is precisely the signal
  // this sweep treats as permission to run — so the suppression alone would
  // unleash the background sweep during the replay, exactly when the main
  // thread must stay quiet. The sweep is structurally inert for an ANALYZED
  // game (it is a fallback-only path via
  // `!gameHasStoredBestMoveData`), but an UNANALYZED game has an empty
  // fast-forward stop set, so a run there travels all the way to the terminal
  // ply with the sweep live — that is the case this guard exists for.
  //
  // The lever is `liveBusy`, NOT `enabled` — and that distinction is the same
  // reasoning applied to this hook. `enabled` here is a WORKER-LIFECYCLE
  // gate, not merely a dispatch gate: it flows `enabled -> effectiveEnabled ->
  // engineEnabled`, which is the `enabled` argument of this hook's own
  // dedicated `useMaiaEngine` and `useStockfishGradingEngine` calls (inside
  // useGemSweep). Gating it on `!fastForwardRunning`
  // would therefore tear down a Maia ONNX worker and a Stockfish WASM worker at
  // run start and respawn them on landing — a model reload arriving exactly
  // when the user has just landed on the position they wanted to look at, on
  // every single press. That is the very cost the `fen` lever avoids for the four live
  // engines above, and there is no reason to pay it here.
  //
  // `liveBusy` blocks dispatch in useGemSweep (`!liveBusyRef.current &&
  // effectiveEnabledRef.current`) while leaving both workers warm, and "the
  // live path is busy" is semantically exactly what a fast-forward run IS —
  // this is the hook's designed yield, the same one it already performs on
  // every ordinary navigation while the live engines analyze. The one thing
  // `enabled` would additionally do is halt a candidate ALREADY in flight;
  // that is bounded to a single Maia inference (plus at most one grading
  // search) and is precisely the overlap `liveBusy` is built to tolerate.
  const sweep = useGemSweep({
    enabled: sweepArmedForGame && evalChartReady && gradingEnabled && !gameHasStoredBestMoveData,
    sweepKey: gameId,
    candidates: sweepCandidates,
    pinnedEloForPly,
    // `enginesSuppressed`, not only a run: the slide pause idles the engines too.
    liveBusy: liveEnginesBusy || enginesSuppressed,
    userColor: sweepUserColor,
  });

  // Syncs sweepResolvedPlies (above) from the sweep's own state — runs AFTER
  // `sweep` so this can never be the thing `needParentGemGrade` depends on in
  // the SAME render (breaking the circularity noted above).
  useEffect(() => {
    setSweepResolvedPlies(new Set(sweep.gemByPly.keys()));
  }, [sweep.gemByPly]);

  // The parent's candidate SANs to grade — the same Maia-mass selection the chart
  // uses, plus the played move (always included). No free-run contribution (the
  // free engine is on the child), so C2 is judged over Maia's candidate set.
  const parentGemCandidateSans = useMemo<string[]>(() => {
    if (!needParentGemGrade || parentFen === null || gemC1 === null) return [];
    const parentCurve = maiaCurveByFen.get(parentFen);
    if (parentCurve === undefined) return [];
    const pinnedElo = pinnedEloForMover(sideToMoveFromFen(parentFen));
    return selectCandidatesByMass(parentCurve, pinnedElo, gemC1.playedSan, null);
  }, [needParentGemGrade, parentFen, maiaCurveByFen, pinnedEloForMover, gemC1]);

  // On-demand SECOND grading worker, pinned to the parent FEN only while a gem
  // candidate needs confirming (absent/idle otherwise — `enabled` gates worker
  // creation). Fully isolated from the shared `grading` worker so the current
  // position's chart / FC card / Stockfish reconciliation are never disturbed
  // while we grade the parent.
  const gemGrading = useStockfishGradingEngine({
    fen: needParentGemGrade ? parentFen : null,
    candidateSans: parentGemCandidateSans,
    enabled: gradingEnabled && needParentGemGrade,
  });

  // The gem/marker resolution cluster (flawMarkerByNodeId,
  // resolveMarkerFor, moveListMarkers, and the on-demand parent-grade
  // resolution effect above) lives in useAnalysisGemMarkers — see its
  // file header for scope and ownership (several inputs stay local here
  // because they feed the sweep/gemGrading calls above, which cannot move).
  const { resolveMarkerFor, moveListMarkers } = useAnalysisGemMarkers({
    currentNodeId,
    mainLine,
    nodes,
    isGameMode,
    gameData,
    liveFlaw: liveFlawShown,
    liveFlawByNode,
    liveFacepalmByNode,
    gemByNode,
    setGemByNode,
    sweepGemByPly: sweep.gemByPly,
    storedGemGreatByPly,
    gameHasStoredBestMoveData,
    fenAtPly,
    pinnedEloForMover,
    needParentGemGrade,
    parentFen,
    gemGrading,
    maiaCurveByFen,
  });

  // Board-overlay derivation (arrows + square markers, sideline move-list coloring,
  // last-move tier tint) lives in useAnalysisBoardArrows; see its file header.
  const { sidelineNodeColors, boardArrows, boardSquareMarkers, lastMoveTierColor } =
    useAnalysisBoardArrows({
      position,
      currentNodeId,
      nodes,
      mainLine,
      isOnMainLine,
      lastMove,
      isGameMode,
      gameOpeningPlyCount: gameData?.opening_ply_count,
      currentMainlinePly,
      focusedFlaw,
      contextualTacticData,
      contextualOnStoredLine,
      contextualCurrentPly,
      focusedPvLine,
      focusedLineHasMotif: lineHasVisibleMotif(gameData?.flaw_markers, focusedFlaw),
      hoveredQualityMoves,
      flawChessEnabled,
      flawChessRankedLines: flawChessEngine.rankedLines,
      engineEnabled,
      stockfishArrowLines: reconciledPvLines,
      fcArrowCount: fcArrows,
      sfArrowCount: sfArrows,
      gameOverlaySquareMarkers: gameOverlay.squareMarkers,
      liveFlawSquareMarkers: liveFlawShown.squareMarkers,
      resolveMarkerFor,
      storedBestGoodByPly,
    });

  // The strip's move info on moves without Best / Punish lines (mid and desktop only; phones
  // keep the flaw-only strip). Reads the same badge the board draws on the move's target square.
  const moveInfo = useMemo(
    () =>
      resolveMoveInfo({
        isGameMode,
        fastForwardRunning,
        san: currentNodeId !== null ? (nodes.get(currentNodeId)?.san ?? null) : null,
        landingPly: currentMainlinePly,
        flawMarkers: gameData?.flaw_markers,
        lastMoveMarker: lastMove ? boardSquareMarkers.find((m) => m.square === lastMove.to) : undefined,
        moveListMarker: currentNodeId !== null ? moveListMarkers.get(currentNodeId) : undefined,
      }),
    [
      isGameMode,
      fastForwardRunning,
      currentNodeId,
      nodes,
      currentMainlinePly,
      gameData?.flaw_markers,
      lastMove,
      boardSquareMarkers,
      moveListMarkers,
    ],
  );

  // ── Handlers ──────────────────────────────────────────────────────────────────

  // Game mode Reset → clear every sideline, reset multi-line state, navigate to entry ply.
  const handleReset = isGameMode
    ? () => {
        clearAllSidelines();
        setOpenLines(new Map());
        setPendingFlaw(null);
        setLiveFlawByNode(new Map()); // drop persisted sideline glyphs on reset
        setGemByNode(new Map()); // re-derives instantly from the FEN caches on revisit
        // Bounds guard on initialPly — out-of-bounds is a no-op.
        const nodeId = mainLine[initialPly ?? 0];
        if (nodeId !== undefined) goToNode(nodeId);
      }
    : () => {
        setLiveFlawByNode(new Map());
        setGemByNode(new Map());
        if (mainLine.length > 0) {
          // Opening-line free play (?line=): keep the seeded opening as the main
          // line, drop any exploration sidelines, and return to the end of the
          // line (the entry point) — mirrors game mode's clear-and-return reset.
          clearAllSidelines();
          const endId = mainLine[mainLine.length - 1];
          if (endId !== undefined) goToNode(endId);
        } else {
          // Bare free play (no line): wipe back to the empty start position.
          // Also drops the ephemeral pasted headers, if any — this
          // is the one Reset path that actually clears the loaded game (the
          // mainLine.length > 0 branch above just returns to its end).
          loadMainLine([], rootFen);
          setPastedHeaders(null);
        }
      };

  const canReset = currentNodeId !== null;

  // Apply a sniffed paste result to
  // the board. A bare FEN seeds a free-play root through the SAME board API
  // the ?fen= URL-seeding effect uses (loadMainLine([], fen)) — no
  // ?fen=/?line= write-back, no navigation, no network request. A PGN
  // loads its full mainline at the parsed root, records the ephemeral
  // headers + chosen side for the player-info render, and orients the board
  // to that side directly (independent of the one-shot autoOrientation
  // effect above, since a paste can happen more than once per session).
  const handlePasteLoad = (result: PasteParseResult, userColor: 'white' | 'black') => {
    if (result.kind === 'fen') {
      loadMainLine([], result.fen);
      setPastedHeaders(null);
    } else if (result.kind === 'pgn') {
      loadMainLine(result.sans, result.rootFen);
      setPastedHeaders({ headers: result.headers, userColor });
      setBoardFlipped(userColor === 'black');
    }
  };

  // After "Analyze full game" persists the row, navigate to
  // the saved game's normal /analysis?game_id=N URL — a same-route
  // search-param change, so the page re-enters game mode on `game_id` and
  // renders the real gameData-backed AnalysisPlayerBar/eval chart/flaw markers. This
  // is not a ?fen=/?line= write-back (the page never writes those):
  // ?game_id= is a separate param on a separate code path. The ephemeral
  // pastedHeaders state is cleared since the board is about to be replaced by
  // the real saved-game render.
  //
  // No seeding-guard reset is needed here: the guards are keyed on
  // `game:<gameId>`, so changing the param is itself the signal to reseed. A
  // manual reset would be wrong — it could let the seeding effects fire against
  // the OUTGOING game's still-resident state before the new game's data lands.
  const handlePasteSaved = (savedGameId: number) => {
    setPastedHeaders(null);
    navigate(buildGameAnalysisUrl(savedGameId));
  };

  // Consume a handoff written by the Import tab's paste
  // entry point (a second PasteModal mount, distinct from this page's own
  // `pasteModalNode`). Mount-once, empty deps: the `pasteHandoffConsumed` ref
  // guard exists because React StrictMode double-invokes effects and the take
  // is destructive — without it the second invocation would find the key
  // already cleared. `seededKey.current = 'paste'` claims the shared arbiter
  // the `?line=`/`?fen=` seeding effects above read, so a stray `?line=`/
  // `?fen=` on the /analysis destination URL cannot seed over the pasted
  // game. Reusing `handlePasteLoad` verbatim (rather than re-deriving its
  // logic here) is what makes the Import-tab path behave identically to the
  // on-board paste path.
  useEffect(() => {
    if (pasteHandoffConsumedRef.current) return;
    pasteHandoffConsumedRef.current = true;
    const handoff = takePastedGameHandoff();
    // A `?game_id=` URL always wins over a pending handoff (game mode), and
    // the destructive take above has already discarded the stale payload
    // either way — no cleanup branch is needed here.
    if (handoff === null || isGameMode) return;
    seededKeyRef.current = 'paste';
    handlePasteLoad(handoff.result, handoff.userColor);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Inline chip click: toggle off (same chip) or open a new line. Only one line is
  // open at a time (UAT): opening a chip closes every previously open line first.
  // useCallback: a prop of the memoized VariationTree, so its identity must hold
  // across the engine-driven re-renders (see the memo's comment there).
  const handlePvChipClick = useCallback((
    nodeId: NodeId,
    flaw: { ply: number; orientation: 'missed' | 'allowed' },
  ): void => {
    const key = flawKey(flaw);
    const existing = openLines.get(key);
    if (existing != null) {
      // Same chip clicked again: collapse ONLY this line — no fetch needed.
      deleteSubtree(existing.rootNodeId);
      setOpenLines((prev) => {
        const next = new Map(prev);
        next.delete(key);
        return next;
      });
      return;
    }
    // Different/new chip: close the other open lines, then open it. insertPvLine is
    // called by the graft effect once contextualTacticData arrives. deleteSubtree is a
    // functional state update, so several calls in one handler compose.
    for (const line of openLines.values()) deleteSubtree(line.rootNodeId);
    if (openLines.size > 0) setOpenLines(new Map());
    setPendingFlaw(flaw);
    // Navigate to the fork node — decision board (ply-1) for missed, flaw position (ply) for
    // allowed. Bounds guard.
    const forkNodeId = mainLine[forkPlyForOrientation(flaw.ply, flaw.orientation)];
    if (forkNodeId !== undefined) goToNode(forkNodeId);
    void nodeId; // nodeId passed for API symmetry with VariationTree; ply identifies the flaw
  }, [openLines, deleteSubtree, mainLine, goToNode]);

  // EvalChart scrub callback: navigate the board to the scrubbed main-line ply.
  // Scrubbing works from a sideline too: goToNode only moves the
  // current-node pointer, so the sideline stays in the tree and is one move-list click
  // away. Don't add an off-line guard: it would also silently swallow mobile chart taps, since the
  // touch-scrub overlay is never gated by the slider's disabled state.
  const handleEvalChartPlyChange = (ply: number | null): void => {
    if (ply === null) return;
    // Bounds guard — ply from eval chart may not align exactly with mainLine.
    const nodeId = mainLine[ply];
    // This fires once per ply while the user drags the eval
    // chart / touch overlay — an unsilenced call would machine-gun one sound
    // per ply during a scrub.
    if (nodeId !== undefined) goToNode(nodeId, { silent: true });
  };

  // Cycling a flaw tag/severity/motif chip surfaces the eval-chart tooltip on the
  // targeted ply, mirroring the Library game card's click-to-cycle. commandedPly is
  // the target ply; commandSeq is a nonce so re-clicking the same ply re-fires the
  // reveal (and re-shows the tooltip after the chart's outside-click dismissal).
  const [tagCommandedPly, setTagCommandedPly] = useState<number | null>(null);
  const [tagCommandSeq, setTagCommandSeq] = useState(0);
  // Bumped on every tags-panel click so the move list top-aligns the navigated move
  // (instead of the default minimal-scroll that lands a downward jump at the bottom).
  const [moveListTopAlignSeq, setMoveListTopAlignSeq] = useState(0);

  // ── Render ────────────────────────────────────────────────────────────────────

  // Maia expected score is the side-to-MOVE's expected score (WDL is emitted from the
  // mover's POV). Convert to a WHITE-relative fraction for the eval bar so it agrees
  // with the Stockfish (white-POV) bar and the board orientation.
  //
  // This returns NULL rather than the neutral fraction when
  // Maia has no result. "No live data" and "dead equal" are different facts, and
  // the left-bar chain below has to tell them apart to hold a value through a run.
  const maiaWhiteFraction: number | null =
    maia.expectedScoreAtSelectedElo === null
      ? null
      : sideToMoveFromFen(position) === 'white'
        ? maia.expectedScoreAtSelectedElo
        : 1 - maia.expectedScoreAtSelectedElo;

  // Eval-bar wiring. Left slot shows FC (brown) over Maia (violet) whenever the
  // FlawChess Engine is enabled — its practical-for-you expected score. Right slot
  // is always the standalone Stockfish objective eval: Stockfish runs independently
  // of the FlawChess Engine, so the SF bar shows Stockfish's own eval with depth
  // deepening live. Kept as a small derived block (not inlined in the JSX below).
  // noUncheckedIndexedAccess: topLine is RankedLine | undefined, narrowed via
  // the `topLine ? ... : ...` ternaries below rather than a non-null assertion.
  const topLine = flawChessEngine.rankedLines[0];
  const fcWhiteFraction: number | null = topLine
    ? sideToMoveFromFen(position) === 'white'
      ? topLine.practicalScore
      : 1 - topLine.practicalScore
    : null;
  // A terminal position pins the left bar to the deterministic result too: neither the
  // FlawChess nor the Maia engine emits a ranked line for a checkmate (no legal move),
  // so their fraction fell back to the midpoint while the Stockfish bar already read
  // decisive. mate > 0 = White wins (full white), < 0 =
  // Black wins (full black), draw = midpoint.
  const terminalWhiteFraction =
    terminalEval == null
      ? null
      : terminalEval.mate != null
        ? terminalEval.mate > 0
          ? 1
          : 0
        : EVAL_BAR_NEUTRAL_FRACTION;

  // The left bar's live source, or null when neither engine has produced one.
  const liveLeftWhiteFraction: number | null = flawChessEnabled
    ? fcWhiteFraction
    : maiaWhiteFraction;

  // ── Left eval bar freeze during a fast-forward run ──────
  //
  // The engine suppression above silences the FlawChess and Maia searches for the duration of a run,
  // so both source fractions go null — and a `?? 0.5` fallback would drop
  // the bar to the midpoint on every press. The midpoint does not read as "no
  // data", it reads as "equal position", i.e. actively wrong information inside
  // the very feature being fixed for looking glitchy. So the bar HOLDS instead.
  //
  // The held value is the last LIVE fraction, updated continuously, NOT a
  // snapshot taken on the rising edge of a run. Three reasons:
  //   1. A rising-edge snapshot would depend on render/effect ordering between
  //      the capture and the engine hooks clearing their own state — those hooks
  //      are declared earlier in this component and would clear first in a
  //      later commit. A continuous hold has no such ordering coupling.
  //   2. If a run starts while the engine had not yet resolved the current
  //      position, a snapshot would freeze the placeholder — the exact value
  //      being avoided. A continuous hold keeps the last genuinely-known value.
  //   3. Nothing has to "release" the hold on landing: it is only ever READ
  //      while `fastForwardRunning` is true, so landing releases it by
  //      construction.
  //
  // The whole mechanism is kept here rather than up beside `fastForwardRunning`
  // because all three of its inputs are local to this block; splitting it across
  // two distant places would cost more than it buys.
  //
  // State, not a ref, even though the held value never needs to drive a render on
  // its own: it IS read during render (it feeds the bar), and the
  // `react-hooks/refs` lint rule rejects reading `ref.current` during render
  // outright. The extra render this costs is bounded — the setter runs only when
  // the live fraction actually changes (React bails out on an Object.is-equal
  // write), i.e. a handful of times per position, and never at all during a run,
  // when the engines feeding it are suppressed.
  const [heldLeftWhiteFraction, setHeldLeftWhiteFraction] = useState<number | null>(null);
  useEffect(() => {
    // Written in an effect, not during render, so a StrictMode/concurrent
    // double-render cannot make the hold path order-dependent.
    // As a transition: this follows every FlawChess/Maia snapshot, and at default
    // priority each write was one more blocking re-render of the whole page.
    if (!enginesSuppressed && liveLeftWhiteFraction !== null) {
      startTransition(() => setHeldLeftWhiteFraction(liveLeftWhiteFraction));
    }
  }, [enginesSuppressed, liveLeftWhiteFraction]);

  // Precedence chain — DO NOT REORDER. `terminalWhiteFraction` must keep winning
  // over the held value so landing a run on a checkmate or draw fills the bar to
  // the real result instead of showing a stale hold. It is safe at the head of
  // the chain because `terminalEval` is `terminalPositionEval(position)`, a pure
  // function of the FEN and therefore engine-independent — it stays live
  // throughout a run even while every engine is suppressed.
  const leftEvalBarWhiteFraction =
    terminalWhiteFraction ??
    (enginesSuppressed ? heldLeftWhiteFraction : null) ??
    liveLeftWhiteFraction ??
    EVAL_BAR_NEUTRAL_FRACTION;
  const leftEvalBarAccent = flawChessEnabled ? FLAWCHESS_ENGINE_ACCENT : MAIA_ACCENT;
  const leftEvalBarTestId = flawChessEnabled ? 'analysis-flawchess-eval-bar' : 'analysis-maia-eval-bar';
  // The right bar is labeled "SF" (Stockfish): the real standalone Stockfish eval
  // whenever its switch is on, going neutral when the user turns Stockfish off
  // (`!engineEnabled`). `null`/`0` reads as the sigmoid midpoint in EvalBar's
  // computeWhiteFraction (no data → 0.5).
  // A terminal position (checkmate/draw) overrides the engine passthrough with the
  // deterministic eval so the bar fills to the winner (or sits at the midpoint on a
  // draw) instead of snapping to `mate 0` at ~50%. Synthetic depth
  // clears EvalBar's mate-display gate.
  const rightEvalBarEvalCp = engineEnabled
    ? terminalEval
      ? terminalEval.cp
      : gameOverlay.evalCp
    : null;
  const rightEvalBarEvalMate = engineEnabled
    ? terminalEval
      ? terminalEval.mate
      : gameOverlay.evalMate
    : null;
  const rightEvalBarDepth = engineEnabled
    ? terminalEval
      ? TERMINAL_EVAL_DEPTH
      : gameOverlay.evalDepth
    : 0;

  // Desktop board sizing: the board + eval bars are measured and sized
  // in JS rather than via flexbox, so the bars are exactly as tall as the board and hug
  // its edges, and the board shrinks (never clips) when width/height is tight. We measure
  // the STAGE (a full-width, flex-height box that is NOT sized by the board itself, so no
  // circular/zero-height bootstrap), subtract the eval-bar allowance, and clamp with the
  // same computeBoardSize helper ChessBoard uses. The height budget only binds inside the
  // locked band; outside it the page scrolls and the board is width-driven.
  // The board-stage sizing cluster (boardStageRef,
  // boardWidth, boardStageHeight, and the ResizeObserver-driven measurement
  // effect) lives in useBoardStageSize — see its file header for scope
  // notes and why it's not a duplicate of
  // useFitBoardToViewport/useMiniBoardSize.
  const { boardStageRef, boardWidth, boardStageHeight } = useBoardStageSize({
    layoutMode,
    containerRef,
    isGameMode,
    isColumnBoardWide: isMid && hasPhoneFooter,
    hasPinnedFooter,
    gameData,
  });

  // Left eval bar — FlawChess Engine (brown) when enabled, else Maia
  // (violet). Single expected-score fill: both sources bypass the cp
  // sigmoid entirely via whiteFraction — see the precedence chain building
  // leftEvalBarWhiteFraction above (terminal, then the fast-forward hold, then live,
  // then EVAL_BAR_NEUTRAL_FRACTION). evalCp/evalMate/depth are hard-nulled here, so the
  // fraction is this bar's ONLY live input: freezing it during a run freezes the bar
  // completely, with no companion depth or eval readout left to go stale underneath it.
  // Bug fix: Maia's WDL is from the side-to-MOVE's perspective (the board is
  // mirrored to the mover's POV when Black is to move — see maiaEncoding.encodeBoard), so
  // expectedScore is the mover's expected score. The bar's whiteFraction must be
  // WHITE-relative to match the Stockfish bar and the board orientation, so invert it
  // whenever Black is to move (see fcWhiteFraction above).
  const leftEvalBarNode = (className?: string) => (
    <EvalBar
      evalCp={null}
      evalMate={null}
      depth={0}
      whiteFraction={leftEvalBarWhiteFraction}
      flipped={boardFlipped}
      accentColor={leftEvalBarAccent}
      testId={leftEvalBarTestId}
      className={className}
    />
  );

  // Right eval bar: precomputed eval in game mode (immediate), otherwise useGameOverlay's
  // engine passthrough, which is the reconciled best-move Stockfish eval (falling back to
  // the raw free-run eval before grading lands).
  const rightEvalBarNode = (className?: string) => (
    <EvalBar
      evalCp={rightEvalBarEvalCp}
      evalMate={rightEvalBarEvalMate}
      depth={rightEvalBarDepth}
      flipped={boardFlipped}
      accentColor={STOCKFISH_ACCENT}
      className={className}
    />
  );

  // The single react-chessboard instance / `analysis-board` focus target. Shared by the
  // desktop stage and the mobile row (only one renders at a time via isMobile), so the
  // board mounts exactly once either way. `heightRef` is supplied on mobile (the row's own
  // wrapper drives height-aware sizing); the desktop stage sizes the wrapping box directly.
  const chessBoardNode = (heightRef?: RefObject<HTMLElement | null>) => (
    <ChessBoard
      id="analysis-board"
      position={boardPosition}
      onPieceDrop={makeMove}
      lastMove={boardLastMove}
      // Precomputed overlay (main line) wins; else the live free-move classification,
      // which also covers free-play mode. Default green (MOVE_HIGHLIGHT_GOOD): a played
      // move is assumed OK until the engine proves otherwise, so engine-line (PV) moves and
      // not-yet-graded moves read green instead of the shared yellow fallback. The engine
      // still overrides to red/orange on a blunder/mistake (and yellow on an inaccuracy).
      // While the board is ahead of the page, the colors below still describe the
      // previous move, so the new one starts on the default.
      lastMoveColor={
        (boardIsAhead
          ? undefined
          : (lastMoveTierColor ??
            gameOverlay.lastMoveHighlightColor ??
            liveFlaw.lastMoveHighlightColor)) ?? MOVE_HIGHLIGHT_GOOD
      }
      flipped={boardFlipped}
      arrows={boardIsAhead ? undefined : boardArrows}
      squareMarkers={boardIsAhead ? NO_SQUARE_MARKERS : boardSquareMarkers}
      maxWidth={BOARD_MAX_WIDTH}
      heightRef={heightRef}
      // Shorten the piece slide ONLY while a fast-forward run
      // is in flight. The `undefined` branch is load-bearing — normal
      // single-step navigation (back/forward, move-list click, eval-chart
      // scrub) must keep react-chessboard's 300ms default; only the replay
      // cadence needs a slide that finishes before the next commit.
      //
      // The LANDING move animates at FAST_FORWARD_ANIMATION_MS too, like every
      // ply before it. That is not automatic: useFastForward defers its
      // `running: false` report by FAST_FORWARD_SETTLE_MS precisely so this
      // prop (and the engine suppression below it) survives the arrival slide.
      // Without that deferral the arrival commit would flip this back to the
      // library's 300ms default AND release four engines in the same frame,
      // hitching the last move of an otherwise smooth run.
      animationDurationInMs={fastForwardRunning ? FAST_FORWARD_ANIMATION_MS : undefined}
    />
  );

  // True whenever player info should render at all —
  // either a real fetched game (game mode) OR an ephemeral pasted PGN. A
  // paste can happen WHILE already in game mode (the trigger stays
  // visible there), so pastedHeaders — the more recently loaded source — is
  // preferred over gameData whenever both are present.
  const showPlayerBars = (isGameMode && gameData != null) || pastedHeaders != null;

  // The two player rows are always ordered by board orientation: the top row
  // is White unless flipped, the bottom row the
  // opposite. Resolved once here (not re-derived as a `boardFlipped ? … : …`
  // ternary at each of the 7 render call sites below) so the ternary
  // contributes to Analysis()'s own complexity exactly once each, not seven
  // times — a plain dedup of an identical expression, not a metric-gaming
  // rewrite.
  const topPlayerColor: 'white' | 'black' = boardFlipped ? 'white' : 'black';
  const bottomPlayerColor: 'white' | 'black' = boardFlipped ? 'black' : 'white';

  // evalChartReady itself is declared earlier (hoisted: the
  // sweep-start effect needs it as its readiness gate). While analysis hasn't landed
  // yet, evalPending drives the Pending…/Analyzing… pill in the eval chart's slot
  // instead of nothing (live poll updates active_eval_status).
  const evalPending =
    isGameMode &&
    gameData != null &&
    !evalChartReady &&
    (gameData.active_eval_status === 'pending' || gameData.active_eval_status === 'leased');

  // `desktopBoardStage` is extracted to `<DesktopBoardStage>`
  // (src/components/analysis/AnalysisBoardStage.tsx); its props are built
  // once as a prop bag here (mirroring `flawChessCardProps` below) and spread at
  // its two readers below (mid layout, desktop layout).
  const desktopBoardStageProps = {
    boardStageRef,
    boardWidth,
    leftEvalBar: leftEvalBarNode('h-full w-full'),
    rightEvalBar: rightEvalBarNode('h-full w-full'),
    board: chessBoardNode(),
    containerRef,
    flawChessEnabled,
    showPlayerBars,
    topPlayerColor,
    bottomPlayerColor,
    sharedPlayerBarProps: { pastedHeaders, gameData, playerClocks, position },
    boardControlsProps: hasPhoneFooter ? null : {
      onBack: goBack,
      onForward: goForward,
      onReset: handleReset,
      onFlip: () => setBoardFlipped((f) => !f),
      canGoBack: currentNodeId !== null,
      canReset,
      canGoForward,
      isGameMode,
      onFastForwardStart: fastForward.start,
      canFastForward: fastForward.canFastForward,
    },
    isMid,
    evalChartReady,
    evalPending,
    evalChartPanelProps: {
      highlightedPlies: tagsHighlightedPlies,
      evalChartReady,
      evalPending,
      gameId,
      gameData,
      initialPly,
      onActivePlyChange: handleEvalChartPlyChange,
      evalChartPly,
      tagCommandedPly,
      tagCommandSeq,
    },
    tagsPanelProps: {
      evalChartReady,
      gameData,
      mainLine,
      openLines,
      goToNode,
      onPvChipClick: handlePvChipClick,
      setMoveListTopAlignSeq,
      setTagCommandedPly,
      setTagCommandSeq,
      setTagsHighlightedPlies,
    },
    // Rendered only in the mid layout (DesktopBoardStage ignores it elsewhere).
    explainBar: <ExplainBar placement="mid" {...explainBarControls} moveInfo={moveInfo} />,
    reserveExplainBarSlot: isMid && hasPhoneFooter && isGameMode,
  };

  // Shared ELO slider: drives BOTH the FlawChess and Maia engines, so on desktop it
  // sits BETWEEN the two cards; each mobile tab (FlawChess / Maia) renders
  // its own copy since they're separate screens. The FlawChess card header still
  // reflects the value ("FlawChess Engine (N ELO)"). The reset control snaps back to
  // the players' rating once the user has dragged off it.
  const eloSelector = (
    <EloSelectorPanel
      value={selectedElo}
      onChange={setSelectedElo}
      defaultElo={defaultElo}
      onReset={resetToDefault}
    />
  );

  // FlawChess Engine card props shared by both readers (desktop human column, mobile
  // "FlawChess" tab) — only `footer` differs between them (mobile passes the
  // ELO slider so it sits inside the card; desktop omits it, the slider is a standalone
  // row between the two cards there). `<FlawChessCard>` is extracted to
  // src/components/analysis/AnalysisTabs.tsx.
  const flawChessCardProps = {
    flawChessEnabled,
    setFlawChessEnabled: handleFlawChessToggle,
    fcLines,
    selectedElo,
    flawChessLoading,
    reconciledRankedLines,
    flawChessIsSearching: flawChessEngine.isSearching,
    flawChessNodesEvaluated: flawChessEngine.nodesEvaluated,
    position,
    currentPly,
    boardFlipped,
    flawChessTerminalOutcome,
    onMoveClick: playUciLine,
    reconciledStockfishLine,
    enginePvLines: engine.pvLines,
    flawChessRankedLinesForVerdict,
    engineEnabled,
    rawProbBySan,
    shownSans,
    onHoverMovesChange: setHoveredQualityMoves,
    onPlayMove: playProseMove,
    temperature,
    setTemperature,
  };

  // Move-list header row content: shared between the
  // mobile/mid movesTab header just below and the desktop movesCard CardHeader
  // further down (so the Paste trigger reaches every layout, not just
  // desktop; the whole flow must work at 375px). Rendered
  // unconditionally, including ?game_id= game mode. `<MoveListHeaderContent>`
  // is extracted to src/components/analysis/AnalysisTabs.tsx.
  // Copy PGN: the whole move tree (sidelines as variations). Headers prefer the
  // pasted PGN (the more recently loaded source, same precedence as the player
  // bars), then the fetched game. Built lazily on click, never per render.
  const getPgn = (): string => {
    const gameHeaders = isGameMode && gameData != null ? gamePgnHeaders(gameData) : null;
    return buildAnalysisPgn({ nodes, mainLine, rootFen, headers: pastedHeaders?.headers ?? gameHeaders });
  };
  // Share/Copy link: the shown position, built on click. Only an exact main-line node
  // links by ply; the root and sidelines fall back to a ?fen= snapshot (see
  // buildPositionShareUrl).
  const getShareUrl = (): string => {
    const mainLineIdx = currentNodeId !== null && isOnMainLine(currentNodeId) ? mainLine.indexOf(currentNodeId) : -1;
    return buildPositionShareUrl({
      gameId: isGameMode ? gameId : null,
      mainLinePly: mainLineIdx >= 0 ? mainLineIdx : null,
      fen: position,
      orientation: boardFlipped ? 'black' : 'white',
    });
  };
  const moveListHeaderContent = (
    <MoveListHeaderContent
      onOpenPasteModal={() => setPasteModalOpen(true)}
      fen={position}
      getPgn={getPgn}
      getShareUrl={getShareUrl}
    />
  );
  // Mobile: icon-only menu under the SF eval bar instead of the move-list header.
  const phoneMoreMenu = (
    <AnalysisMoreMenu
      onFlip={() => setBoardFlipped((f) => !f)}
      onOpenPasteModal={() => setPasteModalOpen(true)}
      fen={position}
      getPgn={getPgn}
      getShareUrl={getShareUrl}
    />
  );
  // The phone frame's board-controls footer (hasPhoneFooter): in flow at the end of the
  // mobile takeover, pinned to the viewport in the two-column layout below lg (hasPinnedFooter).
  const phoneFooterNode = (className: string) => (
    <div
      data-testid="analysis-mobile-footer"
      className={cn('border-t border-border bg-background px-2 py-2 pb-safe', className)}
    >
      <BoardControls
        onBack={goBack}
        onForward={goForward}
        onReset={handleReset}
        canGoBack={currentNodeId !== null}
        canReset={canReset}
        canGoForward={canGoForward}
        isGameMode={isGameMode}
        onFastForwardStart={fastForward.start}
        canFastForward={fastForward.canFastForward}
        flat
        labels
        infoSlot={phoneMoreMenu}
      />
    </div>
  );

  // The mobile "Moves" tab content's remount key — see MovesTab's own doc comment
  // (AnalysisTabs.tsx) for the bot-game live-analysis remount bug this fixes.
  const moveListKey = isGameMode ? (evalChartReady ? 'moves-analyzed' : 'moves-pending') : 'moves';

  // The full tabbed panel (Moves | Eval | Maia | FlawChess [| Stats]) — the mobile
  // takeover's whole body AND the mid-range layout's right column (both reuse it
  // verbatim; only one layout tree renders at a time, so the Tabs mount exactly
  // once). `<AnalysisTabs>` and its tab-content pieces are extracted to
  // src/components/analysis/AnalysisTabs.tsx.
  const analysisTabs = (
    <AnalysisTabs
      alignToBoard={isMid}
      evalChartReady={evalChartReady}
      evalPending={evalPending}
      movesTab={
        <MovesTab
          moveListKey={moveListKey}
          moveListHeaderContent={hasPhoneFooter ? null : moveListHeaderContent}
          variationTree={
            <VariationTreePanel
              variant="vertical"
              nodes={nodes}
              mainLine={mainLine}
              currentNodeId={currentNodeId}
              rootPly={rootPly}
              isGameMode={isGameMode}
              initialAlignPly={initialAlignPly}
              topAlignSeq={moveListTopAlignSeq}
              onNodeClick={goToNode}
              decorations={sidelineNodeColors}
              pvNodeIds={pvNodeIds}
              flawMarkerByNodeId={moveListMarkers}
              onPvChipClick={handlePvChipClick}
              activePvKeys={activePvKeys}
              pvFetchPending={contextualPending}
              pvFetchError={contextualError}
              // deleteSubtree wired unconditionally: the free-move sideline × delete must
              // work in free-play mode too. deleteSubtree is always safe — it recovers
              // currentNodeId to the fork parent when the current node is deleted.
              onDeleteLine={deleteSubtree}
            />
          }
        />
      }
      evalTab={
        <EvalTab
          mobileEngineLines={
            <MobileEngineLines
              sfLines={sfLines}
              engineLoading={engineLoading}
              engineEnabled={engineEnabled}
              reconciledPvLines={reconciledPvLines}
              isAnalyzing={engine.isAnalyzing}
              currentPly={currentPly}
              position={position}
              boardFlipped={boardFlipped}
              onMoveClick={playUciLine}
            />
          }
          evalChartReady={evalChartReady}
          evalPending={evalPending}
          evalChartPanel={
            (evalChartReady || evalPending) && (
              <EvalChartPanel
                heightClass="h-[120px]"
                evalChartReady={evalChartReady}
                evalPending={evalPending}
                gameId={gameId}
                gameData={gameData}
                initialPly={initialPly}
                onActivePlyChange={handleEvalChartPlyChange}
                evalChartPly={evalChartPly}
                tagCommandedPly={tagCommandedPly}
                tagCommandSeq={tagCommandSeq}
              />
            )
          }
          tagsPanel={
            evalChartReady && (
              <TagsPanel
                section="tags"
                evalChartReady={evalChartReady}
                gameData={gameData}
                mainLine={mainLine}
                openLines={openLines}
                goToNode={goToNode}
                onPvChipClick={handlePvChipClick}
                setMoveListTopAlignSeq={setMoveListTopAlignSeq}
                setTagCommandedPly={setTagCommandedPly}
                setTagCommandSeq={setTagCommandSeq}
              />
            )
          }
        />
      }
      humanTab={
        <HumanTab
          selectedElo={selectedElo}
          maiaPerElo={maia.perElo}
          maiaIsLadderComplete={maia.isLadderComplete}
          playedSan={playedSan}
          // The chart's emphasized stroke follows the SAME
          // reconciled Best the quality color/label/verdict designate, not the
          // raw free-run pick (raw bestSan still feeds selectCandidatesByMass
          // above so the free-run pick stays plotted).
          reconciledBestSan={reconciledBestSan}
          bestSan={bestSan}
          shownSans={shownSans}
          qualityBySanWithGem={qualityBySanWithGem}
          position={position}
          engineTopLines={engineTopLines}
          onHoverMovesChange={setHoveredQualityMoves}
          isOpponentToMove={isOpponentToMove}
          onPlayMove={playProseMove}
          maiaEnabled={maiaEnabled}
          setMaiaEnabled={handleMaiaToggle}
          eloSelector={eloSelector}
        />
      }
      flawChessTab={
        <FlawChessTab flawChessCard={<FlawChessCard {...flawChessCardProps} footer={eloSelector} compact />} />
      }
      statsTab={
        <StatsTab
          evalChartReady={evalChartReady}
          tagsPanel={
            <TagsPanel
              section="stats"
              evalChartReady={evalChartReady}
              gameData={gameData}
              mainLine={mainLine}
              openLines={openLines}
              goToNode={goToNode}
              onPvChipClick={handlePvChipClick}
              setMoveListTopAlignSeq={setMoveListTopAlignSeq}
              setTagCommandedPly={setTagCommandedPly}
              setTagCommandSeq={setTagCommandSeq}
            />
          }
          evalPending={evalPending}
          gameId={gameId}
          leased={gameData?.active_eval_status === 'leased'}
        />
      }
    />
  );

  // ── Shared desktop/mid cards ──────────────────────────────────────────────────
  // `stockfishCard`/`movesCard`/`desktopMaiaPanel`/`pasteModalNode` are extracted to
  // `<StockfishCard>`/`<MovesCard>`/`<DesktopMaiaPanel>`/`<PasteModalNode>`
  // (src/components/analysis/AnalysisDesktopCards.tsx), constructed once here
  // as prop bags (mirroring `flawChessCardProps`) and spread at each
  // reader — the mid-range two-column layout and the desktop 3-column layout (single
  // mount — only one return branch renders).
  const stockfishCardProps = {
    sfLines,
    engineEnabled,
    setEngineEnabled: handleStockfishToggle,
    reconciledBestEval,
    engineLoading,
    reconciledPvLines,
    isAnalyzing: engine.isAnalyzing,
    currentPly,
    position,
    boardFlipped,
    onMoveClick: playUciLine,
  };

  const movesCardVariationTreeProps = {
    nodes,
    mainLine,
    currentNodeId,
    rootPly,
    isGameMode,
    initialAlignPly,
    topAlignSeq: moveListTopAlignSeq,
    onNodeClick: goToNode,
    decorations: sidelineNodeColors,
    pvNodeIds,
    flawMarkerByNodeId: moveListMarkers,
    onPvChipClick: handlePvChipClick,
    activePvKeys,
    pvFetchPending: contextualPending,
    pvFetchError: contextualError,
    onDeleteLine: deleteSubtree,
  };

  const desktopMaiaPanelProps = {
    selectedElo,
    perElo: maia.perElo,
    isLadderComplete: maia.isLadderComplete,
    playedSan,
    // Same reconciled-emphasis threading as the mobile Maia tab.
    bestSan: reconciledBestSan ?? bestSan,
    shownSans,
    qualityBySan: qualityBySanWithGem,
    mover: sideToMoveFromFen(position),
    engineTopLines,
    onHoverMovesChange: setHoveredQualityMoves,
    isOpponentToMove,
    onPlayMove: playProseMove,
    enabled: maiaEnabled,
    onToggleEnabled: handleMaiaToggle,
  };

  const pasteModalNodeProps = {
    pasteModalOpen,
    setPasteModalOpen,
    onLoad: handlePasteLoad,
    onSaved: handlePasteSaved,
  };
  const pasteModalNode = <PasteModalNode {...pasteModalNodeProps} />;

  const closeEngineGate = useCallback((): void => {
    setEngineGateOpen(false);
  }, []);

  // Unlike the bots surface, which re-warms its own provider
  // handles through `useBotGame.retryEngineWarm`, this page has no handle on
  // the three independent worker lifecycles behind it (`useStockfishEngine`'s
  // standalone worker, `useFlawChessEngine`'s pool and queue, `useMaiaEngine`'s
  // lease), so a reload is the only re-entry that cannot leave a partially
  // healed worker graph. It is safe here precisely because the gate has been
  // up since mount: there is provably no user work behind it to lose.
  const handleEngineGateRetry = useCallback((): void => {
    window.location.reload();
  }, []);

  // The analysis-board mount of the same gate Bots.tsx uses.
  // Suppressed when the store reports `unsupported` — a device whose
  // capability probe failed can never reach a ready state, so gating it
  // would lock it out of the analysis board permanently, the exact fallback
  // the gate's own unsupported copy promises. There is no progress to show
  // on a device that will never download, so nothing is lost by suppressing
  // it here.
  const engineGateNode =
    engineGateOpen && engineAssetStatus !== 'unsupported' ? (
      <EngineReadyGate
        surface="analysis"
        onStart={closeEngineGate}
        onRetry={handleEngineGateRetry}
      />
    ) : null;

  // ── Mid-range two-column layout (MOBILE_BREAKPOINT_PX .. desk3col) ─────────────
  // Two columns split 60/40:
  //   • left (60%):  the board (JS-sized to the column width), its flanking eval bars, the
  //            player rows, and from lg the board controls (below lg they are the phone
  //            footer, pinned under both columns). (No eval chart here — mobile parity:
  //            it lives in the Eval tab; desktopBoardStage suppresses it when isMid.)
  //   • right (40%): the full tabbed panel (Moves | Eval | Maia | FlawChess | Stats) — the
  //            SAME analysisTabs the mobile takeover renders, reused verbatim. The eval
  //            chart sits in the Eval tab below the Stockfish lines, exactly as on mobile.
  // The page scrolls (no viewport height lock in this band, per the shell's
  // `md:max-desk3col:` unlock). The tab panel is wrapped in a board-height box so each
  // tab's internal scroller has a definite height (an unbounded flex-1 parent renders
  // the move tree empty).
  if (isMid) {
    // Right-column tab panel is bounded to the FULL board-stage height (board + caps +
    // player rows + controls), so the tabs run the whole height of the board block and
    // bottom out at the controls card — not clipped short at the board's edge. A bounded
    // height is also what lets each tab's internal scroller resolve (an unbounded `flex-1`
    // parent renders the move-tree list empty — the same reason the desktop movesCard
    // needs a height-bounded flex parent). Falls back to the bare board height, then to
    // auto, until the stage measures (a brief first-paint transient).
    // Below lg it also fills the space down to the pinned phone footer when that is more.
    const tabPanelBasePx = Math.round(boardStageHeight || boardWidth);
    // Below lg the board is fitted to the screen height, so it can be narrower than its 60%:
    // the column is then exactly the board group and the tabs take the rest of the row. Same
    // condition as useBoardStageSize's isColumnBoardWide.
    const boardColumnStyle: CSSProperties | undefined =
      hasPhoneFooter && boardWidth > 0
        ? { gridTemplateColumns: `${boardWidth + BOARD_EVAL_BARS_ALLOWANCE_PX}px minmax(0, 1fr)` }
        : undefined;
    const tabPanelHeightStyle: CSSProperties | undefined =
      tabPanelBasePx === 0
        ? undefined
        : { height: hasPhoneFooter ? `max(${tabPanelBasePx}px, ${MID_PHONE_FOOTER_PANEL_HEIGHT})` : tabPanelBasePx };
    return (
      <div
        data-testid="analysis-page"
        className={cn('flex min-h-0 flex-1 flex-col bg-background', hasPhoneFooter && 'pt-safe')}
      >
        {pasteModalNode}
        {engineGateNode}
        <main
          className={cn(
            'mx-auto w-full px-4 md:px-6',
            hasPhoneFooter ? 'pt-2' : 'pt-4 pb-20',
            hasPhoneFooter && (hasPinnedFooter ? MID_PINNED_FOOTER_CLEARANCE_CLASS : 'pb-4'),
          )}
          style={{ maxWidth: DESKTOP_GRID_MAX_WIDTH_PX }}
        >
          {/* Game load error (CLAUDE.md isError branch). */}
          {isGameMode && gameError && (
            <p className="mb-4 text-sm text-muted-foreground">
              Failed to load game. Something went wrong. Please try again in a moment.
            </p>
          )}
          {/* Two columns split 60/40: the board stage on the left (60%), the full
              tabbed panel (Moves | Eval | Maia | FlawChess | Stats) on the right (40%) —
              the same tabs the mobile takeover uses, reused verbatim via analysisTabs. */}
          <div
            className="grid grid-cols-[3fr_2fr] items-start gap-4"
            style={boardColumnStyle}
          >
            {/* Left column — the board stage (board + board controls, JS-sized to the
                column width). The controls live inside desktopBoardStage under the board;
                the eval chart is NOT here — it lives in the right column's Eval tab
                (mobile parity), so desktopBoardStage omits it under the board when isMid. */}
            <div className="flex min-w-0 flex-col gap-2"><DesktopBoardStage {...desktopBoardStageProps} /></div>
            {/* Right column — the tabbed panel, bounded to the board height so its
                tabs scroll internally instead of stretching the page. */}
            <div className="flex min-h-0 min-w-0 flex-col" style={tabPanelHeightStyle}>
              {analysisTabs}
            </div>
          </div>
        </main>
        {hasPhoneFooter && phoneFooterNode(hasPinnedFooter ? MID_PINNED_FOOTER_CLASS : '')}
      </div>
    );
  }

  // ── Mobile takeover layout (< MOBILE_BREAKPOINT_PX) ───────────────────────────
  // Board + eval bar, then a tab view (Moves | Eval | Maia | FlawChess [| Stats]) that
  // fills the space down to the in-flow board-controls footer. The Stockfish PV lines
  // live at the top of the Eval tab (not above the board). The shell renders no header
  // and no bottom nav here (ProtectedLayout); the footer's More menu holds the exit,
  // settings, PGN/FEN tools and flip.
  if (isMobile) {
    return (
      <div
        data-testid="analysis-page"
        // pt-safe: no header above on phones, so the page itself clears the notch.
        className="flex min-h-0 flex-1 flex-col bg-background pt-safe"
      >
        {pasteModalNode}
        {engineGateNode}
        {/* Board + eval bar. */}
        {/* Board block: source caps + top player, board, bottom player. Free play has no players — the caps show alone. */}
        <div
          className="mx-auto flex w-full shrink-0 flex-col gap-1 px-2 pt-2"
          // Caps the block, so the board fills it and the SF eval bar and the clocks stay on the
          // board's edge. By height too, so the tabs keep a minimum (analysisTakeoverBoard.ts).
          style={{
            maxWidth: takeoverBoardBlockMaxWidth({ hasPlayerRows: showPlayerBars, hasExplainBar: isGameMode }),
          }}
        >
          <BoardHeaderRow
            flawChessEnabled={flawChessEnabled}
            showPlayerBars={showPlayerBars}
            color={topPlayerColor}
            pastedHeaders={pastedHeaders}
            gameData={gameData}
            playerClocks={playerClocks}
            position={position}
          />
          <BoardRow
            leftEvalBar={leftEvalBarNode()}
            board={chessBoardNode()}
            rightEvalBar={rightEvalBarNode()}
            containerRef={containerRef}
          />
          {showPlayerBars && (
            <BoardFooterRow
              player={
                <AnalysisPlayerBar
                  color={bottomPlayerColor}
                  pastedHeaders={pastedHeaders}
                  gameData={gameData}
                  playerClocks={playerClocks}
                  position={position}
                />
              }
            />
          )}
        </div>

        {/* Game load error (CLAUDE.md isError branch). */}
        {isGameMode && gameError && (
          <p className="shrink-0 px-3 py-2 text-sm text-muted-foreground">
            Failed to load game. Something went wrong. Please try again in a moment.
          </p>
        )}

        {/* Tab view — fills all vertical space between the board and the footer.
            Bounded chart height inside the Eval tab (not h-full): the board already
            dominates the viewport, so a greedy chart pushed the board-controls footer
            off-screen when the mobile browser's URL bar shrank the height. h-[120px]
            (the established mobile chart height) keeps the footer visible. A single
            Tabs tree serves both states —
            the Stats trigger/content render whenever the game is analyzed OR being
            analyzed (evalChartReady || evalPending), showing an Analyzing pill
            during analysis then the panel once evals land, so
            the Tabs subtree itself never remounts when a game-mode card transitions
            from unanalyzed to analyzed via the live poll (no cursor/variation-tree
            loss). Free play and an idle unanalyzed game just omit the Stats tab. */}
        {analysisTabs}

        {/* D-03: the Explain bar sits directly above the footer because the footer's 5
            BoardControls columns are at their limit on a 360px phone. The AnalysisTabs
            root is flex-1 min-h-0, so it absorbs this row's height. Never mount the bar
            inside MovesTab / AnalysisTabs: that component is shared by mobile and mid and
            would double-render on mobile. */}
        <ExplainBar placement="mobile" {...explainBarControls} />

        {/* In-flow board-controls footer — replaces the suppressed mobile nav bar. */}
        {phoneFooterNode('shrink-0')}
      </div>
    );
  }

  return (
    <div data-testid="analysis-page" className="flex min-h-0 flex-1 flex-col bg-background">
      {pasteModalNode}
      {engineGateNode}
      {/* No max-w-7xl at desk3col+, to reclaim horizontal space
          for the fluid grid; min-h-0/flex/h-full complete the min-h-0 chain from the
          App shell down into the grid row below. */}
      <main className="mx-auto w-full flex-1 px-4 py-2 pb-20 md:py-6 md:pb-6 md:px-6 desk3col:flex desk3col:h-full desk3col:min-h-0 desk3col:flex-col">
        {/* Cap the grid at its natural full-board width and center it
            (desk3col:mx-auto). Below the cap the fluid `1fr` center track still shrinks the
            board; above it the grid stops growing, so surplus width lands in the window
            margins and the side panels stay hugged to the board+bars instead of drifting
            apart. maxWidth is harmless below desk3col (stacked column, always narrower).
            desk3col:w-full gives the grid a definite width so the `1fr` track keeps a real
            basis; without it a bare mx-auto collapses the flex item to content width and
            starves the board's width measurement. */}
        <div
          className="flex flex-col gap-4 desk3col:mx-auto desk3col:grid desk3col:h-full desk3col:min-h-0 desk3col:w-full desk3col:grid-cols-[360px_1fr_360px]"
          style={{ maxWidth: DESKTOP_GRID_MAX_WIDTH_PX }}
        >

          {/* Maia column ──────────────────────────────────────────────────── */}
          {/* 3-column layout: left = Maia surfaces, matching the
              existing right panel's ~360px width (trade-off: narrower chart,
              fewer x-axis ticks, accepted for the thematic left-grouping). */}
          <div
            data-testid="analysis-human-column"
            className="flex w-full shrink-0 flex-col gap-4 min-w-0 desk3col:w-[360px] desk3col:min-h-0 desk3col:h-full desk3col:overflow-y-auto"
          >
            {/* Invisible spacer mirroring the board column's top player bar so the
                column's top card aligns with the board top (not the player-bar top) —
                same trick as the engine column. Desktop only; -mb-2 trims this
                column's gap-4 to the board column's gap-2. */}
            {showPlayerBars && (
              <div aria-hidden="true" className="hidden desk3col:block desk3col:invisible desk3col:-mb-2">
                <AnalysisPlayerBar
                  color={topPlayerColor}
                  pastedHeaders={pastedHeaders}
                  gameData={gameData}
                  playerClocks={playerClocks}
                  position={position}
                />
              </div>
            )}
            <FlawChessCard {...flawChessCardProps} />
            {/* Shared ELO slider between the two cards: it drives both the
                FlawChess and Maia engines, so it sits in the gap rather than inside
                either card. */}
            {eloSelector}
            <DesktopMaiaPanel {...desktopMaiaPanelProps} />
          </div>

          {/* Board column ──────────────────────────────────────────────────── */}
          {/* Fluid `1fr` grid track holding the JS-sized board stage (caps + players +
              board/eval-bars + eval chart). All sizing/scroll behavior lives inside
              desktopBoardStage (defined above) so this middle track is just its slot. */}
          <DesktopBoardStage {...desktopBoardStageProps} />

          {/* Side panel: engine + variation tree + controls. Narrower than the board
              column and stretched to the board column's
              height. overflow-hidden (not -y-auto): the column NEVER shows its own
              scrollbar — a too-tall stack is clipped at the viewport bottom, matching the
              board column's clip-don't-scroll rule. The move list
              keeps its own internal scroller, so no moves are lost. */}
          <div className="flex w-full shrink-0 flex-col gap-4 min-w-0 desk3col:w-[360px] desk3col:min-h-0 desk3col:h-full desk3col:overflow-hidden">

            {/* Spacer mirroring the board column's top player bar so the engine card
                top aligns with the board top (not the player-bar top). Desktop only
                (desk3col) where the columns sit side by side; invisible keeps its
                height. -mb-2 trims this column's gap-4 down to the board column's
                gap-2 so the spacer→card gap equals the bar→board gap. */}
            {showPlayerBars && (
              <div aria-hidden="true" className="hidden desk3col:block desk3col:invisible desk3col:-mb-2">
                <AnalysisPlayerBar
                  color={topPlayerColor}
                  pastedHeaders={pastedHeaders}
                  gameData={gameData}
                  playerClocks={playerClocks}
                  position={position}
                />
              </div>
            )}

            {/* Game load error (CLAUDE.md isError branch). */}
            {isGameMode && gameError && (
              <p className="text-sm text-muted-foreground p-2">
                Failed to load game. Something went wrong. Please try again in a moment.
              </p>
            )}

            {/* Board-height region: the engine + moves cards together span exactly the
                board's height at desk3col, so the moves card's bottom border lands on the
                board's bottom edge. The board controls sit under the board
                in the center column (not in the moves card footer). `--analysis-board-h` is
                the JS-measured board size; the desk3col:h-[var(...)] only binds it on the
                3-column desktop layout, leaving the stacked mobile layout at natural height.
                The tags panel below then sits beside the bottom player bar + eval chart. */}
            <div
              className="flex min-h-0 flex-col gap-4 desk3col:h-[var(--analysis-board-h)] desk3col:shrink-0"
              style={{ '--analysis-board-h': boardWidth ? `${boardWidth}px` : undefined } as CSSProperties}
            >
            {/* Engine info + lines + move list (desktop side panel). stockfishCard is also
                referenced in the mobile/mid Eval tab via mobileEngineLines; movesCard is
                desktop-only (mid/mobile show the move tree in the Moves tab). */}
            <StockfishCard {...stockfishCardProps} />
            <MovesCard
              onOpenPasteModal={() => setPasteModalOpen(true)}
              fen={position}
              getPgn={getPgn}
              getShareUrl={getShareUrl}
              variationTreeProps={movesCardVariationTreeProps}
              footer={<ExplainBar placement="desktop" {...explainBarControls} moveInfo={moveInfo} />}
            />
            </div>

            {/* Invisible spacer mirroring the board column's BOTTOM player bar so the
                Accuracies (MoveStats) card top aligns with the board-controls top:
                the board-height region above already lands its bottom on the
                board's bottom edge, but the board controls sit one player-bar lower (below
                the footer bar). This spacer drops the stats card by exactly that footer-bar
                height. desk3col:-my-2 trims the column's gap-4 on BOTH sides of the spacer
                down to the board column's gap-2, so the net offset is the bar height alone.
                Same trick as the top spacer; game mode only (free play has no player bars
                and no stats card). */}
            {isGameMode && gameData && (
              <div aria-hidden="true" className="hidden desk3col:block desk3col:invisible desk3col:-my-2">
                <AnalysisPlayerBar
                  color={bottomPlayerColor}
                  pastedHeaders={pastedHeaders}
                  gameData={gameData}
                  playerClocks={playerClocks}
                  position={position}
                />
              </div>
            )}
            {/* MoveStats card (Accuracies + two-sided category table) lives in the
                right column. The Missed/Allowed/Context tags sit under the eval
                chart in the board column (see analysis-board-tags), so this
                column shows the stats card only. withHighlight=true — its
                hover/cycle state still wires back onto the eval chart. */}
            <TagsPanel
              withHighlight
              section="stats"
              evalChartReady={evalChartReady}
              gameData={gameData}
              mainLine={mainLine}
              openLines={openLines}
              goToNode={goToNode}
              onPvChipClick={handlePvChipClick}
              setMoveListTopAlignSeq={setMoveListTopAlignSeq}
              setTagCommandedPly={setTagCommandedPly}
              setTagCommandSeq={setTagCommandSeq}
              setTagsHighlightedPlies={setTagsHighlightedPlies}
            />
          </div>

        </div>
      </main>
    </div>
  );
}

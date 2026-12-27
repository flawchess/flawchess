/**
 * Bots — the /bots page assembling the clocked bot-play board, the
 * localStorage resume gate + silent pending-store drain, and the setup screen.
 *
 * Default export (required by React.lazy in App.tsx, mirroring Analysis.tsx's
 * divergence from the app's named-export convention).
 *
 * Structured as an outer `BotsPage` (owner-scope resolution, snapshot
 * detection, pending-store drain, and the setup/game phase switch) and an inner
 * `BotsGame` (the game body, taking its `settings` as a required prop instead
 * of falling back to a hardcoded stub).
 *
 * SETUP AS THE SINGLE ENTRY POINT: with NO snapshot present, `BotsPage` renders
 * a setup view and `BotsGame` is not mounted at all until Start/Play fires. With
 * a snapshot present, `BotsGame` mounts immediately (so its engines warm) and
 * `ResumeGate` overlays the board; nothing starts until the user chooses Resume
 * or Discard. Discard and both result-surface "New game" actions all fall
 * through to the setup view rather than auto-starting a fresh
 * game — there is no second start path.
 *
 * PERSONA GRID AS THE DEFAULT SETUP VIEW: the setup view is `PersonaGrid` by
 * default, not `SetupScreen` directly. Selecting a persona opens
 * `PersonaDetailSurface`; its Play button and `SetupScreen`'s Start button both
 * call the SAME `handleStart` — the single start path. Selecting the Custom
 * entry shows the unchanged `SetupScreen` instead of the grid. The grid touches
 * only local UI state (`detailPersona`/`showCustomSetup`) — the snapshot/resume
 * precedence and boot plumbing above are untouched.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactElement } from 'react';
import { useNavigate } from 'react-router';
import { useQueryClient } from '@tanstack/react-query';
import { ArrowLeft } from 'lucide-react';
import { ChessBoard } from '@/components/board/ChessBoard';
import { BoardControls } from '@/components/board/BoardControls';
import { Button } from '@/components/ui/button';
import { BotGameBubble } from '@/components/bots/BotGameBubble';
import { BotDrawOfferActions } from '@/components/bots/BotDrawOfferActions';
import { BotGameMobileLayout } from '@/components/bots/BotGameMobileLayout';
import { BotGameDesktopLayout } from '@/components/bots/BotGameDesktopLayout';
import { MoveListPanel } from '@/components/bots/MoveListPanel';
import { GameControls } from '@/components/bots/GameControls';
import { GameResultDialog } from '@/components/bots/GameResultDialog';
import { ResumeGate } from '@/components/bots/ResumeGate';
import { EngineReadyGate } from '@/components/bots/EngineReadyGate';
import { SetupScreen } from '@/components/bots/SetupScreen';
import { PersonaGrid } from '@/components/bots/PersonaGrid';
import { PersonaDetailSurface } from '@/components/bots/PersonaDetailSurface';
import { botGameEnd, withGameEndMarkers } from '@/lib/gameEnd';
import { personaFor, type Persona } from '@/lib/personas/personaRegistry';
import { useThemedPersona } from '@/lib/personas/themedPersona';
import { useBotGame, type BotGameSettings } from '@/hooks/useBotGame';
import { useFitBoardToViewport } from '@/hooks/useFitBoardToViewport';
import { useBoardResize } from '@/hooks/useBoardResize';
import { DESKTOP_BOARD_DEFAULT_MAX_PX, DESKTOP_BOARD_FIT_MAX_PX } from '@/lib/boardSizePreference';
import { useIsDesktop, useIsTrainSideLayout } from '@/hooks/useIsDesktop';
import { useResultDialogHold } from '@/hooks/useResultDialogHold';
import { useUserProfile } from '@/hooks/useUserProfile';
import { feedbackAskDays } from '@/lib/feedbackAsk';
import { useBotPersonaWins, BOT_PERSONA_WINS_QUERY_KEY } from '@/hooks/useBotPersonaWins';
import { useDrainPendingStore, useStoreBotGame, toStoreRequest } from '@/hooks/useStoreBotGame';
import { useTier1EnqueueForGame } from '@/hooks/useEnqueueGame';
import { readSnapshot, clearSnapshot, type BotGameSnapshot } from '@/lib/botGameSnapshot';
import { usePublishMobileBoardControls } from '@/lib/mobileBoardControls';
import { useMarkPlayActive } from '@/lib/playActive';
import { removePendingStore } from '@/lib/botPendingStore';
import { isStorableBotGame } from '@/lib/botGamePgn';
import { resolvePlayerName } from '@/lib/playerName';
import { playSound, unlockAudio } from '@/lib/sounds';
import { buildAnalysisLineUrl, buildGameAnalysisUrl } from '@/lib/analysisUrl';
import type { CurrentStrength } from '@/types/users';

/* Desktop: the board fits the screen height (`useFitBoardToViewport`, same measured-chrome
 * approach as the Train solve screen) up to DESKTOP_BOARD_DEFAULT_MAX_PX, or to the size the
 * user picked with the corner grip (`useBoardResize`, Phase 268). It was capped at 600px. */

/** The cap below `lg`, high enough that only the screen binds the board there (the
 * stacked layout on an unfolded foldable or a tablet in portrait). */
const BOT_BOARD_PHONE_FRAME_MAX_PX = 1000;

/** Floor for the viewport-height shrink — below it the page scrolls instead of
 * shrinking the board into unusability (mirrors TRAIN_BOARD_MIN_WIDTH_PX). */
const BOT_BOARD_MIN_WIDTH_PX = 240;

/** Space kept free between the page container's bottom edge and the viewport
 * bottom on desktop. The container's own bottom padding is already
 * measured as chrome, so this is only visual breathing room. */
const BOT_BOARD_BOTTOM_GUTTER_PX = 12;

/** The same gutter below `lg`: `main`'s `pb-16` (App.tsx), which sits outside the measured
 * container and, with the container's own bottom padding, clears the fixed action bar, plus
 * 8px. Bug fix: that padding was not counted, so the page scrolled 28-52px on every phone. */
const BOT_BOARD_PHONE_FRAME_GUTTER_PX = 64 + 8;

/**
 * `personaFor` returns `undefined` for a
 * Custom-mode game; `BotGameBubble`'s `persona` prop is typed `| null` to
 * match `BOT_LINE_TABLES`'s `PersonaId`-keyed shape (a Custom game
 * has no persona to key copy off). A tiny module-scope conversion — never
 * inlined into `BotsGame`'s own body — keeps this one `??` from raising
 * `BotsGame`'s (report-only) cognitive complexity.
 */
function personaOrNull(persona: Persona | undefined): Persona | null {
  return persona ?? null;
}

/**
 * The draw-offer actions element, or
 * `undefined` when no offer is live — kept out of `BotsGame`'s own
 * body so it doesn't raise its (report-only) cognitive complexity, mirroring `personaOrNull` above.
 * `undefined` (not a rendered-but-empty element) is what lets
 * `BotGameBubble`'s `actions !== undefined` check skip its wrapper row
 * entirely while no offer is live.
 */
function drawOfferActionsOrUndefined(
  offerLive: boolean,
  onAccept: () => void,
  onDecline: () => void,
): ReactElement | undefined {
  if (!offerLive) return undefined;
  return <BotDrawOfferActions offerLive={offerLive} onAccept={onAccept} onDecline={onDecline} />;
}

interface BotsGameProps {
  /** The snapshot to resume from, or `null` for a fresh setup-started game. */
  resume: BotGameSnapshot | null;
  ownerKey: string | null;
  /** The settings this instance plays with — from the resumed snapshot, or
   * from the setup screen's Start. REQUIRED, no fallback: `BotsGame` is never
   * mounted with placeholder settings. */
  settings: BotGameSettings;
  /** Threaded down to the result surfaces' guest caveat — sourced from
   * `BotsPage`'s own `useUserProfile()` call, not a second hook call here. */
  isGuest: boolean;
  /** The player-side clock caption — resolved by
   * `BotsPage` from its own `useUserProfile()` call (lichess_username ->
   * chess_com_username -> "You"), never a second hook call here. */
  playerName: string;
  /**
   * The player's own current-strength
   * estimate, resolved by `BotsPage` from its single `useUserProfile()` call
   * (the same one `PersonaGrid`'s roster row already reads) — never a second
   * hook call here. `null` for guests / users with no qualifying estimate;
   * the desktop `PlayerBar`'s ratingLabel is then omitted entirely rather
   * than showing a placeholder.
   */
  currentStrength: CurrentStrength | null;
  /** Discard-confirmed: clears the snapshot and returns to the roster
   * (BotsPage's `handleDiscard`). */
  onDiscard: () => void;
  /** "New game" from either result surface returns to the setup
   * screen (unmounting this component) — it does NOT call `game.newGame()`. */
  onNewGame: () => void;
  /** "Rematch <Persona>" starts a fresh game with the SAME pinned
   * settings, via `BotsPage`'s existing `handleStart` — the single existing
   * start path (never a second one, never `game.newGame()`). */
  onRematch: (settings: BotGameSettings) => void;
  /** "Back to bots" in the bottom bar's More menu — returns to the roster
   * WITHOUT clearing the in-progress snapshot (see `BotsPage`'s
   * `handleBackToRoster` doc comment for the accepted trade-off). */
  onBackToRoster: () => void;
}

/**
 * The actual game body — today's page, minus owner-scope/snapshot-detection
 * concerns (now `BotsPage`'s job). `settings` is supplied by the caller
 * (resumed snapshot or setup screen). `ResumeGate` overlays the board
 * whenever a snapshot is present and the hook has not gone live yet:
 * the hook is mounted immediately either way, so its provider
 * bring-up effect warms the engines while the gate is still on screen.
 */
function BotsGame({
  resume,
  ownerKey,
  settings,
  isGuest,
  playerName,
  currentStrength,
  onDiscard,
  onNewGame,
  onRematch,
  onBackToRoster,
}: BotsGameProps): ReactElement {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // Three layouts: desktop (two columns, in-page controls), two columns with the fixed bottom
  // bar (landscape below `lg`), stacked with the fixed bottom bar (everything else).
  const isDesktop = useIsDesktop();
  const isSideLayout = useIsTrainSideLayout();
  // The board shrinks to whatever vertical room the viewport actually leaves
  // (same measured-chrome approach as the Train solve screen). `pageRef` is the
  // page container — a stable element across the desktop/mobile layout switch,
  // and its height minus the board's is exactly the chrome (clocks, controls,
  // bottom padding) the board has to share the viewport with.
  const pageRef = useRef<HTMLDivElement>(null);
  const boardRef = useRef<HTMLDivElement>(null);
  const fitPx = useFitBoardToViewport({
    columnRef: pageRef,
    boardRef,
    maxPx: isDesktop ? DESKTOP_BOARD_FIT_MAX_PX : BOT_BOARD_PHONE_FRAME_MAX_PX,
    minPx: BOT_BOARD_MIN_WIDTH_PX,
    gutterPx: isDesktop ? BOT_BOARD_BOTTOM_GUTTER_PX : BOT_BOARD_PHONE_FRAME_GUTTER_PX,
  });
  const { columnPx: boardPx, resize: boardResize } = useBoardResize({
    page: 'bots',
    fitPx,
    defaultMaxPx: DESKTOP_BOARD_DEFAULT_MAX_PX,
    minPx: BOT_BOARD_MIN_WIDTH_PX,
    enabled: isDesktop,
  });
  // Suppress the mobile app header while the game board is on screen — the
  // board + clocks need the vertical space (ProtectedLayout reads this flag).
  useMarkPlayActive();
  // `game.newGame` (a public hook API) is intentionally left UNCALLED
  // from this UI — both result surfaces below use `onNewGame` (returns to the
  // setup screen) instead.
  //
  // `newGame` is a PROPERTY of the object `useBotGame` returns, not a module
  // export, so knip cannot see it and CI will never flag it. Nothing enforces its
  // removal, and it currently has NO production caller — it is retained as hook
  // API (with its own `useBotGame.test.ts` coverage: book reset, uuid re-mint,
  // live reset, pending-store non-clobber) for a future in-place "rematch" caller.
  // The invariant that this UI never calls it IS enforced, but by Bots.test.tsx
  // (`expect(fakeGame.newGame).not.toHaveBeenCalled()` on both result surfaces),
  // not by a linter.
  const game = useBotGame(settings, resume ?? undefined, ownerKey);
  const hasUnlockedAudioRef = useRef(false);
  // Holds the result modal closed for a short window after
  // a human win so the confetti (fired from useBotGame's finalizeGame) plays
  // over the board first, and after a bot checkmate so the mating position
  // can be seen before the dialog covers it; false (no hold) otherwise.
  const resultDialogHeld = useResultDialogHold(game.outcome, settings.userColor);

  // Store the finished game ON FINISH, not
  // deferred to the next `/bots` mount.
  //
  // WHY this exists: `finalizeGame` (useBotGame.ts) only ENQUEUES the
  // finished game into localStorage — the actual POST would otherwise wait for
  // the NEXT `/bots` mount's `useDrainPendingStore` drain (BotsPage, below), so
  // the result screen's "Saved to your Library" row would have no signal to
  // gate on while the user is still looking at THIS result screen.
  //
  // WHY `useStoreBotGame()` and not `useDrainPendingStore()`: only the
  // former returns a full `UseMutationResult` whose `isSuccess` the result
  // surfaces below can read — the drain hook exposes no per-entry status to
  // its caller.
  //
  // WHY the localStorage queue still exists: it is the offline / 401-retry
  // durability fallback. This effect is an ADDITIONAL store
  // trigger, not a replacement — `finalizeGame` remains the ONLY
  // `enqueuePendingStore` call site (do not add
  // a second one here).
  //
  // WHY `removePendingStore` on success: it is the double-POST fix. Without
  // it, the next mount's drain would re-POST a game already stored. The
  // server is idempotent on `game_uuid`, so a stray double-POST
  // would be harmless — but harmless is not the bar; it must not
  // happen, and a call-count test pins it.
  //
  // Bug fix: onSuccess also invalidates BOT_PERSONA_WINS_QUERY_KEY. Without
  // this, `useBotPersonaWins`'s 5-minute `staleTime` query instance (mounted
  // once at `BotsPage` level, never unmounted across the setup -> game ->
  // result -> "New game" cycle) kept serving its pre-game win counts — a
  // user who just won a persona game saw the SAME star count on the roster
  // until the 5-minute window lapsed or a hard reload forced a real refetch.
  const store = useStoreBotGame();
  const storedGameUuidRef = useRef<string | null>(null);
  // FLAWCHESS-64: a game that ended before BOTH sides moved can never pass the
  // server's both-colors [%clk] gate, so it is never POSTed (`finalizeGame`
  // does not queue it either — the two predicates must agree). `store` then
  // stays idle forever, which `analyzeBusy` below has to account for.
  const isStorable = isStorableBotGame(game.moveHistory.length);
  useEffect(() => {
    if (game.outcome === null) return;
    if (game.pgn === null) return;
    if (!isStorable) return;
    if (storedGameUuidRef.current === game.gameUuid) return;
    // Latch FIRST, before the async mutate call: a re-render while the
    // mutation is in flight must not double-fire for the same gameUuid.
    storedGameUuidRef.current = game.gameUuid;
    store.mutate(
      toStoreRequest({
        gameUuid: game.gameUuid,
        pgn: game.pgn,
        settings,
        enqueuedAt: Date.now(),
      }),
      {
        onSuccess: () => {
          removePendingStore(ownerKey, game.gameUuid);
          void queryClient.invalidateQueries({ queryKey: BOT_PERSONA_WINS_QUERY_KEY });
        },
      },
    );
    // Deliberately depends on `store.mutate` (a stable TanStack Query
    // reference), not the whole `store` object — depending on `store` would
    // re-run this effect on every mutation status transition (pending ->
    // success), which the `storedGameUuidRef` latch guards against anyway
    // but is needless churn.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    game.outcome,
    game.pgn,
    game.gameUuid,
    isStorable,
    ownerKey,
    settings,
    store.mutate,
    queryClient,
  ]);

  // Unlock iOS/mobile-Chrome audio playback from the page's first
  // user gesture of ANY kind (useBotGame.attemptMove also unlocks on the
  // first board move, but a gesture on the controls/board container before
  // any move should unlock playback too).
  const handleFirstInteraction = useCallback((): void => {
    if (hasUnlockedAudioRef.current) return;
    hasUnlockedAudioRef.current = true;
    unlockAudio();
  }, []);

  // Analyze needs the server-assigned
  // game_id from the finish-time store (`store`, above) to enqueue tier-1
  // analysis and land on the game-mode board directly, so it's gated on the
  // store settling — see GameResultDialog's analyzeBusy doc
  // comments for the full rationale.
  const enqueueTier1 = useTier1EnqueueForGame();
  const storedGameId = store.data?.game_id ?? null;
  // Busy while the store mutation hasn't settled either way yet, OR the
  // tier-1 enqueue triggered by clicking Analyze is itself in flight.
  //
  // FLAWCHESS-64: an unstorable game never fires the mutation at all, so
  // `store` sits idle (neither isSuccess nor isError) and this would spin
  // forever — `isStorable` short-circuits it to "not busy", and handleAnalyze's
  // existing `storedGameId === null` branch already routes those games to the
  // free-play ?line= URL.
  const analyzeBusy =
    (isStorable && !store.isSuccess && !store.isError) || enqueueTier1.isPending;

  const handleAnalyze = useCallback((): void => {
    if (storedGameId === null) {
      // Store exhausted MAX_STORE_RETRIES (see useStoreBotGame.ts) — fall
      // back to the free-play ?line= URL so the user is never stranded
      // without a way to review the game.
      navigate(buildAnalysisLineUrl(game.moveHistory, settings.userColor));
      return;
    }
    // onSettled (not onSuccess) is deliberate: an enqueue failure still opens
    // the game-mode board with its move list, which beats stranding the user
    // on the result screen. The global MutationCache.onError already reports
    // the failure to Sentry — no second capture here.
    enqueueTier1.mutate(storedGameId, {
      onSettled: () => navigate(buildGameAnalysisUrl(storedGameId)),
    });
  }, [storedGameId, enqueueTier1, navigate, game.moveHistory, settings.userColor]);

  // Rematch — the SAME pinned settings, via the single existing start
  // path (BotsPage's handleStart, passed down as onRematch).
  const handleRematch = useCallback((): void => onRematch(settings), [onRematch, settings]);

  // Board orientation defaults to the user's own side facing them, but is now a
  // manual toggle driven by the flip board control (a live-game convenience —
  // it never affects the game itself, only which way the board is drawn).
  const [flipped, setFlipped] = useState(settings.userColor === 'black');
  const handleFlip = useCallback((): void => setFlipped((f) => !f), []);

  // Board-control navigation drives the hook's view-only `viewedPly` cursor
  // (never the live game): reset jumps to the start, back/forward step one ply.
  const { viewedPly, liveGamePly, viewPly } = game;
  const handleBack = useCallback(
    (): void => viewPly(Math.max(0, viewedPly - 1)),
    [viewPly, viewedPly],
  );
  const handleForward = useCallback(
    (): void => viewPly(Math.min(liveGamePly, viewedPly + 1)),
    [viewPly, viewedPly, liveGamePly],
  );
  const handleResetView = useCallback((): void => viewPly(0), [viewPly]);

  // Below `lg` the fixed bottom bar carries the game's actions in place of the main nav
  // (`BotGameMobileBar`). Bug fix: it was published by the stacked layout only, so an unfolded
  // foldable in landscape kept the nav bar, which covered the board controls and Resign.
  usePublishMobileBoardControls(
    isDesktop
      ? null
      : {
          onResign: game.resign,
          onBack: handleBack,
          onForward: handleForward,
          onFlip: handleFlip,
          onLeave: onBackToRoster,
          canGoBack: viewedPly > 0,
          canGoForward: viewedPly < liveGamePly,
        },
  );

  // The ONE shared `personaFor` lookup — resolved once per
  // render and reused by both layouts' player rows, the bubble, and the
  // result surfaces below, rather than each re-implementing the
  // `settings.personaId -> PERSONA_REGISTRY` ternary inline.
  const persona = useThemedPersona(personaFor(settings));
  // The draw offer's Accept/Decline pair renders
  // INSIDE the bubble (both breakpoints) — `drawOfferActionsOrUndefined`
  // returns `undefined` while no offer is live, which is what lets
  // `BotGameBubble` skip its actions wrapper entirely (no branch needed here).
  const drawOfferActions = drawOfferActionsOrUndefined(
    game.botDrawOfferPending,
    game.acceptBotDraw,
    game.declineBotDraw,
  );
  // The in-game speech bubble, one more
  // pre-built element beside botClock/board/controls. `game.botLine` drives
  // its content; `BotGameBubble` itself renders null for a null persona with
  // no actions (a Custom game with no live offer), so no branch is needed
  // here either.
  // Once the game has an outcome the terminal line moves INTO
  // `GameResultDialog` (with the avatar), so the board-side bubble goes
  // silent rather than showing the same sentence twice. It still occupies its
  // fixed slot — `BotGameBubble` lays the box out invisibly for a null line,
  // so the board does not resize at the moment the game ends.
  const bubble = (
    <BotGameBubble
      persona={personaOrNull(persona)}
      line={game.outcome === null ? game.botLine : null}
      actions={drawOfferActions}
    />
  );
  // How the finished game ended, on its last position only (not while scrubbing back).
  const gameEndMarkers = withGameEndMarkers(
    [],
    game.position,
    game.viewedPly === game.liveGamePly ? botGameEnd(game.outcome) : null,
  );
  const board = (
    <div ref={boardRef} className="w-full">
      <ChessBoard
        position={game.position}
        onPieceDrop={game.attemptMove}
        flipped={flipped}
        lastMove={game.lastMove}
        squareMarkers={gameEndMarkers}
        maxWidth={boardPx}
        resize={boardResize}
      />
    </div>
  );
  const boardControls = (
    <BoardControls
      onBack={handleBack}
      onForward={handleForward}
      onReset={handleResetView}
      onFlip={handleFlip}
      canGoBack={viewedPly > 0}
      canGoForward={viewedPly < liveGamePly}
      // 'tile': separate 48px tiles, the same board controls as the analysis board
      // and the opening explorer, at the height of the Resign button beside it.
      size="tile"
    />
  );
  // Move list (desktop side column only — hidden in the single-column layout).
  // `fillHeight` lets it flex-fill the side column so its box bottom aligns
  // with the board's bottom.
  const moveList = (
    <MoveListPanel
      moveHistory={game.moveHistory}
      liveGamePly={game.liveGamePly}
      viewedPly={viewedPly}
      onViewPly={viewPly}
      onReturnToLive={game.returnToLive}
      fillHeight
    />
  );
  // Reduced to the resign trigger — there is no user-side Offer draw button
  // (with its cooldown) or in-game mute toggle at any breakpoint. Desktop-only;
  // below `lg` the resign trigger lives inside `BotGameMobileBar`.
  const controls = <GameControls onResignConfirmed={game.resign} />;

  return (
    <div
      ref={pageRef}
      data-testid="bots-page"
      onPointerDown={handleFirstInteraction}
      // Below `lg` the bottom padding (20px plus the safe-area inset) and `main`'s `pb-16`
      // together clear the fixed action bar (83px), see BOT_BOARD_PHONE_FRAME_GUTTER_PX. The
      // top inset is here because the game hides the app header. Horizontal padding is deliberately tighter than
      // the usual p-4: every px of it comes straight off the board's width at
      // the narrower desktop widths.
      //
      // Vertical budget: the board is SQUARE and height-fitted
      // (`useFitBoardToViewport`), so every px of vertical chrome on this page
      // is a px off the board's WIDTH — it shrinks away from the screen edges
      // and leaves side gutters. Raising the control rows to 48px tap targets
      // cost ~36px, reclaimed here (8px top padding on mobile) plus the mobile stack's
      // `gap-2` and a halved BOT_BOARD_BOTTOM_GUTTER_PX. Keep that budget in
      // mind before adding height anywhere in this column.
      // Desktop widens to max-w-7xl so the height-fitted board is not cut by the page width
      // (Phase 268): the side column keeps its 20rem.
      className="mx-auto flex max-w-5xl flex-col gap-4 px-2 pt-safe-offset-2 pb-safe-offset-5 lg:max-w-7xl lg:py-4"
    >
      {isSideLayout ? (
        <BotGameDesktopLayout
          persona={personaOrNull(persona)}
          playerName={playerName}
          currentStrength={currentStrength}
          userColor={settings.userColor}
          activeColor={game.activeColor}
          flipped={flipped}
          whiteClockMs={game.whiteClockMs}
          blackClockMs={game.blackClockMs}
          fen={game.position}
          botLine={game.outcome === null ? game.botLine : null}
          drawOfferLive={game.botDrawOfferPending}
          onAcceptDraw={game.acceptBotDraw}
          onDeclineDraw={game.declineBotDraw}
          board={board}
          moveList={moveList}
          inPageControls={isDesktop ? { boardControls, resign: controls } : null}
          boardPx={boardPx}
        />
      ) : (
        // Stacked layout: bubble, then the board flanked by the two player
        // rows (the same rows as desktop / the analysis board).
        <BotGameMobileLayout
          persona={personaOrNull(persona)}
          playerName={playerName}
          currentStrength={currentStrength}
          userColor={settings.userColor}
          activeColor={game.activeColor}
          whiteClockMs={game.whiteClockMs}
          blackClockMs={game.blackClockMs}
          flipped={flipped}
          fen={game.position}
          bubble={bubble}
          board={board}
          boardPx={boardPx}
        />
      )}

      {resume !== null && !game.live && (
        <ResumeGate
          snapshot={resume}
          plyCount={game.liveGamePly}
          onResume={game.confirmLive}
          onDiscard={onDiscard}
        />
      )}

      {resume === null && !game.live && (
        <EngineReadyGate surface="bots" onStart={game.confirmLive} onRetry={game.retryEngineWarm} />
      )}

      {game.outcome !== null && (
        <GameResultDialog
          outcome={game.outcome}
          userColor={settings.userColor}
          open={!resultDialogHeld}
          // Dismissing without picking an action (X / outside click / Esc)
          // returns to the bot roster. Don't reveal a persistent result strip
          // over the finished board instead: it has no purpose of its own, and
          // its extra height also shrank the board on mobile.
          onDismiss={onNewGame}
          onNewGame={onNewGame}
          onAnalyze={handleAnalyze}
          storeSucceeded={store.isSuccess}
          isGuest={isGuest}
          analyzeBusy={analyzeBusy}
          personaName={persona?.name ?? null}
          persona={personaOrNull(persona)}
          botLine={game.botLine}
          onRematch={handleRematch}
        />
      )}
    </div>
  );
}

export default function BotsPage(): ReactElement {
  // `isError` is read, not just `isLoading`. A failed profile fetch
  // SETTLES the query (isLoading false, data undefined), so without this the
  // page booted normally with `ownerKey = null` and silently degraded to the
  // shared `…:anon` localStorage bucket: a logged-in user's in-progress
  // resumable game became invisible, and the new game's snapshot + setup
  // settings were written into the anon bucket where the NEXT user of the same
  // browser would find them. The ELO default also silently fell back to 1500,
  // indistinguishable from "no anchor". None of it surfaced to the user.
  // Bug fix: only without data. A failed REFETCH keeps the profile, and the error view would
  // unmount a running game, whose next move then overwrites its saved snapshot.
  const { data: profile, isLoading, isError: isProfileError } = useUserProfile();
  const isError = isProfileError && profile === undefined;
  const ownerKey = profile?.email ?? null;
  // ONE useBotPersonaWins() call here, prop-drilled into
  // PersonaGrid -> PersonaCard as winsByPersona/winsForPersona
  // (single-fetch-then-prop-drill, mirrors this file's existing single
  // useUserProfile() -> currentStrength prop). Loading/error both resolve to
  // `undefined` data, which PersonaCard's stars row already renders as its
  // all-outline zero-state — no isError branch needed here, this is a small
  // decorative stat row degrading gracefully, not a page-blocking query.
  const { data: winsByPersona } = useBotPersonaWins();
  // Passed down to BotsGame's guest caveat — reads `useUserProfile()`
  // once here rather than a second call in BotsGame.
  const isGuest = profile?.is_guest ?? false;
  // The player-side clock caption, resolved once here from
  // the single `useUserProfile()` call above (never a second hook call in
  // BotsGame) — lichess_username -> chess_com_username -> "You".
  const playerName = resolvePlayerName(profile);
  // The SAME single-fetch source PersonaGrid's
  // roster row already reads — prop-drilled into BotsGame's desktop
  // PlayerBar rather than a second hook call there.
  const currentStrength = profile?.current_strength ?? null;

  const [boot, setBoot] = useState<{ resume: BotGameSnapshot | null; nonce: number } | null>(
    null,
  );
  // Settings chosen at setup (Start/Play) or prefilled after a "New game"
  // reset. `null` means "no started game yet — show the setup view" whenever
  // `boot.resume` is also null (the setup view is the single
  // entry point for every new game; a snapshot still wins over it).
  const [startedSettings, setStartedSettings] = useState<BotGameSettings | null>(null);

  // Local UI state for the persona-first setup
  // view. `detailPersona` drives `PersonaDetailSurface`'s controlled `open`
  // (open whenever non-null); `showCustomSetup` swaps the default
  // `PersonaGrid` for the unchanged `SetupScreen`. Neither participates in
  // the snapshot/boot plumbing above — both are additive, reset back to the
  // grid default whenever a fresh setup view is entered (Start/new
  // game/discard, below).
  const [detailPersona, setDetailPersona] = useState<Persona | null>(null);
  const [showCustomSetup, setShowCustomSetup] = useState(false);

  // Boot effect: read the snapshot only once the profile has settled
  // (`!isLoading`). Reading it earlier would use the `anon` key (an
  // ordering trap) and silently miss a logged-in user's resumable game.
  // `boot === null` also gates the FIRST read only — a later `ownerKey`
  // change (e.g. login completing) does not re-trigger this effect, matching
  // "lazy seed, not a live subscription" (useBotGame's `resume` prop is a
  // lazy initializer, read once at first render).
  // `isError` gates this too — booting on a failed profile fetch is
  // exactly the "read the snapshot under the WRONG owner key" trap this effect
  // already guards against for `isLoading`.
  useEffect(() => {
    if (isLoading || isError) return;
    if (boot !== null) return;
    setBoot({ resume: readSnapshot(ownerKey), nonce: 0 });
  }, [isLoading, isError, ownerKey, boot]);

  // Drain the pending-store queue on mount, before/independently of the
  // gate — fires exactly once, after the profile has settled, regardless of
  // whether a gate is shown. Silent in this phase (no UI); fire-and-forget,
  // `drain()` never rethrows.
  const { drain } = useDrainPendingStore(ownerKey);
  const hasDrainedRef = useRef(false);
  useEffect(() => {
    // Never drain under a fallback `anon` key produced by a failed
    // profile fetch — that would POST (or fail to find) the wrong user's queue.
    if (isLoading || isError) return;
    if (hasDrainedRef.current) return;
    hasDrainedRef.current = true;
    void drain();
  }, [isLoading, isError, drain]);

  // Start (from SetupScreen's Start or PersonaDetailSurface's Play — the
  // SINGLE existing start path): remembers the chosen settings and
  // bumps `nonce` for a fresh `BotsGame` mount — `useBotGame` initializes
  // with exactly these settings, never with placeholders.
  const handleStart = useCallback((settings: BotGameSettings): void => {
    // Play the start sound here rather than from a mount
    // effect in `BotsGame` — this runs inside the Start/Play/Rematch click
    // gesture, which is what satisfies the iOS/mobile-Chrome autoplay policy
    // without depending on `unlockAudio` having already run.
    playSound('game-start');
    setStartedSettings(settings);
    // Reset the setup view back to its grid default for the NEXT time it is
    // shown (a later "new game"/discard), not the one just used to start.
    setShowCustomSetup(false);
    setDetailPersona(null);
    setBoot((prev) => ({ resume: null, nonce: (prev?.nonce ?? 0) + 1 }));
  }, []);

  // "New game" from either result surface unmounts `BotsGame` and
  // returns to the setup view (prefilled from the key that Start
  // already wrote) — it does NOT restart in place with the same settings.
  const handleNewGame = useCallback((): void => {
    setStartedSettings(null);
    setShowCustomSetup(false);
    setDetailPersona(null);
    setBoot((prev) => ({ resume: null, nonce: (prev?.nonce ?? 0) + 1 }));
  }, []);

  // "Back to bots" — mechanically identical to
  // `handleNewGame` above (unmounts `BotsGame`, falls through to the setup
  // view), but a DIFFERENT intent: this is a mid-game exit, not a post-
  // result "play again". Deliberately does NOT call `clearSnapshot`, so the
  // in-progress snapshot survives — navigating away from the page and back,
  // or reloading, restores the game through the existing `ResumeGate`
  // (snapshot precedence). There is no in-session resume affordance
  // on the roster itself.
  const handleBackToRoster = useCallback((): void => {
    setStartedSettings(null);
    setShowCustomSetup(false);
    setDetailPersona(null);
    setBoot((prev) => ({ resume: null, nonce: (prev?.nonce ?? 0) + 1 }));
  }, []);

  // Discard clears ONLY the in-progress snapshot (never the
  // pending-store queue — a separate key) and falls through to the
  // setup view rather than auto-starting a fresh game.
  const handleDiscard = useCallback((): void => {
    clearSnapshot(ownerKey);
    setStartedSettings(null);
    setShowCustomSetup(false);
    setDetailPersona(null);
    setBoot((prev) => ({ resume: null, nonce: (prev?.nonce ?? 0) + 1 }));
  }, [ownerKey]);

  // BEFORE the `boot === null` loading branch — on a profile error the
  // boot effect deliberately never runs, so `boot` stays null and this page
  // would otherwise sit on "Loading…" forever. Standard CLAUDE.md error copy.
  if (isError) {
    return (
      <div data-testid="bots-page-error" className="p-4 text-sm text-muted-foreground">
        Failed to load your profile. Something went wrong. Please try again in a moment.
      </div>
    );
  }

  if (boot === null) {
    return (
      <div data-testid="bots-page-loading" className="p-4 text-sm text-muted-foreground">
        Loading…
      </div>
    );
  }

  // Snapshot beats setup: a resumed game always mounts
  // `BotsGame` immediately, with `ResumeGate` overlaid.
  if (boot.resume !== null) {
    return (
      <BotsGame
        key={boot.nonce}
        resume={boot.resume}
        settings={boot.resume.settings}
        ownerKey={ownerKey}
        isGuest={isGuest}
        playerName={playerName}
        currentStrength={currentStrength}
        onDiscard={handleDiscard}
        onNewGame={handleNewGame}
        onRematch={handleStart}
        onBackToRoster={handleBackToRoster}
      />
    );
  }

  if (startedSettings === null) {
    // Custom entry: the unchanged SetupScreen, with a way back to
    // the grid. SetupScreen's own root/props are untouched — the back
    // affordance renders as a sibling above it, not a wrapper around it.
    if (showCustomSetup) {
      return (
        <>
          <div className="mx-auto flex max-w-md items-center p-4 pb-0">
            <Button
              variant="ghost"
              size="icon"
              aria-label="Back to bot roster"
              data-testid="btn-back-to-persona-grid"
              onClick={() => setShowCustomSetup(false)}
            >
              <ArrowLeft className="size-5" aria-hidden="true" />
            </Button>
          </div>
          <SetupScreen
            ownerKey={ownerKey}
            normalizedRating={profile?.current_strength?.rating ?? null}
            onStart={handleStart}
          />
        </>
      );
    }

    // Default setup view: browse the 36-persona roster. Selecting
    // a persona opens the detail surface; selecting Custom routes to
    // SetupScreen above. Both the detail surface's Play and SetupScreen's
    // Start call the same `handleStart` — no parallel start path.
    return (
      <>
        <PersonaGrid
          onSelectPersona={setDetailPersona}
          onSelectCustom={() => setShowCustomSetup(true)}
          winsByPersona={winsByPersona}
          feedbackAskDays={feedbackAskDays(profile)}
        />
        <PersonaDetailSurface
          persona={detailPersona}
          ownerKey={ownerKey}
          open={detailPersona !== null}
          onOpenChange={(open) => {
            if (!open) setDetailPersona(null);
          }}
          onStart={handleStart}
        />
      </>
    );
  }

  return (
    <BotsGame
      key={boot.nonce}
      resume={null}
      settings={startedSettings}
      ownerKey={ownerKey}
      isGuest={isGuest}
      playerName={playerName}
      currentStrength={currentStrength}
      onDiscard={handleDiscard}
      onNewGame={handleNewGame}
      onRematch={handleStart}
      onBackToRoster={handleBackToRoster}
    />
  );
}

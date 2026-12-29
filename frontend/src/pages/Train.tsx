/**
 * Train — the /train layout.
 *
 * Default export (required by React.lazy in App.tsx, mirroring Bots.tsx /
 * Analysis.tsx's divergence from the app's named-export convention).
 *
 * `/train/*` is one route, so this page parses the pathname
 * (`lib/trainRoute.ts`) and renders URL-routed tabs: Today (the landing, the
 * solve loop, the score screen and the blunder-check drill), Leaderboard and
 * Archive. An unknown `/train/*` path redirects to `/train`. Blunder check has
 * no tab and no beta gate (Phase 251 D-11, D-18): the Today card's Start button
 * mounts the drill host under Today and its exit returns to the card. Threat Check
 * (Phase 282 D-27) has no tab either, but its drill keeps a route of its own
 * (`THREAT_CHECK_DRILL_PATH`), so a reload stays in the drill: the card's Start
 * navigates there with the page's `threatStartRequested` flag set, and the exit
 * returns to Today. Without the flag (a reload, a deep link) the host only
 * resumes an open session. Sparring (Phase 288, `SPARRING_PATH`) works the same way, without a
 * flag: its host never starts a game by itself. A mode's rules (D-35) are a page of the same kind
 * (`TRAIN_RULES_PATHS`), opened from the mode card. A first puzzles Start by a user without rated
 * games and without a stored level shows the level step under Today before it composes. The session, the grading Worker and the loop flags
 * live in `useTrainLoop` (see its docstring for the session and loop rules
 * and the Today latch that keeps a Leaderboard-only visit from creating a
 * session or loading the engine).
 *
 * The tab bar shows everywhere except the immersive states (the solve loop,
 * the score screen, a cached restored reveal and a running blunder-check drill), where
 * the solve screen needs the full page height. The wrapper keeps the same element across tabs and only swaps
 * its class, so nothing remounts.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router';
import type { ReactElement } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useTrainLoop } from '@/hooks/useTrainLoop';
import type { UseTrainLoopResult } from '@/hooks/useTrainLoop';
import { useRouteDot } from '@/hooks/useFeatureRoute';
import { useTrainRulesPage } from '@/hooks/useTrainRulesPage';
import { useRecordFeatureRoute } from '@/hooks/useRecordFeatureRoute';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import { usePrepareThreatCheck } from '@/hooks/useThreatCheckSession';
import { useLevelGate } from '@/hooks/useTrainStartGates';
import { hasImportedGames, useUserProfile } from '@/hooks/useUserProfile';
import { TrainStartScreen } from '@/components/train/TrainStartScreen';
import { TrainSolveScreen } from '@/components/train/TrainSolveScreen';
import { TrainRulesStepper } from '@/components/train/TrainRulesStepper';
import { TrainScoreScreen } from '@/components/train/TrainScoreScreen';
import { TrainDevClock } from '@/components/train/TrainDevClock';
import { TrainLeaderboardCard } from '@/components/train/TrainLeaderboardCard';
import { SparringBeltDialogHost } from '@/components/train/sparring/belts/SparringBeltDialogHost';
import { TrainMedalDialogHost } from '@/components/train/medals/TrainMedalDialogHost';
import { TrainSubnav } from '@/components/train/TrainSubnav';
import { TrainArchiveTab } from '@/components/train/TrainArchiveTab';
import { BlunderCheckLevelStep } from '@/components/train/blunder-check/BlunderCheckLevelStep';
import { BlunderCheckTab } from '@/components/train/blunder-check/BlunderCheckTab';
import { SparringTab } from '@/components/train/sparring/SparringTab';
import type { SparringView } from '@/components/train/sparring/SparringTab';
import { ThreatCheckTab } from '@/components/train/threat-check/ThreatCheckTab';
import { TrainTodayActionsContext } from '@/components/train/trainTodayActions';
import type { TrainTodayActions } from '@/components/train/trainTodayActions';
import type { BlunderCheckLevel, TrainModeKey } from '@/types/train';
import {
  clearBlunderCheckSolutionCache,
  readBlunderCheckSolutionCache,
} from '@/lib/blunderCheckSolutionCache';
import { DEV_CLOCK_ENABLED } from '@/lib/devClock';
import { feedbackAskDays } from '@/lib/feedbackAsk';
import { unlockAudio } from '@/lib/sounds';
import { hasOpenSparringGame } from '@/lib/sparringSnapshot';
import { useSendFinishedGames } from '@/hooks/useSendFinishedGames';
import {
  parseTrainRoute,
  SPARRING_PATH,
  THREAT_CHECK_DRILL_PATH,
  TRAIN_TAB_PATHS,
} from '@/lib/trainRoute';
import { MODE_RULES } from '@/lib/trainRules';
import { TRAIN_POINTS_PER_PUZZLE } from '@/lib/trainScore';
import { cn } from '@/lib/utils';

/** Top padding of an immersive Train screen in the landscape band (no nav header above it). */
const TRAIN_SIDE_BAND_PAGE_TOP_CLASS = 'trainside:max-lg:pt-3';

/** Bottom padding of an immersive Train screen in the landscape band and in the short side layout
 * (a phone in landscape): the drills' height fit keeps only a small gutter there, so the page
 * padding shrinks with it. */
const TRAIN_SIDE_PAGE_BOTTOM_CLASS = 'trainside:max-lg:pb-2 trainside:short:pb-2';

/** The page wrapper's classes while a session view is on screen (the loop or a
 * restored reveal); it drops the phone top padding (see the comment at the
 * call site). Module-level so the branching stays out of `TrainPage`'s own
 * gated complexity. */
function trainPageClass(showLoop: boolean, restoredActive: boolean): string {
  // The landscape band hides the nav header during a drill (ProtectedLayout), so the top
  // padding shrinks there too: the short screen's height goes to the board.
  // Bug fix: a restored reveal lacked the side-layout paddings, so its board was a little larger
  // than the next puzzle's.
  const isSession = showLoop || restoredActive;
  return cn(
    'px-4 py-6 md:px-6',
    // Below lg (the phone frame) the header is hidden during a drill, so the progress row
    // starts at the top edge.
    isSession && 'max-lg:pt-0',
    isSession && TRAIN_SIDE_BAND_PAGE_TOP_CLASS,
    isSession && TRAIN_SIDE_PAGE_BOTTOM_CLASS,
  );
}

/** The modes that run under Today; the other two have a route of their own. */
type TodayMode = Extract<TrainModeKey, 'puzzles' | 'blunder_check'>;

/** The level preselected on the puzzles' level step (the same as on the drills' step). */
const DEFAULT_LEVEL: BlunderCheckLevel = 'intermediate';

/** The last button of the rules opened from a mode card; a first start says "Start". */
const RULES_DONE_LABEL = 'Got it';

/** The wrapper's classes on the tab views: the same max-w-7xl on every tab. */
const TRAIN_TAB_PAGE_CLASS = 'mx-auto w-full max-w-7xl px-4 py-2 md:px-6 md:py-6';

/** The solve loop, restored reveal and score screen. They render only on
 * Today, so one `isToday` gate covers all three. */
function TrainSessionViews({
  isToday,
  loop,
  isGuest,
  hasGames,
}: {
  isToday: boolean;
  loop: UseTrainLoopResult;
  isGuest: boolean;
  hasGames: boolean;
}): ReactElement | null {
  const { trainSession, gradingEngine, restoredActive, restoredReveal, showLoop, showScoreScreen } =
    loop;
  if (!isToday) return null;
  return (
    <>
      {restoredActive && restoredReveal && (
        <TrainSolveScreen
          puzzle={restoredReveal.puzzle}
          trainSession={trainSession}
          gradingEngine={gradingEngine}
          restoredSolve={restoredReveal}
          onNext={loop.handleRestoredNext}
        />
      )}
      {showLoop && trainSession.currentPuzzle && (
        <TrainSolveScreen
          puzzle={trainSession.currentPuzzle}
          trainSession={trainSession}
          gradingEngine={gradingEngine}
          onNext={loop.handleNext}
        />
      )}
      {showScoreScreen && trainSession.session && (
        <TrainScoreScreen
          score={{
            total: trainSession.sessionScore,
            max: trainSession.session.puzzle_count * TRAIN_POINTS_PER_PUZZLE,
          }}
          nextSessionDate={trainSession.session.expires_on}
          onDone={loop.returnToLanding}
          solvedOutcomes={trainSession.solvedOutcomes}
          noOwnPuzzles={trainSession.session.own_puzzle_count === 0}
          hasGames={hasGames}
          isGuest={isGuest}
          sessionId={trainSession.session.session_id}
        />
      )}
    </>
  );
}

export default function TrainPage(): ReactElement {
  const { pathname } = useLocation();
  const route = parseTrainRoute(pathname);
  const isToday = route?.tab === 'today';
  // FLAWCHESS-64: is_guest read from useUserProfile(), never useAuth().user
  // (always null, carries no is_guest; cf. Analysis.tsx's free-play ELO
  // default source comment).
  const { data: profile, isError: profileError } = useUserProfile();
  const isGuest = profile?.is_guest === true;
  // The two orthogonal flags the games-less Train copy
  // branches on. hasImportedGames is the SAME shared zero-game predicate
  // Home.tsx uses — never re-derived here.
  const hasGames = hasImportedGames(profile);
  // The blunder-check drill is hosted under Today (D-18, D-20): the card's Start sets this.
  // A cached solution (Analyze -> browser Back) mounts the host again, straight into it.
  // Declared with the other hooks, above the early returns.
  const [blunderCheckActive, setBlunderCheckActive] = useState(
    () => readBlunderCheckSolutionCache() !== null,
  );
  // A drill left running on another tab would keep its timers going out of sight, so leaving
  // Today ends it (the session stays open server-side and resumes from the next Start).
  if (!isToday && blunderCheckActive) setBlunderCheckActive(false);
  // Read when a puzzles compose lands, to veto entering the loop if a drill started meanwhile.
  const blunderCheckActiveRef = useRef(blunderCheckActive);
  useEffect(() => {
    blunderCheckActiveRef.current = blunderCheckActive;
  }, [blunderCheckActive]);
  // Set by BlunderCheckTab while a drill is on screen, so the page goes immersive like
  // the solve loop.
  const [blunderImmersive, setBlunderImmersive] = useState(false);
  // Threat Check (Phase 282 D-21, D-27) runs on its own route, for everyone. The flag says the
  // drill was opened by a Start tap in this page visit; it is in memory on purpose, so a reload
  // or a deep link never starts a session, it only resumes one.
  const isThreatCheck = route?.tab === 'threat-check';
  const [threatStartRequested, setThreatStartRequested] = useState(false);
  // Bug fix (Phase 282 review): the flag outlived the drill when the route was left without the
  // host's exit (a nav link, the browser's Back), so coming back with Back or Forward started a
  // session without a tap. It is dropped when the route is left. Tracked from the last render,
  // not as "off the route": the Start tap sets the flag one render before its navigation lands.
  const [wasThreatCheck, setWasThreatCheck] = useState(isThreatCheck);
  if (wasThreatCheck !== isThreatCheck) {
    setWasThreatCheck(isThreatCheck);
    if (!isThreatCheck) setThreatStartRequested(false);
  }
  const [threatImmersive, setThreatImmersive] = useState(false);
  const isSparring = route?.tab === 'sparring';
  const [sparringView, setSparringView] = useState<SparringView>('setup');
  // Bug fix: the puzzles never asked for a level, so a user without rated games who started
  // there (every guest landing on Train) got puzzles from 1500-rated players while the copy
  // said "players at your level". Their first Start now shows the level step the two drills
  // already show; the server composes from the stored level.
  const levelGate = useLevelGate();
  const [puzzlesLevelStep, setPuzzlesLevelStep] = useState(false);
  // Leaving Today drops the step, as it ends a blunder-check drill: nothing is saved yet.
  if (!isToday && puzzlesLevelStep) setPuzzlesLevelStep(false);
  // The mode a Threat Check or a Sparring score handed off to (D-27). Its start has to wait until
  // Today is on screen: the solve loop and the blunder-check host render only there.
  const pendingHandOff = useRef<TodayMode | null>(null);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const exitBlunderCheck = useCallback((): void => {
    setBlunderCheckActive(false);
    // The Today card reads the drill's new state (remaining, points, done) on return.
    void queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY });
  }, [queryClient]);
  const exitDrillRoute = useCallback((): void => {
    setThreatStartRequested(false);
    // The Today card reads the drill's new state (remaining, points, done) on return.
    void queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY });
    // Replace: the drill's entry leaves the history, as a blunder-check drill leaves none.
    void navigate(TRAIN_TAB_PATHS.today, { replace: true });
  }, [queryClient, navigate]);
  // No /train/* handler rejects guests, so canTrain only waits for the
  // profile to resolve.
  const canTrain = profile != null;
  const isSparringGame = isSparring && sparringView === 'game';
  const loop = useTrainLoop({ isToday, canTrain, pausesEngine: isSparringGame });
  // Phase 282 D-18: the landing asks for a first Threat Check session to be prepared, so the
  // first Start does not wait. Sent when Today comes on screen and after a settings save (the
  // mode may just have been switched on); the server decides whether anything is to do.
  const prepareThreatCheck = usePrepareThreatCheck();
  useEffect(() => {
    if (isToday && canTrain) prepareThreatCheck();
  }, [isToday, canTrain, prepareThreatCheck]);
  useSendFinishedGames(profile?.email ?? null, isToday);
  const { trainSession, showLoop, showScoreScreen, restoredActive } = loop;
  const recordRouteStep = useRecordFeatureRoute();
  const showStartRouteDot = useRouteDot('control:train-start');
  const showThreatCheckRouteDot = useRouteDot('control:train-threat-check-start');
  const showSparringRouteDot = useRouteDot('control:train-sparring-start');
  const showTodayRouteDot = useRouteDot('subtab:train-today');
  const rulesMode = route?.tab === 'rules' ? route.mode : null;
  const { openRules, closeRules } = useTrainRulesPage(isToday);
  const pageImmersive =
    loop.immersive ||
    (blunderCheckActive && blunderImmersive) ||
    (isThreatCheck && threatImmersive) ||
    (isSparring && sparringView !== 'setup') ||
    rulesMode !== null;

  // D-21: the Train step completes on Start or Resume (fresh and resume
  // share this one handler), never on opening Train. useTrainLoop stays
  // route-agnostic. No Umami event: drill_sessions.entered_at already records the
  // press server-side (stamped by the compose the press runs).
  function handleEnterLoop(): void {
    if (!isToday) {
      handOffToToday('puzzles');
      return;
    }
    // Reverse hand-off: a drill host never stays mounted under the solve loop.
    setBlunderCheckActive(false);
    // The level is asked only before a session is composed: an open session already holds its
    // puzzles, so a level picked now would not change them (the next fresh Start asks).
    if (levelGate.awaitingLevel && trainSession.session === null) {
      setPuzzlesLevelStep(true);
      return;
    }
    startPuzzlesLoop();
  }

  function startPuzzlesLoop(): void {
    loop.enterLoop({
      // Phase 269 review: the press now composes, which can fail or come back empty, so the
      // route step is recorded only once the loop is really entered.
      onEntered: () => recordRouteStep({ action: 'done', step: 'train' }),
      shouldEnter: () => !blunderCheckActiveRef.current,
    });
  }

  /** The level step's Start: save the level, then compose from it. */
  function handleConfirmPuzzlesLevel(level: BlunderCheckLevel): void {
    levelGate.confirm(level, () => {
      setPuzzlesLevelStep(false);
      startPuzzlesLoop();
    });
  }

  function handleStartBlunderCheck(): void {
    if (!isToday) {
      handOffToToday('blunder_check');
      return;
    }
    // The puzzles Start is composing; its launcher row disables this button, this is the backstop.
    if (trainSession.isStarting) return;
    // No feature-route step and no Umami event: the session row records the press server-side.
    // Phase 251 UAT dropped the blunder-check route dot (the pending-puzzles badge already
    // points at Train).
    // The lead-in's move sounds play from timers, not from a tap: unlock audio in this one.
    unlockAudio();
    // A Start tap composes or resumes, it never restores: a solution cached before the page
    // mounted on another tab (so the host never validated it) must not swallow the tap.
    clearBlunderCheckSolutionCache();
    // Callable from the puzzle score screen (the D-12 hand-off): leave it first. From the
    // landing there is nothing to leave, so skip the session re-read it would fire.
    if (showLoop || showScoreScreen || restoredActive) loop.returnToLanding();
    setBlunderCheckActive(true);
  }

  /** "Continue with ..." on a score of a mode with a route of its own (D-27): back to Today first,
   * where the effect below starts the mode. */
  function handOffToToday(mode: TodayMode): void {
    // Inside the tap: the start itself runs from an effect, where audio could not be unlocked.
    unlockAudio();
    pendingHandOff.current = mode;
    exitDrillRoute();
  }

  // Starts the mode a score on another route handed off to, once Today is on screen.
  // react-router's navigate is a transition, so the tap itself still renders the drill route.
  useEffect(() => {
    if (!isToday || pendingHandOff.current === null) return;
    const mode = pendingHandOff.current;
    pendingHandOff.current = null;
    if (mode === 'puzzles') handleEnterLoop();
    else handleStartBlunderCheck();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs when Today comes on screen; the two handlers are fresh closures every render.
  }, [isToday]);

  function handleStartThreatCheck(): void {
    // The puzzles Start is composing; its launcher row disables this button, this is the backstop.
    if (trainSession.isStarting) return;
    // No Umami event: the session row records the press server-side. The feature-route step is
    // recorded by the host once a session is really started (the start can answer "no supply").
    // The move sounds play from timers, not from a tap: unlock audio in this one.
    unlockAudio();
    setBlunderCheckActive(false);
    setThreatStartRequested(true);
    // Replace: Back from the drill leaves Train, as it does from a blunder-check drill, and the
    // Today entry is not left behind twice once the exit returns to it.
    void navigate(THREAT_CHECK_DRILL_PATH, { replace: true });
  }

  function handleStartSparring(): void {
    if (trainSession.isStarting) return;
    unlockAudio();
    setBlunderCheckActive(false);
    // Replace: as for Threat Check.
    void navigate(SPARRING_PATH, { replace: true });
  }

  // All hooks are above: an unknown /train/* path lands on Today.
  if (route === null) {
    return <Navigate to={TRAIN_TAB_PATHS.today} replace />;
  }

  if (profile == null) {
    return (
      <div className="px-4 py-6 md:px-6" data-testid="train-page">
        {profileError ? (
          <p className="text-sm text-muted-foreground" data-testid="train-profile-error">
            Failed to load your profile. Something went wrong. Please try again in a moment.
          </p>
        ) : (
          <p className="text-sm text-muted-foreground" data-testid="train-profile-loading">
            Loading your profile…
          </p>
        )}
      </div>
    );
  }

  const todayActions: TrainTodayActions = {
    startPuzzles: handleEnterLoop,
    startBlunderCheck: handleStartBlunderCheck,
    startThreatCheck: handleStartThreatCheck,
    startSparring: handleStartSparring,
    openRules,
  };

  const landingActive = !(
    showLoop ||
    showScoreScreen ||
    restoredActive ||
    blunderCheckActive ||
    puzzlesLevelStep
  );

  let pageClass = TRAIN_TAB_PAGE_CLASS;
  if (isSparringGame) {
    // The game brings the bot game's own frame, so the page adds none around it.
    pageClass = '';
  } else if (pageImmersive) {
    pageClass = trainPageClass(
      showLoop ||
        blunderImmersive ||
        threatImmersive ||
        rulesMode !== null ||
        (isSparring && sparringView === 'rules'),
      restoredActive,
    );
  }

  return (
    // While a puzzle is on screen the phone header is suppressed
    // (`useMarkPlayActive`), so the top padding would only push the pinned
    // progress row + board down — drop it below `sm`, the header's own
    // breakpoint. Otherwise the tab views share one max-w-7xl wrapper.
    <TrainTodayActionsContext.Provider value={todayActions}>
    <div
      className={pageClass}
      data-testid="train-page"
    >
      {!pageImmersive && (
        <TrainSubnav
          // The routes without a tab belong to Today: the Threat Check score screen and Sparring's
          // setup show under that tab. (The rules pages are always immersive.)
          active={route.tab === 'leaderboard' || route.tab === 'archive' ? route.tab : 'today'}
          showTodayRouteDot={showTodayRouteDot}
        />
      )}
      {/* The layout owns the medal and belt dialogs so they open on any tab (a Leaderboard
          deep link included). It is unmounted in the immersive views, so it
          never covers a session, and it sits at a stable position so a tab
          switch keeps its dismissed state. */}
      {!pageImmersive && <TrainMedalDialogHost isGuest={isGuest} next={<SparringBeltDialogHost />} />}
      {/* The landing stays mounted but hidden on the other tabs once Today has
          been visited: the settings draft waits a second before it saves, so an
          edit followed by a quick tab switch would otherwise lose the save, and
          the return to Today shows no skeleton flash. `isVisible` keeps the
          one-shot effects (feedback-ask view, streak arrival snapshot) from
          firing out of sight: the host bubble and streak card mount only
          while Today is on screen. */}
      {loop.todayVisited && landingActive && (
        <div className={cn('mt-4', !isToday && 'hidden')} data-testid="train-today-panel">
          {/* Landing screen only: the strip is vertical chrome above the solve
              screen's board column, which on mobile is pinned and sized to the
              viewport — every row above it comes straight out of the board. Time
              travel is only ever ARMED from the landing screen anyway (a change
              bounces back here via returnToLanding), so nothing is lost by
              hiding it once a session is running. Today panel only: its handler
              fires a session read. */}
          {DEV_CLOCK_ENABLED && <TrainDevClock onChange={loop.returnToLanding} />}
          <TrainStartScreen
            session={trainSession.session}
            today={trainSession.today}
            // The read is idle on the first commit, before the mount effect
            // fires it, so `isSessionPending` alone would flash the no-session
            // state on every first Today click. No `today` and no error yet
            // means the first read is still to come.
            isLoading={
              trainSession.isSessionPending ||
              (trainSession.today === null && !trainSession.isSessionError)
            }
            isError={trainSession.isSessionError}
            isStarting={trainSession.isStarting}
            isStartError={trainSession.isStartError}
            sessionScore={trainSession.sessionScore}
            onSettingsSaved={() => {
              loop.requestSessionReread();
              prepareThreatCheck();
            }}
            onRetry={loop.requestSessionReread}
            isGuest={isGuest}
            hasGames={hasGames}
            feedbackAskDays={feedbackAskDays(profile)}
            isVisible={isToday}
            showRouteDot={showStartRouteDot}
            showThreatCheckRouteDot={showThreatCheckRouteDot}
            showSparringRouteDot={showSparringRouteDot}
            // Read on every render: leaving or ending a game always comes with one.
            hasOpenSparringGame={hasOpenSparringGame(profile.email)}
          />
        </div>
      )}
      {isToday && puzzlesLevelStep && (
        <div className="mt-4" data-testid="train-puzzles-level-panel">
          <BlunderCheckLevelStep
            mode="puzzles"
            initialLevel={DEFAULT_LEVEL}
            saving={levelGate.saving}
            error={levelGate.saveFailed}
            onConfirm={handleConfirmPuzzlesLevel}
            onBack={() => setPuzzlesLevelStep(false)}
          />
        </div>
      )}
      <TrainSessionViews isToday={isToday} loop={loop} isGuest={isGuest} hasGames={hasGames} />
      {route.tab === 'leaderboard' && (
        <div className="mx-auto mt-4 w-full max-w-2xl" data-testid="train-leaderboard-panel">
          <TrainLeaderboardCard isGuest={isGuest} />
        </div>
      )}
      {route.tab === 'archive' && (
        <div className="mt-4" data-testid="train-archive-panel">
          <TrainArchiveTab list={route.list} />
        </div>
      )}
      {rulesMode !== null && (
        <TrainRulesStepper
          rules={MODE_RULES[rulesMode]}
          doneLabel={RULES_DONE_LABEL}
          onDone={closeRules}
          onBack={closeRules}
        />
      )}
      {isThreatCheck && (
        <div className={cn(!threatImmersive && 'mt-4')} data-testid="train-threat-check-panel">
          <ThreatCheckTab
            onImmersiveChange={setThreatImmersive}
            onExit={exitDrillRoute}
            startRequested={threatStartRequested}
            onStarted={() => recordRouteStep({ action: 'done', step: 'threat-check' })}
          />
        </div>
      )}
      {isSparring && (
        <div className={cn(sparringView === 'setup' && 'mt-4')} data-testid="train-sparring-panel">
          <SparringTab
            profile={profile}
            onViewChange={setSparringView}
            onExit={exitDrillRoute}
            onStarted={() => recordRouteStep({ action: 'done', step: 'sparring' })}
          />
        </div>
      )}
      {isToday && blunderCheckActive && (
        // The margin spaces the panel from the tab bar, which an immersive drill hides. Bug fix
        // (phone landscape): it pushed the board 16px down, as much as a short screen can spare.
        <div className={cn(!blunderImmersive && 'mt-4')} data-testid="train-blunder-check-panel">
          <BlunderCheckTab onImmersiveChange={setBlunderImmersive} onExit={exitBlunderCheck} />
        </div>
      )}
    </div>
    </TrainTodayActionsContext.Provider>
  );
}

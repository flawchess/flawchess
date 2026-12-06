/**
 * TrainStartScreen: the pre-loop landing states for /train. `Train.tsx`
 * reads today's session automatically on mount (a read that never composes,
 * Phase 269: visiting must not jump into the solve loop or create a session)
 * and renders this component whenever the loop is not active. Start composes.
 *
 * State selection is a single ordered branch chain (`resolveLandingState`),
 * not scattered inline ternaries — the states are mutually exclusive and
 * exactly one always matches.
 *
 * Every state renders the same three blocks (`LandingGrid`): the streak card
 * (`TrainStreakCard`), one card per mode (`TrainModeSettings`: launcher row, pitch and a
 * collapsed settings footer) and the schedule card. Desktop puts the mode cards on the
 * left and the streak card above the schedule on the right; phones stack streak, modes,
 * schedule. All of them edit ONE settings draft (`useTrainSettingsDraft`) owned here, which
 * a mode card's "Turn on" writes to as well. The session state drives the
 * puzzles card's launcher row (Start, Resume or done with today's Points). The weekly
 * leaderboard lives on its own tab, not here (the card's rank line links to it).
 *
 * The medal dialog is not rendered here: the Train page layout owns
 * `TrainMedalDialogHost`, outside the immersive views, so it opens on any tab
 * and never over a session.
 *
 * `isVisible` is false while the Today panel is mounted but hidden (the player
 * is on another tab). `TrainLandingHost` (a feedback-ask view POST on mount)
 * and `TrainStreakCard` (reads and rewrites the streak arrival snapshot on
 * mount) are one-shot consumers, so they mount only while visible; a landing
 * the player cannot see must record nothing. `TrainScheduleSettings` stays
 * mounted at a stable child position so its debounced save survives a tab
 * switch.
 */

import type { ReactElement, ReactNode } from 'react';
import { format, parseISO } from 'date-fns';
import { Link } from 'react-router';
import { Button } from '@/components/ui/button';
import { FeedbackAskBubble } from '@/components/feedback/FeedbackAskBubble';
import { EmptyState } from '@/components/ui/empty-state';
import { LoadError } from '@/components/ui/load-error';
import { TRAIN_BUTTON_CLASS, TRAIN_CTA_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { ImportAskActions } from '@/components/train/ImportAskActions';
import { SignupAskActions } from '@/components/train/SignupAskActions';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { TrainReminderResurfaceBanner } from '@/components/train/TrainReminderResurfaceBanner';
import { DEFAULT_MODE_SIZE, TrainModeSettings } from '@/components/train/TrainModeSettings';
import type { TrainLauncherMode } from '@/components/train/TrainModeLauncherRow';
import type { PuzzlesLanding } from '@/components/train/puzzlesLanding';
import { TrainScheduleSettings } from '@/components/train/TrainScheduleSettings';
import { TrainStreakCard } from '@/components/train/TrainStreakCard';
import { TrainTeaserCards } from '@/components/train/TrainTeaserCards';
import { useTrainProgress } from '@/hooks/useTrainProgress';
import { useTrainSettings } from '@/hooks/useTrainSettings';
import { useTrainSettingsDraft } from '@/hooks/useTrainSettingsDraft';
import {
  GUEST_SIGNUP_ASK_SCORE,
  IMPORT_ASK_LANDING,
  NO_OWN_DUE_TODAY_COPY,
  REMINDER_INSTALL_ASK,
  isRevealTourDone,
  landingHost,
} from '@/lib/trainBotCopy';
import { trackFeature } from '@/lib/analytics';
import { cn } from '@/lib/utils';
import type { TrainSessionResponse } from '@/types/train';

export interface TrainStartScreenProps {
  session: TrainSessionResponse | null;
  /** The user's local day from the session read; null until the first read lands. */
  today: string | null;
  isLoading: boolean;
  isError: boolean;
  /** The puzzles Start/Resume is composing the session (spinner on the button). */
  isStarting: boolean;
  /** The last puzzles Start/Resume failed to compose. */
  isStartError: boolean;
  /**
   * The session's score, seeded server-side from `TrainSessionResponse.solved_results`
   * — see `useTrainSession`'s `sessionScore` docstring. Only consumed by the
   * 'completed' state.
   */
  sessionScore: number;
  /**
   * Re-fires the session read after a `TrainScheduleSettings` save actually
   * persists, so an untouched session of a now-stale `puzzles_per_session`
   * reads as none on THIS visit (the next Start recomposes it) rather than
   * showing the old size until the next page load.
   */
  onSettingsSaved: () => void;
  /** Loads the session again from the error state's Retry button. */
  onRetry: () => void;
  /** From `useUserProfile().data`, never `useAuth().user` (FLAWCHESS-64). Puts the sign-up ask (sentence +
   * "What changes?"/"Sign up free" buttons) into the host bubble and hides
   * the reminder/QR section on `TrainScheduleSettings`. */
  isGuest: boolean;
  /** `hasImportedGames(useUserProfile().data)`. A registered account without games gets the import ask + "Import games"
   * button in the host bubble instead of the reminder ask. */
  hasGames: boolean;
  /** Non-null while the server says the milestone feedback ask is active:
   * the user's active days for Hilda's copy. From
   * `feedbackAskDays(useUserProfile().data)`. */
  feedbackAskDays: number | null;
  /**
   * False while the Today panel is hidden behind another tab. The one-shot
   * landing children (`TrainLandingHost`, `TrainStreakCard`) mount only while
   * this is true, so a landing the player cannot see records no feedback-ask
   * view and consumes no streak arrival. The schedule card ignores it, to keep
   * its pending debounced save.
   */
  isVisible: boolean;
  /**
   * D-21 / D-03: whether the Train step's feature-route dot sits on the start
   * button (Start and Resume share it). Decided by the page and passed
   * as a prop so this component stays hook-free for its provider-less tests.
   */
  showRouteDot: boolean;
}

/**
 * The landing page is the same content column as the Import page —
 * `mx-auto w-full max-w-2xl` on top of the page-level `px-4 py-6 md:px-6`
 * (see Import.tsx's `<main>` and Train.tsx). Without the max-width the
 * settings chips stretch edge-to-edge on a wide window while the text sits
 * flush against the left gutter. Text stays left-aligned inside the column.
 *
 * The column widens from lg so the mode cards and the streak/schedule column fit side
 * by side. Only the landing states use this — `TrainSolveScreen` is a two-column lg
 * layout that must keep the full page width.
 *
 * There is no top padding: the Today panel's `mt-4` supplies the gap under the
 * tabs. Bottom padding is `pb-6 md:pb-8`.
 */
const LANDING_CONTAINER_CLASS =
  'mx-auto flex w-full max-w-2xl flex-col items-start gap-4 pb-6 text-left md:pb-8 lg:max-w-4xl';

/** One column on phones (streak card, mode cards, schedule card, in DOM order). From lg the
 * mode cards span both rows of the left column, and the streak card sits above the schedule on
 * the right. The second row takes the leftover height (`1fr`), so when the mode cards are the
 * taller side the spare space lands under the schedule, never between it and the streak card. */
const LANDING_GRID_CLASS =
  'grid w-full grid-cols-1 items-start gap-4 lg:grid-cols-2 lg:grid-rows-[auto_1fr]';
const LANDING_STREAK_CELL_CLASS = 'min-w-0 lg:col-start-2 lg:row-start-1';
const LANDING_MODES_CELL_CLASS = 'min-w-0 lg:col-start-1 lg:row-span-2 lg:row-start-1';
const LANDING_SCHEDULE_CELL_CLASS = 'min-w-0 lg:col-start-2 lg:row-start-2';

/** The landing's three blocks. The cells are always rendered (the streak cell stays empty while
 * the panel is hidden), so the schedule card keeps its tree position and its pending debounced
 * save across a tab switch. */
function LandingGrid({
  todayCard,
  modes,
  schedule,
}: {
  todayCard: ReactNode;
  modes: ReactElement;
  schedule: ReactElement;
}): ReactElement {
  return (
    <div className={LANDING_GRID_CLASS} data-testid="train-landing-grid">
      <div className={LANDING_STREAK_CELL_CLASS}>{todayCard}</div>
      <div className={LANDING_MODES_CELL_CLASS}>{modes}</div>
      <div className={LANDING_SCHEDULE_CELL_CLASS}>{schedule}</div>
    </div>
  );
}


type LandingState =
  | { kind: 'loading' }
  | { kind: 'error' }
  | { kind: 'empty' }
  // No session yet (Phase 269): Start composes one. The count comes from `/train/progress`.
  | { kind: 'none' }
  | { kind: 'completed'; score: number; nextSessionDate: string }
  | { kind: 'resume'; solved: number; total: number }
  | { kind: 'fresh'; puzzleCount: number };

/**
 * Single explicit resolution of the landing states. Order matters:
 * loading/error must be checked first; empty (no session_id) before any
 * puzzle-count math; completed/resume (both require solved_count > 0, or
 * solved_count === puzzle_count) before fresh (requires solved_count === 0).
 * A session with no own puzzles lands like any other; the one sentence that says
 * so is `showNoOwnDue` below.
 */
function resolveLandingState(
  session: TrainSessionResponse | null,
  today: string | null,
  isLoading: boolean,
  isError: boolean,
  sessionScore: number,
): LandingState {
  // Only the FIRST load blanks the landing. A schedule save re-fetches the
  // session while the old one is still in hand; showing "Loading…"
  // then unmounted the whole landing mid-edit. The old session keeps
  // rendering instead, with Start disabled until the fresh one lands.
  // Bug fix (Phase 269 review): with no session yet, `session === null` is the normal pre-Start
  // state, so a settings-save re-read blanked the landing and unmounted the slider mid-edit.
  // Only a read that has never landed (`today === null`) shows Loading.
  if (isLoading && session === null && today === null) return { kind: 'loading' };
  if (isError) return { kind: 'error' };
  // The read landed and found no session: not empty, just not started yet.
  if (session === null && today !== null) return { kind: 'none' };
  // Per TrainSessionResponse's own contract, session_id is null exactly when
  // no eligible puzzle was found (puzzle_count is then always 0 too).
  if (session === null || session.session_id === null) return { kind: 'empty' };
  // A session with progress but NO puzzles left to serve is also completed:
  // the backend marks a session 'completed' excluding lazily-evicted rows,
  // so a completed-in-window response can legitimately carry
  // solved_count < puzzle_count with an empty puzzles array. Without this
  // clause that shape fell through to 'resume', rendering a Resume button
  // with nothing behind it.
  const nothingLeftToServe = session.puzzles.length === 0 && session.solved_count > 0;
  if (
    session.puzzle_count > 0 &&
    (session.solved_count >= session.puzzle_count || nothingLeftToServe)
  ) {
    return { kind: 'completed', score: sessionScore, nextSessionDate: session.expires_on };
  }
  if (session.solved_count > 0 && session.solved_count < session.puzzle_count) {
    return {
      kind: 'resume',
      solved: session.solved_count,
      total: session.puzzle_count,
    };
  }
  return { kind: 'fresh', puzzleCount: session.puzzle_count };
}

/**
 * The landing page's opener: a bot speaking a greeting in the same
 * `TrainBotBubble` the solve loop and score screen use. Tank the Ox hosts
 * until the intro stepper has been completed (he also opens intro
 * step 1, so the landing page introduces the same host the first puzzle
 * does); afterwards the host rotates daily through all 24 personas, keyed
 * on the server-supplied `session_date` (see `landingHost`). Only the
 * session date is read, so the header renders identically for every
 * landing state on a given day.
 *
 * There is no page heading: the bubble already says what the page is, and
 * the nav tab carries the "Train" label.
 *
 * For a guest the bubble also carries the sign-up ask, the SAME sentence and
 * action pair the guest score screen ends on (`GUEST_SIGNUP_ASK_SCORE` +
 * `SignupAskActions`), so the one prompt a guest sees on landing and on
 * finishing are literally the same words. It is hidden until the guest has
 * completed a session (today's, or an earlier one stamped `sr_explained_at`),
 * and shown on phones too.
 *
 * A registered account with no push subscription from a phone
 * (`has_mobile_subscription === false`, account-wide) gets the reminder ask
 * instead. Desktop subscriptions deliberately don't count: the ask is about
 * the phone app. Strict `=== false`: while settings are still loading the
 * sentence stays hidden rather than flashing in and out. Guests never see it
 * (they get the sign-up ask, and a guest has no reminder slot). It is hidden
 * until the reveal tour is completed.
 *
 * Once the intro stepper is completed and the
 * milestone feedback ask is active, Hilda's `FeedbackAskBubble` replaces the
 * whole host bubble (daily rotating host plus the sign-up/import/reminder
 * asks), on phones too. Tank's intro is never displaced.
 */
function TrainLandingHost({
  session,
  today,
  isGuest,
  hasGames,
  feedbackAskDays,
  sessionCompleted,
  showNoOwnDue,
}: {
  session: TrainSessionResponse | null;
  /** The user's local day, keying the daily host before a session exists. */
  today: string | null;
  isGuest: boolean;
  hasGames: boolean;
  feedbackAskDays: number | null;
  /** Today's session is done (the 'completed' landing state). */
  sessionCompleted: boolean;
  /** An established user whose open session holds no puzzle from their own games (D-13). */
  showNoOwnDue: boolean;
}): ReactElement {
  const { data: settings } = useTrainSettings();
  const host = landingHost({
    // Phase 269: before Start there is no session, so the read's `today` keys the rotation.
    sessionDate: session?.session_date ?? today,
    introSeenAt: settings?.intro_seen_at,
  });
  // A registered zero-game account gets the import ask in place of the
  // reminder ask, the first step before Train has anything of its own to
  // serve.
  const showImportAsk = !isGuest && !hasGames;
  // The install/reminder ask waits until onboarding is over, so a first visit
  // only reads Tank's welcome. That means the whole three-part reveal tour is
  // done, not just its first part.
  const onboardingDone = settings !== undefined && isRevealTourDone(settings.reveal_tour_stage);
  const showReminderAsk =
    !isGuest && !showImportAsk && onboardingDone && settings?.has_mobile_subscription === false;
  // The guest sign-up ask (sentence and buttons) waits until the
  // guest has completed a session, so they try Train before being asked to
  // sign up. `sr_explained_at` is stamped by the first completed session's
  // score screen, sessions with no own puzzles included, but a reload around the end of
  // the session skips that screen (and its stamp), so today's completed
  // landing counts on its own.
  const showSignupAsk = isGuest && (sessionCompleted || settings?.sr_explained_at != null);
  // On a phone the avatar + bubble pushed the streak card and
  // its Start button below the fold, so the bubble is phone-hidden. Tank's intro
  // (intro stepper not yet completed) keeps it there, and so do the sign-up and
  // import asks (their buttons are the next step for a guest or a
  // zero-game account, worth the push-down). The reminder-install ask stays
  // desktop-only. Gated on loaded settings so a returning user's bubble never
  // flashes in before hiding.
  const isIntroHost = settings != null && settings.intro_seen_at == null;
  const keepOnPhone = isIntroHost || showSignupAsk || showImportAsk || showNoOwnDue;
  // Tank's intro wins; Hilda takes the host only once the intro stepper is
  // completed. Requiring LOADED settings also means no view is counted on a
  // render that would flip to Tank a moment later.
  const introDone = settings?.intro_seen_at != null;
  const askDays = introDone ? feedbackAskDays : null;
  return (
    <div
      // The feedback ask shows on phones while active, accepting that it
      // pushes the streak card down; otherwise the phone-hiding rule is unchanged.
      className={cn('w-full', !keepOnPhone && askDays == null && 'max-sm:hidden')}
      data-testid="train-landing-host"
    >
      {askDays != null ? (
        // The ask takes the whole bubble, so it outranks the
        // reminder-install ask (shown indefinitely to anyone without a phone
        // push subscription) and the import ask.
        <FeedbackAskBubble surface="train-landing" activeDays={askDays} avatarSize="large" />
      ) : (
        <TrainBotBubble
          persona={host.persona}
          state="prompt"
          avatarSize="large"
          actions={landingActions(showSignupAsk, showImportAsk)}
        >
          <p data-testid="train-tagline">{host.copy}</p>
          {showNoOwnDue && <p data-testid="train-landing-no-own-due">{NO_OWN_DUE_TODAY_COPY}</p>}
          {showSignupAsk && (
            <p data-testid="train-landing-signup-ask">{GUEST_SIGNUP_ASK_SCORE}</p>
          )}
          {showImportAsk && <p data-testid="train-landing-import-ask">{IMPORT_ASK_LANDING}</p>}
          {showReminderAsk && (
            <p data-testid="train-landing-reminder-ask">{REMINDER_INSTALL_ASK}</p>
          )}
        </TrainBotBubble>
      )}
    </div>
  );
}

function landingActions(showSignupAsk: boolean, showImportAsk: boolean): ReactElement | undefined {
  if (showSignupAsk) return <SignupAskActions source="train-landing" />;
  if (showImportAsk) return <ImportAskActions source="train-landing" />;
  return undefined;
}

/**
 * The two tailored empty-state bodies (cold-start / exhausted)
 * plus the generic fallback — chosen purely from the server-computed
 * `pool_state` discriminant. The client performs no arithmetic over
 * `mastered_count`/`waiting_count`/`blob_pending_count` to pick between them;
 * a pending or errored progress query falls back to the generic copy rather
 * than guessing.
 */
function TrainEmptyBody({
  progress,
}: {
  progress: ReturnType<typeof useTrainProgress>;
}): ReactElement {
  const poolState = progress.isPending || progress.isError ? undefined : progress.data?.pool_state;

  if (poolState === 'no_material') {
    return (
      <div data-testid="train-empty-no-material">
        <EmptyState
          layout="page"
          title="Import & analyze your games to start training"
          subtitle="Train drills your own blunders once they're analyzed."
          action={
            <Button variant="brand-outline" asChild className={TRAIN_CTA_BUTTON_CLASS}>
              <Link to="/library/import" data-testid="btn-train-import-games">
                Import games
              </Link>
            </Button>
          }
        />
      </div>
    );
  }

  if (poolState === 'exhausted' && progress.data) {
    const { mastered_count, next_due_date } = progress.data;
    const nextDueCopy =
      next_due_date !== null
        ? `Next review: ${format(parseISO(next_due_date), 'MMM d, yyyy')}.`
        : 'Nothing due right now — nice work.';
    return (
      <div data-testid="train-empty-exhausted">
        <EmptyState layout="page" title="All caught up!" subtitle={`${mastered_count} mastered. ${nextDueCopy}`} />
      </div>
    );
  }

  // Fallback (available / pending / errored): guessing between the two
  // tailored states without a resolved discriminant is the failure this
  // fallback exists to prevent.
  return (
    <EmptyState
      layout="page"
      title="No puzzles available yet"
      subtitle="Analyze more games to build your training pool."
    />
  );
}

/**
 * What today's puzzle session tells the puzzles launcher row. The session response, not the
 * server's per-mode estimate, decides whether Start or Resume shows and how many puzzles are
 * left. 'empty' and the load states carry none, so the row falls back to the server mode.
 */
function puzzlesLandingFor(state: LandingState): PuzzlesLanding | undefined {
  // 'none' (no session yet) also falls back to the server mode: its count is the session size
  // Start would compose (Phase 269 D-03).
  switch (state.kind) {
    case 'completed':
      return { state: 'done', left: 0, pointsToday: state.score };
    case 'resume':
      return { state: 'in_progress', left: state.total - state.solved, pointsToday: 0 };
    case 'fresh':
      return { state: 'pending', left: state.puzzleCount, pointsToday: 0 };
    default:
      return undefined;
  }
}

export function TrainStartScreen({
  session,
  today,
  isLoading,
  isError,
  isStarting,
  isStartError,
  sessionScore,
  onSettingsSaved,
  onRetry,
  isGuest,
  hasGames,
  feedbackAskDays,
  isVisible,
  showRouteDot,
}: TrainStartScreenProps): ReactElement {
  const state = resolveLandingState(session, today, isLoading, isError, sessionScore);
  const progress = useTrainProgress();
  // D-13: the exhausted day. "Established" means the user has imported games and has finished a
  // puzzles session before (an assumption recorded for owner review). Strict `=== true`, so a
  // pending progress query never flashes the sentence. Not shown once today's session is done.
  const showNoOwnDue =
    (state.kind === 'fresh' || state.kind === 'resume') &&
    session?.own_puzzle_count === 0 &&
    hasGames &&
    progress.data?.modes.puzzles.first_session_done === true;
  // The one settings draft: the mode rows and the schedule card all edit it, so a debounced
  // save never overwrites another edit. It lives here (above the early returns) so a pending
  // save survives the loading state and a tab switch.
  const settingsDraft = useTrainSettingsDraft({ onSaved: onSettingsSaved });

  // An off launcher row's Turn on writes the default size into the shared draft, so it rides
  // the same debounced PUT as the sliders (D-09). Nothing happens until settings have loaded.
  const handleTurnOn = (mode: TrainLauncherMode): void => {
    if (settingsDraft.draft === null) return;
    if (mode === 'puzzles') {
      trackFeature('action', { target: 'train-mode-turn-on-puzzles' });
      settingsDraft.update({ puzzlesPerSession: DEFAULT_MODE_SIZE });
      return;
    }
    trackFeature('action', { target: 'train-mode-turn-on-blunder-check' });
    settingsDraft.update({ blunderCheckPerSession: DEFAULT_MODE_SIZE });
  };

  // Matches the existing muted text-only route-loading pattern
  // (`import-required-loading` / `bots-loading`) rather than a new skeleton.
  if (state.kind === 'loading') {
    return (
      <div className="p-6 text-sm text-muted-foreground" data-testid="train-session-loading">
        Loading…
      </div>
    );
  }

  if (state.kind === 'error') {
    return (
      <div className="flex flex-col items-center gap-2" data-testid="train-start-screen">
        <LoadError resource="your training session" variant="centered" />
        <Button
          variant="brand-outline"
          className={TRAIN_BUTTON_CLASS}
          data-testid="btn-train-session-retry"
          onClick={onRetry}
        >
          Retry
        </Button>
      </div>
    );
  }

  // The streak card and the mode cards render in every landing state, so both modes stay
  // reachable. A re-read after a schedule save may replace the session, so the puzzles Start
  // is disabled while loading, while Start is composing, and when the composition came back
  // empty.
  const todayCard = isVisible && <TrainStreakCard />;
  // The "coming soon" teasers sit under the mode cards, in the same column (SEED-261204-eji).
  const modeCards = (
    <div className="flex w-full flex-col gap-4">
      <TrainModeSettings
        settingsDraft={settingsDraft}
        puzzlesLanding={puzzlesLandingFor(state)}
        puzzlesStartDisabled={isLoading || isStarting || state.kind === 'empty'}
        puzzlesStarting={isStarting}
        puzzlesStartError={isStartError && !isStarting}
        showRouteDot={showRouteDot}
        onTurnOn={handleTurnOn}
      />
      <TrainTeaserCards />
    </div>
  );
  const completed = state.kind === 'completed';

  if (state.kind === 'empty') {
    // With puzzles off, "no puzzles available" copy would be wrong (the user chose zero);
    // the mode cards are where they turn the mode back on.
    const puzzlesOff = progress.data?.modes.puzzles.state === 'off';
    return (
      <div className={LANDING_CONTAINER_CLASS} data-testid="train-start-screen">
        <TrainReminderResurfaceBanner />
        <LandingGrid
          todayCard={todayCard}
          modes={modeCards}
          schedule={<TrainScheduleSettings settingsDraft={settingsDraft} isGuest={isGuest} />}
        />
        {!puzzlesOff && <TrainEmptyBody progress={progress} />}
      </div>
    );
  }

  return (
    <div className={LANDING_CONTAINER_CLASS} data-testid="train-start-screen">
      <TrainReminderResurfaceBanner />
      {isVisible && (
        <TrainLandingHost
          session={session}
          today={today}
          isGuest={isGuest}
          hasGames={hasGames}
          feedbackAskDays={feedbackAskDays}
          sessionCompleted={completed}
          showNoOwnDue={showNoOwnDue}
        />
      )}
      <LandingGrid
        todayCard={todayCard}
        modes={modeCards}
        schedule={
          <TrainScheduleSettings
            settingsDraft={settingsDraft}
            nextSessionDate={state.kind === 'completed' ? state.nextSessionDate : undefined}
            isGuest={isGuest}
          />
        }
      />
    </div>
  );
}

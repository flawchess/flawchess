import { lazy, Suspense, useState, useCallback, useEffect, useRef } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { Navigate, Outlet, Route, BrowserRouter as Router, Routes, useLocation, useSearchParams } from 'react-router';
import * as Sentry from "@sentry/react";
import { Link } from 'react-router';
import { QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import { queryClient } from '@/lib/queryClient';
import logoUrl from '@/assets/logo-source/logo.svg';
import { Toaster } from '@/components/ui/sonner';
import { toast } from 'sonner';
import { Tooltip, TooltipProvider } from '@/components/ui/tooltip';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';
import { TRAIN_NAV_BADGE_DONE_CLASS, TRAIN_NAV_BADGE_DUE_CLASS } from '@/lib/theme';
import { BookOpenIcon, MenuIcon, LogOutIcon, TrophyIcon, DoorOpen, Shield, FolderOpen, Bot, Puzzle, Search, Activity, MessageSquare, Settings as SettingsIcon } from 'lucide-react';
import {
  Drawer, DrawerContent, DrawerHeader, DrawerTitle, DrawerClose,
} from '@/components/ui/drawer';

import { apiClient } from '@/api/client';
import { usePlayActive } from '@/lib/playActive';
import { useMobileBoardControls } from '@/lib/mobileBoardControls';
import type { MobileBoardControls } from '@/lib/mobileBoardControls';
import { BoardControls } from '@/components/board/BoardControls';
import { BotGameMobileBar } from '@/components/bots/BotGameMobileBar';
import { TrainRevealActionBar } from '@/components/train/TrainRevealActionBar';
import { TrainRulesActionBar } from '@/components/train/TrainRulesActions';
import { AuthProvider, useAuth } from '@/hooks/useAuth';
import { InstallPromptBanner } from '@/components/install/InstallPromptBanner';
import { ApiOutageNotice } from '@/components/layout/ApiOutageNotice';
import { FeedbackModal } from '@/components/feedback/FeedbackModal';
import { FeedbackAskModalHost } from '@/components/feedback/FeedbackAskModalHost';
import { ImpersonationPill } from '@/components/admin/ImpersonationPill';
import { useUserProfile } from '@/hooks/useUserProfile';
import { AuthPage } from '@/pages/Auth';
import { ForgotPasswordPage } from '@/pages/ForgotPasswordPage';
import { ResetPasswordPage } from '@/pages/ResetPasswordPage';
import { HomePage } from '@/pages/Home';
import { LibraryPage } from '@/pages/library/LibraryPage';
import { OAuthCallbackPage } from '@/pages/OAuthCallbackPage';
import { OpeningsPage } from '@/pages/Openings';
import { EndgamesPage } from '@/pages/Endgames';
import { AdminPage } from '@/pages/Admin';
import { PrivacyPage } from '@/pages/Privacy';
import { ThemeMotion } from '@/components/theme/ThemeMotion';
import { SettingsSheet, SettingsSheetButton } from '@/components/settings/SettingsSheetButton';
import { SettingsDialogButton } from '@/components/settings/SettingsDialogButton';
import { WelcomePage } from '@/pages/Welcome';
import { useImportPolling, useActiveJobs } from '@/hooks/useImport';
import { useReadiness } from '@/hooks/useReadiness';
import { useNavUnlocked, useRouteDotPlacement } from '@/hooks/useFeatureRoute';
import { FeatureRouteRecorder } from '@/components/feature-route/FeatureRouteRecorder';
import { RouteDot } from '@/components/feature-route/RouteDot';
import { removeRetiredDotKeys } from '@/lib/retiredLocalStorage';
import { isNavActive, type RouteNav } from '@/lib/featureRoute';
import { useTrainProgress } from '@/hooks/useTrainProgress';
import { useReminderResurfaceRedirect } from '@/hooks/useReminderResurface';
import { useDevicePushResync } from '@/hooks/useDevicePushResync';
import { useSendFinishedGames } from '@/hooks/useSendFinishedGames';
import { useFirstTouchSync } from '@/hooks/useFirstTouchSync';
import { distinctIdFromToken, identifyUser, navDestinationOf, trackFeature, type UmamiAccountType } from '@/lib/analytics';
import type { UserProfile } from '@/types/users';
import { captureHandoffMarker } from '@/lib/handoffMarker';
import { useReturnToTracking } from '@/hooks/useReturnToTracking';
import { rememberLastSection } from '@/lib/lastSection';
import { useIsTrainBandBar, useIsTrainSideLayout } from '@/hooks/useIsDesktop';

// Lazy-loaded so the Stockfish JS/WASM bundle stays off every other route.
// Analysis.tsx uses export default (React.lazy needs a default export), unlike
// every other route component.
const AnalysisPage = lazy(() => import('./pages/Analysis'));
// Lazy-loaded /bots route. Bots.tsx also uses export default (like AnalysisPage).
const BotsPage = lazy(() => import('./pages/Bots'));
// Lazy-loaded because it pulls the Stockfish WASM grading worker. Train.tsx also
// uses export default (like Analysis/Bots).
const TrainPage = lazy(() => import('./pages/Train'));
// Lazy-loaded because it attaches a ~30 KB dashboard stylesheet and two chart
// scripts that don't belong in the main bundle. ActivityPage.tsx also uses
// export default (like Analysis/Bots/Train).
const ActivityPage = lazy(() => import('./pages/activity/ActivityPage'));

const IMPORT_REQUIRED_MESSAGE = 'Import your games first to unlock this feature.';

/** Explains a locked nav link on hover; an unlocked link renders bare. */
function LockedNavTooltip({ locked, children }: { locked: boolean; children: ReactNode }): ReactNode {
  return locked ? <Tooltip content={IMPORT_REQUIRED_MESSAGE}>{children}</Tooltip> : children;
}

// Waiting-count badge display cap — anything above this
// renders as `${NAV_BADGE_MAX_DISPLAY}+` rather than the exact count.
const NAV_BADGE_MAX_DISPLAY = 99;

// ─── Non-visual job completion watcher ────────────────────────────────────────

function ImportJobWatcher({ jobId, onDone }: { jobId: string; onDone: (jobId: string) => void }) {
  const { data } = useImportPolling(jobId);

  useEffect(() => {
    if (data?.status === 'completed' || data?.status === 'failed') {
      onDone(jobId);
    }
  }, [data?.status, jobId, onDone]);

  return null;
}

// ─── Nav items ────────────────────────────────────────────────────────────────

// NAV_ITEMS and BOTTOM_NAV_ITEMS are INTENTIONALLY different — NAV_ITEMS feeds
// NavHeader (desktop) and MobileMoreDrawer (mobile "More"), while
// BOTTOM_NAV_ITEMS feeds MobileBottomBar only.
// /analysis is deliberately absent from BOTTOM_NAV_ITEMS: it has no bottom-bar
// slot and reaching it via the More drawer is the intended path.
// This divergence must NOT be "fixed" into a single shared array — see
// IMPORT_EXEMPT_ROUTES below, the shipped bug from nav surfaces silently
// disagreeing with each other, which is exactly the failure mode a well-meaning
// unification would reintroduce.
const NAV_ITEMS = [
  { to: '/library', label: 'Library', Icon: FolderOpen },
  { to: '/train', label: 'Train', Icon: Puzzle },
  { to: '/bots', label: 'Bots', Icon: Bot },
  { to: '/openings', label: 'Opening', Icon: BookOpenIcon },
  { to: '/endgames', label: 'Endgame', Icon: TrophyIcon },
  { to: '/analysis', label: 'Analysis', Icon: Search },
] as const;

// See the comment on NAV_ITEMS above — this array stays at 5 entries by design;
// /analysis is NOT added here.
const BOTTOM_NAV_ITEMS = [
  { to: '/library', label: 'Library', Icon: FolderOpen },
  { to: '/train', label: 'Train', Icon: Puzzle },
  { to: '/bots', label: 'Bots', Icon: Bot },
  { to: '/openings', label: 'Opening', Icon: BookOpenIcon },
  { to: '/endgames', label: 'Endgame', Icon: TrophyIcon },
] as const;

// Admin nav item appended at render time when profile.is_superuser === true.
// Kept out of the `as const` NAV_ITEMS tuple so the conditional spread below does
// not widen the type; declared here so both NavHeader and MobileMoreDrawer share
// the same object literal and icon.
const ADMIN_NAV_ITEM = { to: '/admin', label: 'Admin', Icon: Shield } as const;
// Hosted Activity Pulse dashboard, superuser-only like ADMIN_NAV_ITEM above —
// same conditional-append pattern on both nav surfaces below.
const ACTIVITY_NAV_ITEM = { to: '/activity', label: 'Activity', Icon: Activity } as const;
type NavItem = (typeof NAV_ITEMS)[number] | typeof ADMIN_NAV_ITEM | typeof ACTIVITY_NAV_ITEM;

// Feedback opens a modal, it is not a route, so it is a button, not a NAV_ITEMS entry. Both nav
// surfaces render it right after the main items (after Analysis), before the superuser items.
// It replaced the floating bottom-right button (Phase 267 UAT): that one covered the analysis
// panel's bottom edge on desktop and was hidden on phones, which now reach it in the More drawer.
// Testids are btn-*, not nav-*/drawer-nav-*: the exact-order nav tests collect those link prefixes.
const FEEDBACK_LABEL = 'Feedback';

/** Opens the feedback modal from a nav surface. One Umami panel-open per open (D-03: a user tap). */
function trackFeedbackOpen(): void {
  trackFeature('panel-open', { target: 'feedback' });
}

// Titles in the phone header. Pages without it (HEADERLESS_ROUTES) need no entry.
const ROUTE_TITLES: Record<string, string> = {
  '/openings': 'Opening',
  '/admin': 'Admin',
  '/analysis': 'Analysis',
  '/activity': 'Activity',
};

// ─── Nav lock helper ──────────────────────────────────────────────────────────

/**
 * Routes reachable regardless of import state:
 * - `/library` — where you GO to import, so it can never be import-gated.
 * - `/admin` — superuser-only, gated by SuperuserRoute instead.
 * - `/bots` — free bot play, whose audience IS guests and zero-game users.
 * - `/analysis` — the paste-a-FEN-or-PGN entry point is already ungated and
 *   guest-friendly (a pasted game contributes to neither chess_com_game_count
 *   nor lichess_game_count, so it cannot accidentally unlock the import-gated
 *   nav either). A locked nav entry pointing at an open route would be
 *   incoherent.
 * - `/activity` — superuser-only like `/admin`, gated by SuperuserRoute
 *   instead. An import-gate on top of the superuser gate would be incoherent
 *   for the same reason `/admin` is exempt.
 * - `/train` — every account may train with zero games (composition serves red
 *   herrings and similarly rated players' blunders without game input).
 *
 * One definition shared by all three nav surfaces. Don't copy this check into a
 * surface: divergent copies let the surfaces disagree about which routes are
 * locked.
 */
const IMPORT_EXEMPT_ROUTES: ReadonlySet<string> = new Set(['/library', '/admin', '/bots', '/analysis', '/activity', '/train']);

function isNavLocked(to: string, navUnlocked: boolean): boolean {
  return !IMPORT_EXEMPT_ROUTES.has(to) && !navUnlocked;
}

// ─── Nav indicators (red dots + Train badge) ──────────────────────────────────

interface NavIndicators {
  navUnlocked: boolean;
  /** The nav item carrying the route dot, or null when the dot is elsewhere or absent. */
  routeNav: RouteNav | null;
  /** The route dot is on the settings: the desktop cogwheel, on phones More and its Settings row. */
  settingsDot: boolean;
  /** Rendered pending-count label (all Train modes), or null when the numeric badge is hidden. */
  trainBadgeLabel: string | null;
  /** True once today's streak goal is met (any one mode done, D-30): the badge turns grey. */
  trainDayComplete: boolean;
}

// Shared by NavHeader and MobileBottomBar so the two nav surfaces can never
// disagree about which item carries a dot or a badge.
function useNavIndicators(): NavIndicators {
  const { data: profile } = useUserProfile();
  // The one unlock rule, shared with the route arbiter.
  const navUnlocked = useNavUnlocked();
  const placement = useRouteDotPlacement();
  const routeNav = placement?.slot.startsWith('nav:') ? (placement.slot.slice('nav:'.length) as RouteNav) : null;
  const settingsDot = placement?.slot === 'control:settings';
  // Numeric Train badge: the server-summed pending count of all modes (D-13); it replaces
  // the Train nav-level route dot (see NavIndicator). Gated off for guests and locked-nav
  // accounts. The server already applies the scheduled-day gating per mode, so the client
  // does no schedule-mask/timezone math; undefined data (pending/errored) fails closed.
  const trainProgressQuery = useTrainProgress({ enabled: navUnlocked && profile != null && !profile.is_guest });
  const trainPendingCount = trainProgressQuery.data?.pending_count ?? 0;
  const trainBadgeLabel =
    trainPendingCount > 0
      ? (trainPendingCount > NAV_BADGE_MAX_DISPLAY ? `${NAV_BADGE_MAX_DISPLAY}+` : String(trainPendingCount))
      : null;
  // Phase 282 D-30: once one mode is done the day counts for the streak; the count stays and
  // the badge turns grey. Undefined data fails closed to red (the pre-D-30 look).
  const trainDayComplete = trainProgressQuery.data?.day_complete ?? false;
  return { navUnlocked, routeNav, settingsDot, trainBadgeLabel, trainDayComplete };
}

function TrainBadge({ label, mobile, dayComplete }: { label: string; mobile: boolean; dayComplete: boolean }) {
  const tone = dayComplete ? TRAIN_NAV_BADGE_DONE_CLASS : TRAIN_NAV_BADGE_DUE_CLASS;
  const state = dayComplete ? 'done' : 'due';
  if (mobile) {
    return (
      <span
        // `leading-none` + `text-xs` for the same centering/fit reason as
        // the desktop badge below.
        className={`absolute top-1.5 right-[30%] flex h-4 min-w-4 items-center justify-center rounded-full px-1 pt-0.5 text-xs leading-none font-semibold ${tone}`}
        data-testid="train-notification-badge-mobile"
        data-state={state}
      >
        {label}
      </span>
    );
  }
  return (
    <span
      // The desktop `<header>` is overflow-hidden, so `top-0` keeps the badge
      // inside its box (a negative top offset would be clipped). Mobile's
      // badge (above) sits inside a differently-shaped column item with no
      // clipping ancestor.
      // `leading-none` is required for the digit to sit centered: the default
      // line-height overflowed the 14px circle, so the glyph rode high.
      // Collapsing the line box to the font size lets `items-center` actually
      // centre it. `text-xs` is a deliberate exception to the text-sm floor —
      // the digit has to fit a 14px counter badge.
      // `pt-0.5` is an optical nudge: digits sit above the em box's vertical
      // middle (the descender space is unused), so exact box-centering still
      // reads high.
      className={`absolute top-0 -right-1 flex h-3.5 min-w-3.5 items-center justify-center rounded-full px-0.5 pt-0.5 text-xs leading-none font-semibold ${tone}`}
      data-testid="train-notification-badge"
      data-state={state}
    >
      {label}
    </span>
  );
}

// The dot or badge a nav item carries, if any. `mobile` picks the bottom-bar
// geometry and the `-mobile` testid suffix. The Train waiting-count badge
// replaces the Train nav-level route dot (D-17); a route dot on any other nav
// item shows alongside it.
function NavIndicator({ to, ind, mobile }: { to: string; ind: NavIndicators; mobile: boolean }) {
  const suffix = mobile ? '-mobile' : '';
  if (to === '/train' && ind.trainBadgeLabel != null) {
    return <TrainBadge label={ind.trainBadgeLabel} mobile={mobile} dayComplete={ind.trainDayComplete} />;
  }
  if (ind.routeNav !== to) return null;
  return <RouteDot testid={`${to.slice(1)}-notification-dot${suffix}`} variant={mobile ? 'mobile-nav' : 'corner'} />;
}

// ─── Nav header (desktop) ─────────────────────────────────────────────────────

// Exported so App.test.tsx can render each nav surface directly —
// a full <App /> render owns its own BrowserRouter/AuthProvider/QueryClientProvider,
// which makes route control and hook mocking impractical from the outside.
export function NavHeader() {
  const location = useLocation();
  const { logout } = useAuth();
  const { data: profile } = useUserProfile();
  const ind = useNavIndicators();
  const { navUnlocked } = ind;
  // Admin and Activity tabs appended (rightmost, after Feedback) for superusers, absent otherwise.
  const superuserItems: readonly NavItem[] = profile?.is_superuser ? [ADMIN_NAV_ITEM, ACTIVITY_NAV_ITEM] : [];
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const openFeedback = (): void => {
    setFeedbackOpen(true);
    trackFeedbackOpen();
  };

  const renderNavLink = ({ to, label, Icon }: NavItem): ReactNode => {
    const locked = isNavLocked(to, navUnlocked);
    return (
      <LockedNavTooltip key={to} locked={locked}>
        <Link
          to={to}
          data-testid={`nav-${to.slice(1)}`}
          aria-disabled={locked || undefined}
          onClick={locked ? (e) => e.preventDefault() : undefined}
          className={cn(
            'relative flex items-center gap-1.5 px-3 text-sm transition-colors',
            locked && 'opacity-40 cursor-not-allowed',
            isNavActive(to, location.pathname)
              ? 'font-medium bg-tint/10 text-foreground'
              : 'text-muted-foreground hover:text-foreground'
          )}
        >
          <Icon className="h-4 w-4" aria-hidden="true" />
          {label}
          <NavIndicator to={to} ind={ind} mobile={false} />
        </Link>
      </LockedNavTooltip>
    );
  };

  return (
    <header
      className="hidden lg:block bg-nav border-b border-border px-6 overflow-hidden"
      data-testid="nav-header"
    >
      <div className="mx-auto flex max-w-7xl items-stretch justify-between">
        <div className="flex items-center">
          <Link to="/openings" className="flex items-center gap-1 mr-3" data-testid="nav-home">
            <img src={logoUrl} alt="" className="my-1 h-8 w-8" aria-hidden="true" />
            <span className="text-lg tracking-tight text-foreground font-brand">FlawChess</span>
          </Link>
          <nav aria-label="Main navigation" className="nav-caps flex items-stretch h-full">
            {NAV_ITEMS.map(renderNavLink)}
            <button
              type="button"
              onClick={openFeedback}
              data-testid="btn-nav-feedback"
              className="relative flex cursor-pointer items-center gap-1.5 px-3 text-sm text-muted-foreground transition-colors hover:text-foreground"
            >
              <MessageSquare className="h-4 w-4" aria-hidden="true" />
              {FEEDBACK_LABEL}
            </button>
            {superuserItems.map(renderNavLink)}
          </nav>
        </div>
        <div className="flex items-center gap-2">
          {profile?.is_guest && (
            <Badge
              className="bg-amber-500/15 text-warning-ink border-amber-500/30 text-xs"
              data-testid="nav-guest-badge"
              aria-label="Guest session"
            >
              <DoorOpen className="h-3 w-3 mr-1" />
              Guest
            </Badge>
          )}
          {profile?.impersonation && (
            <ImpersonationPill impersonation={profile.impersonation} />
          )}
          {/* Icon-only cogwheel, deliberately NOT in NAV_ITEMS (it is a utility,
              not main navigation). Opens a modal, never navigates. */}
          <SettingsDialogButton testId="nav-settings" showRouteDot={ind.settingsDot} />
          <Button variant="ghost" size="sm" onClick={logout} data-testid="nav-logout">
            Logout
          </Button>
        </div>
      </div>
      <FeedbackModal open={feedbackOpen} onOpenChange={setFeedbackOpen} />
    </header>
  );
}

// ─── Mobile header ────────────────────────────────────────────────────────────

export function MobileHeader() {
  const location = useLocation();
  const { data: profile } = useUserProfile();
  const pageTitle = Object.entries(ROUTE_TITLES).find(
    ([path]) => location.pathname.startsWith(path),
  )?.[1] ?? '';

  return (
    <header
      data-testid="mobile-header"
      className="block lg:hidden short:hidden pt-safe flex items-center justify-between px-4 py-1 bg-nav border-b border-border overflow-hidden"
    >
      <Link
        to="/openings"
        data-testid="nav-home-mobile"
        className="flex items-center gap-1.5 text-xl tracking-tight text-foreground font-brand"
      >
        <img src={logoUrl} alt="" className="my-1 h-8 w-8" aria-hidden="true" />
        FlawChess
      </Link>
      <div className="flex items-center gap-2 min-w-0">
        {profile?.impersonation && (
          <ImpersonationPill
            impersonation={profile.impersonation}
            emailMaxWidthClass="max-w-[8rem]"
          />
        )}
        {/* Settings shortcut next to the page title (the More drawer row stays too). */}
        <SettingsSheetButton testId="btn-mobile-header-settings" className="h-8 w-8 text-muted-foreground" />
        <span
          data-testid="mobile-header-page-title"
          className="text-sm text-muted-foreground"
        >
          {pageTitle}
        </span>
      </div>
    </header>
  );
}

// The pages without the phone header (owner decisions: Library and Endgames 2026-11-25,
// Train and the Bots list 2026-11-26): the bottom bar already names the section and the
// More drawer holds Settings. The bot game and the Train drills hide the whole top bar
// anyway (`playActive`).
const HEADERLESS_ROUTES = ['/library', '/endgames', '/train', '/bots'] as const;

/**
 * Top of the phone frame: the phone header, or on the header-less pages only the notch inset.
 * An impersonating superuser keeps the pill there, in a slim row of its own, so the session
 * stays visible and one tap ends it.
 */
export function MobileTopBar() {
  const location = useLocation();
  const { data: profile } = useUserProfile();
  if (!HEADERLESS_ROUTES.some((route) => location.pathname.startsWith(route))) {
    return <MobileHeader />;
  }
  return (
    <div className="pt-safe lg:hidden" data-testid="mobile-headerless-top">
      {profile?.impersonation && (
        <div className="flex justify-end px-4 pt-2">
          <ImpersonationPill impersonation={profile.impersonation} />
        </div>
      )}
    </div>
  );
}

// ─── Mobile bottom bar ────────────────────────────────────────────────────────

// Shared by both MobileBottomBar branches (main nav / board controls) so the
// fixed positioning, breakpoint, and border/background stay byte-identical.
const MOBILE_BOTTOM_BAR_BASE_CLASSES =
  'fixed bottom-0 inset-x-0 flex z-40 bg-nav border-t border-border pb-safe';
// The phone frame's bottom tab bar: everything below lg (phones, foldables and tablets in
// either orientation, all held in the hand). The desktop nav header takes over from lg.
const MOBILE_BOTTOM_BAR_CLASSES = `${MOBILE_BOTTOM_BAR_BASE_CLASSES} lg:hidden`;
/**
 * The board-controls bar shows at every width while a payload is published: the
 * publishers decide when it applies (the Train reveals publish in their stacked
 * layout, which also covers portrait tablets and unfolded foldables, and in the landscape band
 * from 500px tall; the bot game
 * publishes below lg). Bug fix: it used to hide from `sm`
 * up, which left a 640-799px bot game without Resign and the stacked Train reveal
 * with a cramped in-flow bar under the board (Galaxy Z Fold8 inner screen, portrait).
 */
const MOBILE_BOARD_CONTROLS_BAR_CLASSES = MOBILE_BOTTOM_BAR_BASE_CLASSES;

/**
 * A payload may omit `onReset` (the bot game has no Reset action), but
 * BoardControls and TrainRevealActionBar need a callback, so fall back to a
 * no-op.
 */
function resolveBoardControlsReset(onReset: (() => void) | undefined): () => void {
  return onReset ?? (() => {});
}

/**
 * The four bars a published payload can select, in precedence order: the Train rules
 * stepper's Back and Next (`rulesStep` present), the Train reveal's (`onNext` present),
 * the bot game's four-action bar (`onResign` present), else the shared `BoardControls` row.
 * Extracted from `MobileBottomBar` so the component stays shallow.
 */
function renderBoardControlsBar(boardControls: MobileBoardControls): ReactElement {
  if (boardControls.rulesStep != null) {
    return (
      <TrainRulesActionBar
        step={boardControls.rulesStep}
        onBack={boardControls.onBack}
        onNext={boardControls.onForward}
      />
    );
  }
  if (boardControls.onNext != null) {
    return (
      <TrainRevealActionBar
        onRewind={resolveBoardControlsReset(boardControls.onReset)}
        onBack={boardControls.onBack}
        onForward={boardControls.onForward}
        canRewind={boardControls.canReset ?? boardControls.canGoBack}
        canGoBack={boardControls.canGoBack}
        canGoForward={boardControls.canGoForward}
        analyzeTo={boardControls.analyzeTo ?? null}
        onAnalyzeClick={boardControls.onAnalyzeClick ?? (() => {})}
        onNext={boardControls.onNext}
        // The tour's Analyze step spotlights the Analyze button alone.
        spotlightAnalyze={boardControls.spotlightAnalyze === true}
        // The stepping step spotlights Back and Forward (with the move list).
        spotlightStepping={boardControls.spotlightStepping === true}
        className="flex-1"
      />
    );
  }
  if (boardControls.onResign != null) {
    // A payload carrying a resign action is the bot game's: swap in its
    // four-action bar instead of the shared BoardControls row.
    return (
      <BotGameMobileBar
        onResign={boardControls.onResign}
        onBack={boardControls.onBack}
        onForward={boardControls.onForward}
        onFlip={boardControls.onFlip}
        onLeave={boardControls.onLeave ?? (() => {})}
        leaveLabel={boardControls.leaveLabel}
        canGoBack={boardControls.canGoBack}
        canGoForward={boardControls.canGoForward}
      />
    );
  }
  return (
    <BoardControls
      onBack={boardControls.onBack}
      onForward={boardControls.onForward}
      onReset={resolveBoardControlsReset(boardControls.onReset)}
      onFlip={boardControls.onFlip}
      canGoBack={boardControls.canGoBack}
      canGoForward={boardControls.canGoForward}
      canReset={boardControls.canReset}
      flat
      // The bar root is a flex row, so without a width the controls shrink-wrap
      // and hug the left edge; flex-1 spreads them across the bar like the
      // analysis footer (whose wrapper is a plain block div).
      className="flex-1"
    />
  );
}

export function MobileBottomBar({ onMoreClick }: { onMoreClick: () => void }) {
  // A Train puzzle in free-move mode takes over the bar the
  // way the /analysis route takes over the whole mobile shell — while a
  // payload is published, board controls replace the main nav buttons.
  const boardControls = useMobileBoardControls();
  const location = useLocation();
  const ind = useNavIndicators();
  const { navUnlocked } = ind;

  if (boardControls != null) {
    return (
      <div
        data-testid="mobile-board-controls-bar"
        className={cn(MOBILE_BOARD_CONTROLS_BAR_CLASSES, 'items-center px-2 py-2')}
      >
        {renderBoardControlsBar(boardControls)}
      </div>
    );
  }

  return (
    <nav
      aria-label="Mobile navigation"
      data-testid="mobile-bottom-bar"
      className={MOBILE_BOTTOM_BAR_CLASSES}
    >
      {BOTTOM_NAV_ITEMS.map(({ to, label, Icon }) => {
        const locked = isNavLocked(to, navUnlocked);
        return (
        <LockedNavTooltip key={to} locked={locked}>
          <Link
            to={to}
            data-testid={`mobile-nav-${to.slice(1)}`}
            aria-disabled={locked || undefined}
            onClick={locked ? (e) => e.preventDefault() : undefined}
            className={cn(
              'relative flex flex-1 flex-col items-center gap-1 py-2',
              locked && 'opacity-40 cursor-not-allowed',
              isNavActive(to, location.pathname) ? 'text-primary' : 'text-muted-foreground',
            )}
          >
            <Icon className="h-5 w-5" aria-hidden="true" />
            <span className="text-xs">{label}</span>
            <NavIndicator to={to} ind={ind} mobile />
          </Link>
        </LockedNavTooltip>
        );
      })}
      <button
        onClick={() => {
          onMoreClick();
          trackFeature('panel-open', { target: 'more-drawer' });
        }}
        data-testid="mobile-nav-more"
        aria-label="More navigation options"
        className="relative flex flex-1 flex-col items-center gap-1 py-2 text-muted-foreground"
      >
        <MenuIcon className="h-5 w-5" aria-hidden="true" />
        <span className="text-xs">More</span>
        {ind.settingsDot && <RouteDot testid="settings-notification-dot-mobile" variant="mobile-nav" />}
      </button>
    </nav>
  );
}

// ─── Mobile more drawer ───────────────────────────────────────────────────────

/**
 * Report a More-drawer nav tap. navDestinationOf returns null for the
 * superuser-only /admin and /activity items, so they are never named in
 * analytics. Called from onClick, never via data-umami-event on a Link.
 */
function trackMoreDrawerNav(to: string): void {
  const target = navDestinationOf(to);
  if (target !== null) trackFeature('nav-click', { target, value: 'more-drawer' });
}

export function MobileMoreDrawer({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const location = useLocation();
  const { logout } = useAuth();
  const { data: profile } = useUserProfile();
  // Lock, route dot and Train badge come from the same hook as the header and the
  // bottom bar, so the drawer can never disagree with them.
  const { navUnlocked, routeNav, settingsDot, trainBadgeLabel } = useNavIndicators();
  // Admin entry surfaced in the More drawer (not the bottom bar) for superusers, after Feedback.
  const superuserItems: readonly NavItem[] = profile?.is_superuser ? [ADMIN_NAV_ITEM, ACTIVITY_NAV_ITEM] : [];
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  // Opens the feedback modal in place of this drawer, as Settings does below.
  const openFeedback = (): void => {
    onOpenChange(false);
    setFeedbackOpen(true);
    trackFeedbackOpen();
  };

  const renderDrawerLink = ({ to, label, Icon }: NavItem): ReactNode => {
    const locked = isNavLocked(to, navUnlocked);
    return (
      <LockedNavTooltip key={to} locked={locked}>
        <DrawerClose asChild>
          <Link
            to={to}
            data-testid={`drawer-nav-${to.slice(1)}`}
            aria-disabled={locked || undefined}
            onClick={locked ? (e) => e.preventDefault() : () => trackMoreDrawerNav(to)}
            className={cn(
              'relative flex items-center gap-2 rounded-md px-3 py-2 text-base',
              locked && 'opacity-40 cursor-not-allowed',
              isNavActive(to, location.pathname) ? 'text-primary font-medium' : 'text-foreground',
            )}
          >
            <Icon className="h-4 w-4" aria-hidden="true" />
            {label}
            {routeNav === to && !(to === '/train' && trainBadgeLabel != null) && (
              <RouteDot testid={`${to.slice(1)}-notification-dot-drawer`} variant="corner" />
            )}
          </Link>
        </DrawerClose>
      </LockedNavTooltip>
    );
  };
  const openSettings = (): void => {
    onOpenChange(false);
    setSettingsOpen(true);
    // The drawer opens SettingsSheet directly, not through SettingsSheetButton.
    trackFeature('panel-open', { target: 'settings' });
  };

  return (
    <>
      <Drawer open={open} onOpenChange={onOpenChange} direction="bottom">
        <DrawerContent data-testid="mobile-more-drawer">
          <DrawerHeader>
            <DrawerTitle className="text-sm font-medium text-foreground">
              {profile?.is_guest ? 'Guest session' : (profile?.email ?? 'Account')}
            </DrawerTitle>
          </DrawerHeader>
          {/* Nav grid (2 columns, 4 in landscape so sideways phones fit it in 2 rows) that
              scrolls on its own, with Settings/Logout pinned in a footer below it. The
              old single column had no overflow handling, so under DrawerContent's
              max-h-[80vh] the tail rows (Logout first) were drawn off-screen on phone
              and foldable landscape. */}
          <div className="min-h-0 flex-1 overflow-y-auto px-4">
            <nav className="grid grid-cols-2 gap-1 landscape:grid-cols-4">
              {NAV_ITEMS.map(renderDrawerLink)}
              <button
                type="button"
                onClick={openFeedback}
                data-testid="btn-drawer-feedback"
                className="flex items-center gap-2 rounded-md px-3 py-2 text-base text-foreground"
              >
                <MessageSquare className="h-4 w-4" aria-hidden="true" />
                {FEEDBACK_LABEL}
              </button>
              {superuserItems.map(renderDrawerLink)}
            </nav>
          </div>
          <div className="mx-4 mt-2 flex shrink-0 items-center justify-between gap-1 border-t border-border pt-2 pb-[max(1rem,env(safe-area-inset-bottom))]">
            {/* testid deliberately NOT drawer-nav-* (that prefix is collected by
                the exact-order nav tests and Settings is not in NAV_ITEMS). */}
            {/* Opens the settings sheet in place of this drawer, never navigates (a
                /settings page lost the puzzle or game the user came from). */}
            <button
              type="button"
              onClick={openSettings}
              data-testid="drawer-settings"
              className="relative flex items-center gap-2 rounded-md px-3 py-2 text-base text-foreground"
            >
              <SettingsIcon className="h-4 w-4" aria-hidden="true" />
              Settings
              {settingsDot && <RouteDot testid="settings-notification-dot-drawer" variant="corner" />}
            </button>
            <DrawerClose asChild>
              <button
                onClick={logout}
                data-testid="drawer-logout"
                className="flex items-center gap-2 rounded-md px-3 py-2 text-base text-destructive"
              >
                <LogOutIcon className="h-4 w-4" aria-hidden="true" />
                Logout
              </button>
            </DrawerClose>
          </div>
        </DrawerContent>
      </Drawer>
      <SettingsSheet open={settingsOpen} onOpenChange={setSettingsOpen} />
      <FeedbackModal open={feedbackOpen} onOpenChange={setFeedbackOpen} />
    </>
  );
}

// ─── Layout (protected pages) ─────────────────────────────────────────────────

function umamiAccountTypeOf(profile: UserProfile | undefined): UmamiAccountType | null {
  if (profile == null || profile.impersonation != null) return null;
  return profile.is_guest ? 'guest' : 'registered';
}

function ProtectedLayout() {
  const { token, refreshAuthToken } = useAuth();
  const { data: profile } = useUserProfile();
  const location = useLocation();
  const [moreOpen, setMoreOpen] = useState(false);
  const isOpeningsRoute = location.pathname.startsWith('/openings');
  // The analysis page takes over the mobile shell (below lg: no header, and a board-controls
  // footer owned by the page), so it gets a full-height flex chain on mobile and the
  // standard mobile header / bottom nav are suppressed. Desktop (sm+) is unaffected.
  const isAnalysisRoute = location.pathname.startsWith('/analysis');
  // A mounted immersive board screen (bot game, Train solve loop) suppresses
  // the mobile header (NavHeader is desktop-only and unaffected) — the board
  // needs the vertical space on small screens. Set by BotsGame and
  // TrainSolveScreen via useMarkPlayActive().
  const playActive = usePlayActive();
  // The desktop nav header only shows from lg, where its labelled items fit; below it the
  // phone frame (phone header + bottom tab bar) applies at any orientation. A Train drill in
  // the side layout (a foldable, tablet or phone in landscape) also drops the bottom tab bar;
  // the drill shows its own settings cog, as phones do with their header suppressed during
  // play. Its solutions publish their controls to the bar, which shows then.
  // Bug fix (owner, 2026-11-26): where the solutions use the bar (`useIsTrainBandBar`, 450px
  // tall and up below lg) the drills keep its height free anyway (BAND_BAR_BOARD_GUTTER_PX),
  // so the tab bar stays during the drill instead of leaving that strip empty. Only phones
  // held sideways drop it, where the board needs the height.
  const isTrainSideLayout = useIsTrainSideLayout();
  const isTrainBandBar = useIsTrainBandBar();
  const boardControlsActive = useMobileBoardControls() != null;
  const hideBottomBar =
    playActive &&
    isTrainSideLayout &&
    !isTrainBandBar &&
    !boardControlsActive &&
    location.pathname.startsWith('/train');
  const refreshedRef = useRef(false);

  // The standalone launch's active route push to /train. The manifest
  // start_url is '/', so a qualifying standalone launch (iOS install intent
  // recorded, no push subscription on this device yet) never lands on Train by
  // itself — see useReminderResurface.ts for the fail-safe decision and the
  // once-per-mount navigate guard.
  //
  // Runs on every protected route for every account, so gate it off for guests
  // (and while `profile` is unresolved): guests have no reminder slot or push
  // subscription, so neither hook has anything to do.
  useReminderResurfaceRedirect({ enabled: profile != null && !profile.is_guest });
  // A device whose push_subscriptions row was pruned re-registers itself on the
  // next app load, with no user gesture.
  useDevicePushResync({ enabled: profile != null && !profile.is_guest });
  // Finished bot games that could not be stored when they ended. Guests play them too.
  useSendFinishedGames(profile?.email ?? null, location.pathname);

  // Identify the Umami session with users.id (JWT sub) plus the guest/registered
  // tag. Skipped while impersonating, via two guards: the JWT is_impersonation
  // claim (distinctIdFromToken returns null) and profile.impersonation
  // (umamiAccountTypeOf returns null), so the admin's browser is never
  // attributed to the target. Admins identify normally and are excluded at
  // analysis time.
  const umamiAccountType = umamiAccountTypeOf(profile);
  const umamiDistinctId = distinctIdFromToken(token);
  useEffect(() => {
    if (umamiDistinctId !== null && umamiAccountType !== null) {
      identifyUser(umamiDistinctId, umamiAccountType);
    }
  }, [umamiDistinctId, umamiAccountType]);

  // Show deferred toast from OAuth callback — checked here because ProtectedLayout
  // is the stable destination after the redirect chain (callback → / → /openings).
  useEffect(() => {
    const msg = sessionStorage.getItem('pending_toast');
    if (msg) {
      sessionStorage.removeItem('pending_toast');
      toast.success(msg);
    }
  }, []);

  // One-time sweep of the per-device dot keys retired by the server-side feature
  // route (D-04). Stale client state cleanup, not a tracking event (same precedent
  // as the bookmark-key sweep in Openings.tsx).
  useEffect(() => {
    removeRetiredDotKeys();
  }, []);

  // Capture the desktop→phone QR handoff marker as early as
  // possible on first load — ProtectedLayout is the stable mount point that
  // sees the raw URL on arrival, before Google's redirect chain strips the
  // query string.
  useEffect(() => {
    captureHandoffMarker(window.location.search);
  }, []);

  // Refresh guest JWT on each visit, resetting the 30-day expiry.
  // Uses refreshAuthToken (not loginWithToken) to avoid clearing the query cache
  // on the same user — otherwise useUserProfile refetches mid-keystroke on the
  // Import page and the focused username input loses focus after the first char.
  useEffect(() => {
    if (profile?.is_guest && !refreshedRef.current) {
      refreshedRef.current = true;
      apiClient.post<{ access_token: string }>('/auth/guest/refresh')
        .then((res) => refreshAuthToken(res.data.access_token))
        .catch(() => { /* token still valid, refresh is best-effort */ });
    }
  }, [profile?.is_guest, refreshAuthToken]);

  // Remember where a signed-out visitor was heading (and
  // forget it once they are signed in), so HomePage can return them there.
  useReturnToTracking(token, location.pathname + location.search);

  // Remember the section in use, so HomePage can land a returning registered
  // account there instead of always on the games library.
  useEffect(() => {
    if (token !== null) rememberLastSection(location.pathname);
  }, [token, location.pathname]);

  if (!token) {
    // Send signed-out visitors (e.g. from a newsletter link to /train) to the
    // home page, which offers guest start and sign-up, rather than a bare
    // /login form with no guest option and no way back.
    return <Navigate to="/" replace />;
  }
  if (isAnalysisRoute) {
    return (
      <>
        {/* The shell is LOCKED (h-[100dvh]) below md: the phone tab-takeover UI
            (Analysis renders it below MOBILE_BREAKPOINT_PX = 768px) relies on it to
            fill the space above the in-flow board-controls footer.
            Two variants UNLOCK it: `md:` (the two-column layout, which sizes its
            board and right panel to the height left on screen itself, so it fits
            without scrolling unless the board hits its floor) and
            `short:landscape:` (<560px tall and wider than high, e.g. a phone held
            sideways; a small phone in portrait, iPhone SE in Safari at 375x553,
            must keep the lock or its tab panel collapses to its padding).
            The `md:` bound MUST track MOBILE_BREAKPOINT_PX in Analysis.tsx.
            Applied at this shell level only — the min-h-0 chain further down does
            not repeat it. Phase 267 removed the 3-column desktop grid and its
            desk3col/deskshort variants. */}
        <div className="flex flex-col h-[100dvh] md:h-auto md:block short:landscape:h-auto short:landscape:block">
          <NavHeader />
          <main className="app-page flex-1 min-h-0 flex flex-col md:block md:flex-none short:landscape:block short:landscape:flex-none">
            <Outlet />
          </main>
        </div>
        <InstallPromptBanner />
        {/* The milestone ask's modal opens on every viewport. Renders nothing while closed.
            Feedback itself is a nav item (NavHeader, MobileMoreDrawer) since Phase 267's UAT
            dropped the floating button. */}
        <FeedbackAskModalHost />
      </>
    );
  }

  return (
    <>
      <FeatureRouteRecorder />
      <NavHeader />
      {!isOpeningsRoute && !playActive && <MobileTopBar />}
      {/* The fixed board-controls bar can show from `sm` up too, so the page keeps its
          bottom padding while one is published. */}
      {/* app-page: hook for the Classic theme's page picture (index.css). */}
      <main className={cn('app-page', !hideBottomBar && 'pb-16', !hideBottomBar && !boardControlsActive && 'lg:pb-0')}>
        <Outlet />
      </main>
      {!hideBottomBar && <MobileBottomBar onMoreClick={() => setMoreOpen(true)} />}
      <MobileMoreDrawer open={moreOpen} onOpenChange={setMoreOpen} />
      <InstallPromptBanner />
      {/* The milestone ask's modal must not be gated on `playActive`
          (it opens from a bubble, never during play) and renders nothing while
          closed. */}
      <FeedbackAskModalHost />
    </>
  );
}

// ─── Import-required route guard ──────────────────────────────────────────────

/**
 * Locks non-Import pages until the user has imported games AND import phase 1
 * (Tier 1) is complete — the same gate as the nav links. This keeps a fresh zero-game account out (no games) and an
 * in-progress import out (tier1=false), and re-locks after deleting all games.
 * The isLoading guard prevents a redirect flash while the first fetches resolve.
 */
function ImportRequiredRoute({ children }: { children: React.ReactNode }) {
  const { data: profile, isLoading: profileLoading } = useUserProfile();
  const { tier1, isLoading: readinessLoading } = useReadiness();
  const isLoading = profileLoading || readinessLoading;
  const hasGames = profile != null && profile.chess_com_game_count + profile.lichess_game_count > 0;
  const shouldRedirect = !isLoading && profile != null && !(hasGames && tier1);

  useEffect(() => {
    if (shouldRedirect) {
      toast.info(IMPORT_REQUIRED_MESSAGE);
    }
  }, [shouldRedirect]);

  if (isLoading) {
    return <div className="p-6 text-muted-foreground" data-testid="import-required-loading">Loading...</div>;
  }
  if (shouldRedirect) {
    return <Navigate to="/library/import" replace />;
  }
  return <>{children}</>;
}

// ─── Superuser route guard ────────────────────────────────────────────────────

/**
 * Redirects non-superusers to /openings. Profile query loading flicker
 * falls through to an explicit loading state so we do not briefly show /admin
 * to someone whose profile has not resolved yet.
 */
function SuperuserRoute({ children }: { children: React.ReactNode }) {
  const { data: profile, isLoading } = useUserProfile();
  if (isLoading) {
    return <div className="p-6 text-muted-foreground" data-testid="superuser-route-loading">Loading...</div>;
  }
  if (!profile?.is_superuser) {
    return <Navigate to="/openings" replace />;
  }
  return <>{children}</>;
}

// ─── Analysis route wrapper ───────────────────────────────────────────────────

/**
 * Thin wrapper that reads the `?line=` search param and keys AnalysisPage by it,
 * so a second navigation to /analysis?line=Y remounts the page and re-seeds the
 * free-play main line from the new param.
 *
 * useSearchParams is not in scope at the <Routes> site, so a scoped wrapper
 * keeps the param-driven re-render off all other routes.
 *
 * Not wrapped in ImportRequiredRoute — free-play is valid for zero-game users.
 * Not wrapped in SuperuserRoute.
 */
function AnalysisRoute() {
  const [params] = useSearchParams();
  return (
    <Suspense
      fallback={
        <div
          className="p-6 text-sm text-muted-foreground"
          data-testid="analysis-loading"
        >
          Loading analysis board…
        </div>
      }
    >
      <AnalysisPage key={params.get('line') ?? 'start'} />
    </Suspense>
  );
}

// ─── Router ───────────────────────────────────────────────────────────────────

function AppRoutes() {
  const [activeJobIds, setActiveJobIds] = useState<string[]>([]);
  const [completedJobIds, setCompletedJobIds] = useState<Set<string>>(new Set());
  const queryClient = useQueryClient();
  const { token } = useAuth();

  // Submit the stored first touch once the visitor has an account.
  useFirstTouchSync(token);

  // Restore active jobs from server on mount (and after re-login when token changes)
  const hasRestoredRef = useRef(false);
  // Track which token restoration has been performed for — reset guard on re-login
  const restoredForTokenRef = useRef<string | null>(null);

  // eslint-disable-next-line react-hooks/refs -- intentional: reset restoration guard on token change
  if (restoredForTokenRef.current !== token) {
    restoredForTokenRef.current = token; // eslint-disable-line react-hooks/refs
    hasRestoredRef.current = false; // eslint-disable-line react-hooks/refs
    // An admin who impersonates swaps their token — their in-flight job
    // ids belong to the admin, not the target. Drop them so we do not poll 404s.
    setActiveJobIds([]);
    setCompletedJobIds(new Set());
  }

  const activeJobsQuery = useActiveJobs(!!token);
  useEffect(() => {
    if (hasRestoredRef.current) return;
    if (!activeJobsQuery.data) return;
    hasRestoredRef.current = true;
    const serverJobIds = activeJobsQuery.data.map((j) => j.job_id);
    setActiveJobIds((ids) => {
      const existing = new Set(ids);
      const newIds = serverJobIds.filter((id) => !existing.has(id));
      if (newIds.length === 0) return ids;
      return [...ids, ...newIds];
    });
  }, [activeJobsQuery.data]);

  const handleImportStarted = useCallback((jobId: string) => {
    setActiveJobIds((ids) => [...ids, jobId]);
  }, []);

  // Called when a job finishes (completed or failed) — invalidate queries but keep in list
  const handleJobDone = useCallback((jobId: string) => {
    setCompletedJobIds((prev) => {
      if (prev.has(jobId)) return prev;
      const next = new Set(prev);
      next.add(jobId);
      return next;
    });
    queryClient.invalidateQueries({ queryKey: ['games'] });
    queryClient.invalidateQueries({ queryKey: ['gameCount'] });
    queryClient.invalidateQueries({ queryKey: ['userProfile'] });
    // The Library tab queries use 5-minute staleTime with refetchOnWindowFocus
    // disabled, so without invalidation newly imported games only appeared after
    // a hard page reload.
    queryClient.invalidateQueries({ queryKey: ['library-games'] });
    queryClient.invalidateQueries({ queryKey: ['library-game'] });
    queryClient.invalidateQueries({ queryKey: ['library-flaws'] });
    queryClient.invalidateQueries({ queryKey: ['library-flaw-stats'] });
    // The percentile background tasks (Stage A on
    // import-complete, Stage B on eval-drain) write to user_benchmark_percentiles
    // asynchronously after the job completes. Without invalidating endgameOverview
    // here, the 30s queryClient staleTime serves the stale pre-import response and
    // percentile badges only appear on /endgames after a hard refresh. Partial-match
    // on ['endgameOverview'] invalidates every cached (params, window) variant.
    queryClient.invalidateQueries({ queryKey: ['endgameOverview'] });
    // Stage A/B write the opening rows asynchronously too: refresh the Openings Stats
    // 'Out of the opening' section (its own key, not overloaded onto endgameOverview).
    queryClient.invalidateQueries({ queryKey: ['outOfOpeningStats'] });
    // Refetch the endgame insights report so a user whose first report does not
    // exist yet (cache null) re-arms the one-time auto-generate after the import.
    // An existing report is never replaced by an import: the server keeps
    // serving it until the user clicks "Update Insights".
    queryClient.invalidateQueries({ queryKey: ['endgame-insights'] });
  }, [queryClient]);

  // Called when user dismisses a completed progress bar
  const handleJobDismissed = useCallback((jobId: string) => {
    setActiveJobIds((ids) => ids.filter((id) => id !== jobId));
    setCompletedJobIds((prev) => {
      const next = new Set(prev);
      next.delete(jobId);
      return next;
    });
  }, []);

  // Only watch jobs that haven't completed yet
  const watchableJobIds = activeJobIds.filter((id) => !completedJobIds.has(id));

  return (
    <>
      <Routes>
        {/* Public routes */}
        <Route path="/" element={<HomePage />} />
        <Route path="/privacy" element={<PrivacyPage />} />
        <Route path="/login" element={<AuthPage />} />
        {/* Self-serve password reset — public, a user is by definition logged
            out (or resetting from a second device). */}
        <Route path="/auth/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/auth/reset-password" element={<ResetPasswordPage />} />
        {/* Google OAuth callback — reads token from URL fragment */}
        <Route path="/auth/callback" element={<OAuthCallbackPage />} />
        {/* Protected layout wraps all authenticated pages */}
        <Route element={<ProtectedLayout />}>
          <Route path="/library/*" element={<LibraryPage onImportStarted={handleImportStarted} activeJobIds={activeJobIds} onJobDismissed={handleJobDismissed} />} />
          <Route path="/import" element={<Navigate to="/library/import" replace />} />
          <Route path="/overview" element={<Navigate to="/library/stats" replace />} />
          <Route path="/rating" element={<Navigate to="/library/stats" replace />} />
          <Route path="/global-stats" element={<Navigate to="/library/stats" replace />} />
          <Route path="/welcome" element={<WelcomePage />} />
          <Route path="/openings/*" element={<ImportRequiredRoute><OpeningsPage /></ImportRequiredRoute>} />
          <Route path="/endgames/*" element={<ImportRequiredRoute><EndgamesPage /></ImportRequiredRoute>} />
          {/* Every account, guest or registered, may open Train with zero games —
              composition already serves red herrings and similarly rated players'
              blunders with no game input of the user's own, so there is nothing behind this route that
              requires an import. In IMPORT_EXEMPT_ROUTES; no ImportRequiredRoute
              wrapper. */}
          <Route
            path="/train/*"
            element={
              <Suspense
                fallback={
                  <div className="p-6 text-sm text-muted-foreground" data-testid="train-loading">
                    Loading…
                  </div>
                }
              >
                <TrainPage />
              </Suspense>
            }
          />
          <Route path="/admin" element={<SuperuserRoute><AdminPage /></SuperuserRoute>} />
          {/* Hosted Activity Pulse dashboard. Lazy-loaded (it attaches a ~30 KB
              stylesheet + two chart scripts), gated like /admin by
              SuperuserRoute — the hard gate lives on the data endpoint, this is
              defense-in-depth against briefly rendering the route shell before
              the profile query resolves. */}
          <Route
            path="/activity"
            element={
              <SuperuserRoute>
                <Suspense
                  fallback={
                    <div className="p-6 text-sm text-muted-foreground" data-testid="activity-loading">
                      Loading activity dashboard…
                    </div>
                  }
                >
                  <ActivityPage />
                </Suspense>
              </SuperuserRoute>
            }
          />
          <Route path="/analysis" element={<AnalysisRoute />} />
          {/* Lazy-loaded /bots route. Not wrapped in ImportRequiredRoute or
              SuperuserRoute: free bot play is open to guests and zero-game users
              (same posture as /analysis). */}
          <Route
            path="/bots"
            element={
              <Suspense
                fallback={
                  <div className="p-6 text-sm text-muted-foreground" data-testid="bots-loading">
                    Loading bot game…
                  </div>
                }
              >
                <BotsPage />
              </Suspense>
            }
          />
        </Route>
        {/* Catch-all redirects to homepage */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      {watchableJobIds.map((id) => (
        <ImportJobWatcher key={id} jobId={id} onDone={handleJobDone} />
      ))}
    </>
  );
}

// ─── App ──────────────────────────────────────────────────────────────────────

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Router>
        <AuthProvider>
          <TooltipProvider>
          <Sentry.ErrorBoundary
            fallback={
              <div className="flex flex-col items-center justify-center min-h-screen gap-4">
                <p className="text-lg font-medium text-destructive">Something went wrong.</p>
                <button
                  onClick={() => window.location.reload()}
                  className="rounded-md bg-primary px-4 py-2 text-sm text-primary-foreground hover:bg-primary/90"
                  data-testid="btn-error-reload"
                >
                  Reload page
                </button>
              </div>
            }
          >
            <ThemeMotion />
            <AppRoutes />
            <Toaster richColors />
            <ApiOutageNotice />
          </Sentry.ErrorBoundary>
          </TooltipProvider>
        </AuthProvider>
      </Router>
    </QueryClientProvider>
  );
}

export default App;

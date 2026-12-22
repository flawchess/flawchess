import { useState, useMemo, useCallback, useRef, useEffect } from 'react';
import { useNavigate, useLocation, Navigate } from 'react-router';
import { useRouteDot } from '@/hooks/useFeatureRoute';
import { useRecordFeatureRoute } from '@/hooks/useRecordFeatureRoute';
import { RouteDot } from '@/components/feature-route/RouteDot';
import { trackFeature } from '@/lib/analytics';
import { removeRetiredBookmarkChartKeys } from '@/lib/retiredLocalStorage';
import { ArrowRightLeft, Swords, BarChart2, SlidersHorizontal } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { InfoPopover } from '@/components/ui/info-popover';
import { EvalCoverageHeader } from '@/components/EvalCoverageHeader';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '@/components/ui/dialog';
import { toast } from 'sonner';
import { useChessGame } from '@/hooks/useChessGame';
import { useNextMoves } from '@/hooks/useNextMoves';
import { useOpeningsPositionQuery } from '@/hooks/useOpenings';
import { useDebounce } from '@/hooks/useDebounce';
import {
  usePositionBookmarks,
  useCreatePositionBookmark,
  useUpdateMatchSide,
} from '@/hooks/usePositionBookmarks';
import { useMostPlayedOpenings } from '@/hooks/useStats';
import { ChessBoard } from '@/components/board/ChessBoard';
import { MoveList } from '@/components/board/MoveList';
import { BoardControls } from '@/components/board/BoardControls';
import { DEFAULT_FILTERS, areFiltersEqual, FILTER_DOT_FIELDS } from '@/components/filters/FilterPanel';
import { useFilterStore } from '@/hooks/useFilterStore';
import { useGameCount } from '@/hooks/useGameCount';
import {
  shouldShowNoHumanRatedGames,
} from '@/components/ui/no-human-rated-games-state';
import { SuggestionsModal } from '@/components/position-bookmarks/SuggestionsModal';
import {
  getBoardContainerClassName,
  OPENINGS_MOBILE_CONTENT_COLUMN_CLASS,
  OPENINGS_MOBILE_ROW_CLASS,
  OPENINGS_MOBILE_TOP_ROW_ORDER_CLASS,
} from '@/lib/openingsBoardLayout';
import { buildAnalysisLineUrl } from '@/lib/analysisUrl';
import type { FilterState } from '@/components/filters/FilterPanel';
import type { Color, MatchSide } from '@/types/api';
import type { PositionBookmarkResponse } from '@/types/position_bookmarks';
import type { OpeningsTab } from '@/types/openingsTab';
import { useDeepLinkHighlight } from './openings/useDeepLinkHighlight';
import { useSidebarState } from './openings/useSidebarState';
import { useTabReset } from './openings/useTabReset';
import { useOpeningsHandlers } from './openings/useOpeningsHandlers';
import { OpeningsDesktopSidebar } from './openings/OpeningsDesktopSidebar';
import { useOpeningsDesktopBoardSize } from './openings/useOpeningsDesktopBoardSize';
import { OpeningsMobileDrawers } from './openings/OpeningsMobileDrawers';
import { useOpeningsChartData } from './openings/useOpeningsChartData';
import { OpeningsMobileBoardPanel, OpeningsMobileOpeningLine } from './openings/OpeningsMobileBoardPanel';
import { useIsOpeningLineBesideBoard } from './openings/useIsOpeningLineBesideBoard';
import { ExplorerTab } from './openings/ExplorerTab';
import { GamesTab } from './openings/GamesTab';
import { OpeningColorSwitch } from '@/components/openings/stats/OpeningColorSwitch';
import { StatsTab } from './openings/StatsTab';

const PAGE_SIZE = 20;

// Stats has no tab popover: its sections explain themselves with intro lines under each heading.
const TAB_INFO: Record<Exclude<OpeningsTab, 'stats'>, { aria: string; text: string }> = {
  explorer: {
    aria: 'About Opening Moves',
    text: 'Interactive opening explorer with win/draw/loss charts and statistical analysis for each move.',
  },
  games: {
    aria: 'About Opening Games',
    text: 'A list of your games that reached the position on the board, matching your current filter settings.',
  },
};

export function OpeningsPage() {
  const location = useLocation();
  const navigate = useNavigate();
  // Route dot (phase 255, D-03): on the Stats subtab while the openings-stats step is current.
  const showStatsTabDot = useRouteDot('subtab:openings-stats');
  // The played-as and filters steps are "used" steps (D-07, D-13): the dot sits on the
  // control while the step is current, and using the control records it even when the
  // dot is on another step (D-15).
  const showPlayedAsDot = useRouteDot('control:openings-played-as');
  const showFiltersDot = useRouteDot('control:openings-filters');
  const recordRouteStep = useRecordFeatureRoute();
  const recordPlayedAs = useCallback(
    () => recordRouteStep({ action: 'done', step: 'openings-played-as' }),
    [recordRouteStep],
  );
  const recordFilters = useCallback(
    () => recordRouteStep({ action: 'done', step: 'openings-filters' }),
    [recordRouteStep],
  );

  const needsRedirect = location.pathname === '/openings' || location.pathname === '/openings/';
  // Redirect old /openings/compare, /openings/statistics and /openings/insights URLs to
  // /openings/stats (tab rename; the Insights subtab was merged into Stats, D-15).
  const needsLegacyRedirect =
    location.pathname.endsWith('/statistics')
    || location.pathname.endsWith('/compare')
    || location.pathname.endsWith('/insights');

  const activeTab: OpeningsTab = location.pathname.includes('/games')
    ? 'games'
    : location.pathname.includes('/stats')
      ? 'stats'
      : 'explorer';

  // ── Board state ─────────────────────────────────────────────────────────────
  const chess = useChessGame();
  // Destructured out of `chess` before use: react-hooks/refs taints every
  // property read off an object once one of them is used as a JSX `ref`, which
  // would flag all ~30 other `chess.*` reads on this page.
  const { desktopBoardRef, mobileBoardRef } = chess;
  const {
    columnRef: desktopBoardColumnRef,
    boardRef: desktopBoardFitRef,
    boardPx: desktopBoardPx,
    resize: desktopBoardResize,
    columnStyle: desktopBoardColumnStyle,
  } = useOpeningsDesktopBoardSize();
  const [boardFlipped, setBoardFlipped] = useState(false);

  // ── Filter state (shared across pages) ───────────────────────────────────────
  // `filters` is the committed store value that queries read.
  // `localFilters` is the single draft for both desktop sidebar and mobile drawer.
  // Edits always go to localFilters; Apply commits localFilters → filters (store).
  const [filters, setFilters] = useFilterStore();
  const debouncedFilters = useDebounce(filters, 300);

  // One-time sweep of the retired per-bookmark "Include in opening results" keys (D-16).
  // Stale client state cleanup, not a tracking event.
  useEffect(() => {
    removeRetiredBookmarkChartKeys();
  }, []);

  // ── Board arrows (hovered move) ─────────────────────────────────────────────
  const [hoveredMove, setHoveredMove] = useState<string | null>(null);

  // ── Deep-link highlight (Stats finding card → Moves tab) ──
  const { highlightedMove, setHighlightedMove, pulseActive } = useDeepLinkHighlight(
    activeTab,
    filters,
  );

  // ── Sidebar / drawer open state ─────────────────────────────────────────────
  const sidebar = useSidebarState();

  // ── Mobile drawer deferred-apply local state ───────────────────────────────
  const [localMatchSides, setLocalMatchSides] = useState<Record<number, MatchSide>>({});
  const [localFilters, setLocalFilters] = useState<FilterState>(filters);

  // ── Games tab pagination + tab-switch resets ────────────────────────────────
  const { gamesOffset, setGamesOffset } = useTabReset(activeTab);

  // ── Stats tab colour (the sticky White | Black switch, D-26) ─────────────────
  // The switch IS the Played-as filter: it writes the committed filters and the open
  // panel's draft, so the sidebar button, the filter panel and the switch never disagree.
  // The switch tracks its own option-change event.
  const handleStatsColorChange = useCallback((color: Color) => {
    setFilters(prev => ({ ...prev, color }));
    setLocalFilters(prev => ({ ...prev, color }));
    setGamesOffset(0);
    setBoardFlipped(color === 'black');
    recordPlayedAs();
  }, [setFilters, setGamesOffset, recordPlayedAs]);

  // ── Bookmarks ───────────────────────────────────────────────────────────────
  const { data: bookmarks = [] } = usePositionBookmarks();
  const createBookmark = useCreatePositionBookmark();
  const [bookmarkDialogOpen, setBookmarkDialogOpen] = useState(false);
  const [bookmarkLabel, setBookmarkLabel] = useState('');
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);

  // ── Modified-filters indicator ─────────────────────────────────────────────
  // Both desktop and mobile stage filter edits and commit on Apply; the dot
  // tracks the committed `filters`, and a one-shot pulse fires when an Apply
  // actually changed them (the ref is set in handleDesktopFiltersApply /
  // handleMobileFiltersApply).
  const justCommittedFiltersRef = useRef(false);
  const isFiltersModified = useMemo(
    () => !areFiltersEqual(filters, DEFAULT_FILTERS, FILTER_DOT_FIELDS),
    [filters],
  );
  const [isFiltersPulsing, setIsFiltersPulsing] = useState(false);
  const filtersPulseTimeoutRef = useRef<number | null>(null);
  const prevFiltersRef = useRef(filters);

  useEffect(() => {
    if (prevFiltersRef.current !== filters) {
      prevFiltersRef.current = filters;
      // Only pulse when an Apply JUST committed a change (not for any other
      // `filters` update). We guard via `justCommittedFiltersRef`, set inside
      // handleDesktopFiltersApply / handleMobileFiltersApply.
      if (justCommittedFiltersRef.current) {
        justCommittedFiltersRef.current = false;
        setIsFiltersPulsing(true);
        if (filtersPulseTimeoutRef.current !== null) {
          window.clearTimeout(filtersPulseTimeoutRef.current);
        }
        filtersPulseTimeoutRef.current = window.setTimeout(() => {
          setIsFiltersPulsing(false);
          filtersPulseTimeoutRef.current = null;
        }, 1000);
      }
    }
    return () => {
      if (filtersPulseTimeoutRef.current !== null) {
        window.clearTimeout(filtersPulseTimeoutRef.current);
        filtersPulseTimeoutRef.current = null;
      }
    };
  }, [filters]);

  // ── Moves data ──────────────────────────────────────────────────────
  const nextMoves = useNextMoves(chess.hashes.fullHash, debouncedFilters);

  // ── Games tab data ──────────────────────────────────────────────────────────
  const targetHash = chess.getHashForOpenings(filters.matchSide, filters.color);
  const gamesQuery = useOpeningsPositionQuery({
    targetHash,
    filters: debouncedFilters,
    offset: gamesOffset,
    limit: PAGE_SIZE,
  });

  // Total game count — fetched on load to drive empty-state messaging
  const { data: gameCountData } = useGameCount();
  const gameCount = gameCountData?.count ?? null;

  // ── Stats tab data ─────────────────────────────────────────────────────────────

  // Most played openings — filter params applied to show top openings per color
  const {
    data: mostPlayedData,
    isLoading: mostPlayedLoading,
    isError: mostPlayedError,
  } = useMostPlayedOpenings({
    recency: debouncedFilters.recency,
    customRange: debouncedFilters.customRange,
    timeControls: debouncedFilters.timeControls,
    platforms: debouncedFilters.platforms,
    rated: debouncedFilters.rated,
    opponentStrength: debouncedFilters.opponentStrength,
  });

  // Query-derivation cluster — board arrows (from next-move frequencies),
  // per-bookmark phase-entry metrics, and the per-bookmark time series.
  // Extracted to useOpeningsChartData.ts.
  const {
    boardArrows,
    bookmarkPhaseEntryByHash,
    tsData,
  } = useOpeningsChartData({
    bookmarks,
    nextMovesData: nextMoves.data,
    position: chess.position,
    hoveredMove,
    highlightedMove,
    pulseActive,
    debouncedFilters,
  });

  // ── Handlers ────────────────────────────────────────────────────────────────

  // ── Desktop sidebar filter panel Apply handler ────────────────────────────────
  // Commits localFilters to the store, fires the pulse, closes the panel, and
  // handles color/matchSide-driven navigation + board flip.
  const handleDesktopFiltersApply = useCallback(() => {
    // Set the ref BEFORE setFilters so the existing useEffect detects the commit.
    if (!areFiltersEqual(localFilters, filters)) {
      justCommittedFiltersRef.current = true;
    }
    setFilters(localFilters);
    setGamesOffset(0);
    recordFilters();
    setBoardFlipped(localFilters.color === 'black');
    // Stats follows the Played-as colour since D-26, so only a Piece filter change leaves it.
    if (localFilters.matchSide !== filters.matchSide
        && activeTab !== 'explorer' && activeTab !== 'games') {
      navigate('/openings/explorer');
    }
    sidebar.setSidebarOpen(null);
  }, [localFilters, filters, setFilters, setGamesOffset, sidebar, activeTab, navigate, recordFilters]);

  const openBookmarkDialog = useCallback(() => {
    // Use currentPly, not full moveHistory length — user may have navigated back
    const defaultLabel = chess.opening?.name ?? `Position (${chess.currentPly} moves)`;
    setBookmarkLabel(defaultLabel);
    setBookmarkDialogOpen(true);
  }, [chess]);

  const handleBookmarkSave = useCallback(async () => {
    const label = bookmarkLabel.trim();
    if (!label) return;

    const matchSide = filters.matchSide;
    const targetHashLocal = chess.getHashForOpenings(matchSide, filters.color);
    const data = {
      label,
      target_hash: targetHashLocal,
      fen: chess.position,
      // Truncate to currentPly — bookmark saves the displayed position, not moves played after it
      moves: chess.moveHistory.slice(0, chess.currentPly),
      color: filters.color,
      match_side: matchSide,
      is_flipped: boardFlipped,
    };
    try {
      await createBookmark.mutateAsync(data);
      setBookmarkDialogOpen(false);
      if (activeTab !== 'stats') navigate('/openings/stats');
      sidebar.setSidebarOpen('bookmarks');
    } catch {
      toast.error('Failed to save bookmark');
    }
  }, [chess, filters, boardFlipped, bookmarkLabel, createBookmark, activeTab, navigate, sidebar]);

  // Navigation handlers (deep-link / open-from-{X}) bundled into a single hook.
  // All handlers preserve original behavior exactly: chess.loadMoves → flip board
  // → update filters → navigate → scrollTo top.
  const {
    handleOpenChartBookmarkGames,
    handleOpenGames,
    handleOpenMoves,
    handleOpenFinding,
    handleOpenFindingGames,
    handleLoadBookmark,
    handleReorder,
  } = useOpeningsHandlers({
    chess,
    navigate,
    activeTab,
    setBoardFlipped,
    setFilters,
    setHighlightedMove,
  });

  // ── Desktop sidebar panel-change handler ─────────────────────────────────────
  // Wraps sidebar.setSidebarOpen so we can snapshot localFilters when the filters
  // panel opens (discard-on-close: do NOT commit when it closes without Apply).
  const handleDesktopSidebarOpenChange = useCallback((panel: string | null) => {
    if (panel === 'filters' && sidebar.sidebarOpen !== 'filters') {
      // Filters panel opening — snapshot committed state as the new draft.
      setLocalFilters({ ...filters });
    }
    sidebar.setSidebarOpen(panel as 'filters' | 'bookmarks' | null);
  }, [sidebar, filters]);

  // ── Mobile drawer handlers ──────────────────────────────────────────────────

  const openFilterDrawer = useCallback(() => {
    setLocalFilters({ ...filters });
    sidebar.setFilterDrawerOpen(true);
  }, [filters, sidebar]);

  const handleFilterDrawerOpenChange = useCallback((open: boolean) => {
    if (open && !sidebar.filterDrawerOpen) {
      // Snapshot committed state on open.
      setLocalFilters({ ...filters });
    }
    // Close without Apply: do NOT commit. The draft is discarded (re-snapshotted on next open).
    sidebar.setFilterDrawerOpen(open);
  }, [sidebar, filters]);

  // Mobile Apply handler: commits localFilters to store, fires pulse, closes drawer,
  // handles navigation + board flip.
  const handleMobileFiltersApply = useCallback(() => {
    if (!areFiltersEqual(localFilters, filters)) {
      justCommittedFiltersRef.current = true;
    }
    setFilters(localFilters);
    setGamesOffset(0);
    recordFilters();
    setBoardFlipped(localFilters.color === 'black');
    // Stats follows the Played-as colour since D-26, so only a Piece filter change leaves it.
    if (localFilters.matchSide !== filters.matchSide
        && activeTab !== 'explorer' && activeTab !== 'games') {
      navigate('/openings/explorer');
    }
    sidebar.setFilterDrawerOpen(false);
  }, [localFilters, filters, setFilters, setGamesOffset, sidebar, activeTab, navigate, recordFilters]);

  const updateMatchSide = useUpdateMatchSide();

  const openBookmarkDrawer = useCallback(() => {
    setLocalMatchSides({});
    sidebar.setBookmarkDrawerOpen(true);
  }, [sidebar]);

  const handleBookmarkDrawerOpenChange = useCallback((open: boolean) => {
    if (!open && sidebar.bookmarkDrawerOpen) {
      // Commit deferred match side changes on close
      for (const [idStr, matchSide] of Object.entries(localMatchSides)) {
        const id = Number(idStr);
        updateMatchSide.mutate({ id, data: { match_side: matchSide } });
      }
    }
    sidebar.setBookmarkDrawerOpen(open);
  }, [sidebar, localMatchSides, updateMatchSide]);

  const handleLocalMatchSideChange = useCallback((id: number, matchSide: MatchSide) => {
    setLocalMatchSides(prev => ({ ...prev, [id]: matchSide }));
  }, []);

  // Bookmarks with local match_side overrides applied for visual feedback in mobile drawer
  const localBookmarks = useMemo(() => {
    if (Object.keys(localMatchSides).length === 0) return bookmarks;
    return bookmarks.map(b => {
      const localSide = localMatchSides[b.id];
      return localSide ? { ...b, match_side: localSide } : b;
    });
  }, [bookmarks, localMatchSides]);

  const handleLoadBookmarkFromSidebar = useCallback((bkm: PositionBookmarkResponse) => {
    handleLoadBookmark(bkm);
    sidebar.setBookmarkDrawerOpen(false);
  }, [handleLoadBookmark, sidebar]);

  const handleLoadBookmarkFromDesktopSidebar = useCallback((bkm: PositionBookmarkResponse) => {
    handleLoadBookmark(bkm);
    sidebar.setSidebarOpen(null);
  }, [handleLoadBookmark, sidebar]);

  // Send the explorer's opening moves (up to the current cursor) to the analysis
  // board as a `?line=` main line — so the user can step all the way back to move
  // 1 there — rather than a bare snapshot FEN (which lost the move history).
  const handleAnalyzePosition = useCallback(() => {
    // Tracked before navigate so the derived page is still 'openings'.
    trackFeature('action', { target: 'analyze' });
    navigate(buildAnalysisLineUrl(chess.moveHistory.slice(0, chess.currentPly)));
  }, [navigate, chess.moveHistory, chess.currentPly]);

  // One opener for the three bookmark-suggestions entry points (sidebar, desktop
  // sidebar, mobile drawer): the panel-open event reports the panel being opened,
  // from the click only.
  const openSuggestions = useCallback(() => {
    setSuggestionsOpen(true);
    trackFeature('panel-open', { target: 'bookmark-suggestions' });
  }, []);

  // Analyze-position button shows on the board-bearing subtabs (Moves + Games),
  // where the chessboard position is the thing worth sending to the analysis page.
  const showAnalyzeButton = activeTab === 'explorer' || activeTab === 'games';

  // ── Tab content ─────────────────────────────────────────────────────────────

  const hasNoGames = gameCount !== null && gameCount === 0;
  const gamesData = gamesQuery.data;
  const filtersMatchNothing = gamesData !== undefined && gamesData.matched_count === 0 && !hasNoGames;
  // True only when the Rated default (bot games off) alone (no other filter) are what
  // emptied the population.
  const noHumanRatedGames = shouldShowNoHumanRatedGames(filters, gameCount);

  // Color icon + name reused in Position Results labels and the matched-games summary
  const colorIconSquare = (
    <span className={`inline-block h-3 w-3 rounded-xs border border-muted-foreground ${filters.color === 'white' ? 'bg-white' : 'bg-zinc-900'}`} />
  );
  const colorName = filters.color === 'white' ? 'White' : 'Black';
  const pieceFilterLabel = filters.matchSide === 'both' ? null : `(Piece filter: ${filters.matchSide === 'mine' ? 'Mine' : 'Opponent'})`;
  const positionResultsLabel = (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <span>Results played as</span>
      {colorIconSquare}
      <span>{colorName}</span>
      {pieceFilterLabel && <span className="basis-full md:basis-auto text-muted-foreground">{pieceFilterLabel}</span>}
    </span>
  );

  const explorerTabEl = (
    <ExplorerTab
      gamesData={gamesData}
      filterColor={filters.color}
      positionResultsLabel={positionResultsLabel}
      nextMoves={nextMoves}
      position={chess.position}
      onMoveClick={(from, to) => chess.makeMove(from, to)}
      onMoveHover={setHoveredMove}
      highlightedMove={highlightedMove}
      pulseActive={pulseActive}
      onHighlightConsumed={() => setHighlightedMove(null)}
    />
  );

  const gamesTabEl = (
    <GamesTab
      gamesQuery={gamesQuery}
      hasNoGames={hasNoGames}
      filtersMatchNothing={filtersMatchNothing}
      noHumanRatedGames={noHumanRatedGames}
      gameCount={gameCount}
      positionResultsLabel={positionResultsLabel}
      colorIconSquare={colorIconSquare}
      filterColor={filters.color}
      gamesOffset={gamesOffset}
      pageSize={PAGE_SIZE}
      onPageChange={setGamesOffset}
      analyzePly={chess.currentPly}
    />
  );

  const statsTabEl = (
    <StatsTab
      color={filters.color}
      onColorChange={handleStatsColorChange}
      bookmarks={bookmarks}
      bookmarkPhaseEntryByHash={bookmarkPhaseEntryByHash}
      mostPlayedData={mostPlayedData}
      mostPlayedLoading={mostPlayedLoading}
      mostPlayedError={mostPlayedError}
      tsData={tsData}
      onOpenSuggestions={openSuggestions}
      debouncedFilters={debouncedFilters}
      onOpenFinding={handleOpenFinding}
      onOpenFindingGames={handleOpenFindingGames}
      onOpenMoves={handleOpenMoves}
      onOpenGames={handleOpenGames}
      onOpenBookmarkGames={handleOpenChartBookmarkGames}
    />
  );

  // Shared filter notification dot for the mobile filter affordances: the board
  // settings-column button (Moves/Games subtabs) and the sticky Filters button
  // (Stats subtab). Mirrors the desktop SidebarLayout notificationDot.
  const mobileFiltersDot = showFiltersDot ? (
    <RouteDot testid="filters-notification-dot-mobile" variant="corner" />
  ) : isFiltersModified ? (
    <span
      className="absolute top-0.5 right-0.5 flex h-2.5 w-2.5"
      data-testid="filters-modified-dot-mobile"
      aria-hidden="true"
    >
      {isFiltersPulsing && (
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand-brown opacity-75" />
      )}
      <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-brand-brown" />
    </span>
  ) : null;

  // Opening name and move list: beside the board on portrait screens from sm, else under it
  // (portrait phones) or at the top of the content column (landscape side layout).
  const openingLineBesideBoard = useIsOpeningLineBesideBoard();
  const mobileOpeningLine = (
    <OpeningsMobileOpeningLine
      activeTab={activeTab}
      opening={chess.opening}
      moveHistory={chess.moveHistory}
      currentPly={chess.currentPly}
      onMoveClick={chess.goToMove}
      besideBoard={openingLineBesideBoard}
    />
  );

  // ── Render ──────────────────────────────────────────────────────────────────

  if (needsRedirect) {
    return <Navigate to="/openings/explorer" replace />;
  }

  if (needsLegacyRedirect) {
    return <Navigate to="/openings/stats" replace />;
  }

  return (
    <div data-testid="openings-page" className="flex min-h-0 flex-1 flex-col bg-page">
      {/* max-lg:short:py-2: a phone held sideways (below 560px tall) keeps the small top
          padding past md, so the height-fitted board gets those pixels. */}
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-2 md:py-6 md:px-6 max-lg:short:py-2">
        {/* Desktop: full-width subnav above the sidebar strip + board/content row
            (matches the Library page). Tabs wraps SidebarLayout so the subnav spans both the
            strip and the content; TabsContent stays inside SidebarLayout to keep Tabs context. */}
        <Tabs
          value={activeTab}
          onValueChange={(val) => { navigate(`/openings/${val}`); window.scrollTo({ top: 0 }); }}
          className="hidden lg:flex"
        >
          <EvalCoverageHeader />
          <TabsList variant="brand" className="w-full mb-4" data-testid="openings-tabs">
            <TabsTrigger value="explorer" data-testid="tab-move-explorer" className="flex-1">
              <ArrowRightLeft className="mr-1.5 h-4 w-4" />
              Moves
              {activeTab === 'explorer' && (
                <span className="ml-1.5 inline-flex items-center [&>span]:text-brand-foreground! [&>span:hover]:text-brand-foreground/80!" onClick={(e) => e.stopPropagation()}>
                  <InfoPopover ariaLabel={TAB_INFO.explorer.aria} testId="tab-explorer-info" side="bottom">
                    {TAB_INFO.explorer.text}
                  </InfoPopover>
                </span>
              )}
            </TabsTrigger>
            <TabsTrigger value="games" data-testid="tab-games" className="flex-1">
              <Swords className="mr-1.5 h-4 w-4" />
              Games
              {activeTab === 'games' && (
                <span className="ml-1.5 inline-flex items-center [&>span]:text-brand-foreground! [&>span:hover]:text-brand-foreground/80!" onClick={(e) => e.stopPropagation()}>
                  <InfoPopover ariaLabel={TAB_INFO.games.aria} testId="tab-games-info" side="bottom">
                    {TAB_INFO.games.text}
                  </InfoPopover>
                </span>
              )}
            </TabsTrigger>
            <TabsTrigger value="stats" data-testid="tab-stats" className="flex-1">
              <BarChart2 className="mr-1.5 h-4 w-4" />
              Stats
              {showStatsTabDot && <RouteDot testid="openings-stats-notification-dot" variant="corner" />}
            </TabsTrigger>
          </TabsList>
        <OpeningsDesktopSidebar
          localFilters={localFilters}
          setLocalFilters={setLocalFilters}
          onApplyFilters={handleDesktopFiltersApply}
          showFiltersDot={showFiltersDot}
          isFiltersModified={isFiltersModified}
          isFiltersPulsing={isFiltersPulsing}
          bookmarks={bookmarks}
          onReorderBookmarks={handleReorder}
          onLoadBookmark={handleLoadBookmarkFromDesktopSidebar}
          onOpenSuggestions={openSuggestions}
          onOpenBookmarkDialog={openBookmarkDialog}
          activePanel={sidebar.sidebarOpen}
          onActivePanelChange={handleDesktopSidebarOpenChange}
          showAnalyzeButton={showAnalyzeButton}
          onAnalyzePosition={handleAnalyzePosition}
          filterColor={filters.color}
          onToggleColor={() => {
            const next: Color = filters.color === 'white' ? 'black' : 'white';
            setFilters(prev => ({ ...prev, color: next }));
            setBoardFlipped(next === 'black');
            recordPlayedAs();
            // Same concept as Library/Endgames played-as, so one Umami row.
            trackFeature('filter-change', { target: 'played-as', value: next });
          }}
          showPlayedAsDot={showPlayedAsDot}
        >
            <div className="flex flex-row items-start gap-6">
              <div
                ref={desktopBoardColumnRef}
                className={getBoardContainerClassName(activeTab)}
                style={desktopBoardColumnStyle}
                data-testid="openings-board-container"
              >
                {/* Wraps the board only (not BoardControls): this ref scopes wheel
                    navigation to the board surface — see useBoardNavigationInput. The
                    outer ref measures the board for the height fit. */}
                <div ref={desktopBoardFitRef}>
                <div ref={desktopBoardRef}>
                  <ChessBoard
                    position={chess.position}
                    onPieceDrop={chess.makeMove}
                    flipped={boardFlipped}
                    lastMove={chess.lastMove}
                    arrows={boardArrows}
                    maxWidth={desktopBoardPx}
                    resize={desktopBoardResize}
                  />
                </div>
                </div>
                <BoardControls
                  onBack={chess.goBack}
                  onForward={chess.goForward}
                  onReset={() => { chess.reset(); setGamesOffset(0); }}
                  onFlip={() => setBoardFlipped((f) => !f)}
                  canGoBack={chess.currentPly > 0}
                  canGoForward={chess.currentPly < chess.moveHistory.length}
                  size="tile"
                />
                <div className="flex items-center gap-2 px-1 text-sm min-h-[1.25rem]">
                  {chess.opening ? (
                    <div className="flex items-baseline gap-2">
                      <span className="font-mono text-xs text-muted-foreground">{chess.opening.eco}</span>
                      <span className="text-foreground">{chess.opening.name}</span>
                    </div>
                  ) : (
                    <span className="text-muted-foreground italic">Play some moves</span>
                  )}
                </div>
                <MoveList
                  moveHistory={chess.moveHistory}
                  currentPly={chess.currentPly}
                  onMoveClick={chess.goToMove}
                />
              </div>
              <div className="flex-1 min-w-0">
                <TabsContent value="explorer">{explorerTabEl}</TabsContent>
                <TabsContent value="games">{gamesTabEl}</TabsContent>
                <TabsContent value="stats">{statsTabEl}</TabsContent>
              </div>
            </div>
          </OpeningsDesktopSidebar>
        </Tabs>

        {/* Mobile (below lg): the subnav on top, then stacked in portrait; in landscape the board
            column sits on the left and the content column (opening name, move list, tab
            content) on the right. See lib/openingsBoardLayout.ts. */}
        <div className="lg:hidden flex flex-col min-w-0">
          <EvalCoverageHeader />
        <Tabs value={activeTab} onValueChange={(val) => { navigate(`/openings/${val}`); window.scrollTo({ top: 0 }); }} className="flex flex-col gap-2 min-w-0">
          {/* Full-width, non-sticky sub-navigation (like the Library page), above both columns
              in portrait and landscape (owner, 2026-11-26: it used to top the right column in
              landscape). The filter affordance lives in the board settings column on
              Moves/Games, and as a sticky Filters button on Stats. */}
          <div
            className="flex items-center gap-2 h-[40px] rounded-md"
            data-testid="openings-mobile-subnav"
          >
            <TabsList variant="brand" className="flex-1 !h-full !p-0" data-testid="openings-tabs-mobile">
              <TabsTrigger value="explorer" className="flex-1" data-testid="tab-move-explorer-mobile">
                <ArrowRightLeft className="mr-1.5 h-4 w-4" />
                Moves
                {activeTab === 'explorer' && (
                  <span className="ml-1.5 inline-flex items-center [&>span]:text-brand-foreground! [&>span:hover]:text-brand-foreground/80!" onClick={(e) => e.stopPropagation()}>
                    <InfoPopover ariaLabel={TAB_INFO.explorer.aria} testId="tab-explorer-info-mobile" side="bottom">
                      {TAB_INFO.explorer.text}
                    </InfoPopover>
                  </span>
                )}
              </TabsTrigger>
              <TabsTrigger value="games" className="flex-1" data-testid="tab-games-mobile">
                <Swords className="mr-1.5 h-4 w-4" />
                Games
                {activeTab === 'games' && (
                  <span className="ml-1.5 inline-flex items-center [&>span]:text-brand-foreground! [&>span:hover]:text-brand-foreground/80!" onClick={(e) => e.stopPropagation()}>
                    <InfoPopover ariaLabel={TAB_INFO.games.aria} testId="tab-games-info-mobile" side="bottom">
                      {TAB_INFO.games.text}
                    </InfoPopover>
                  </span>
                )}
              </TabsTrigger>
              <TabsTrigger value="stats" className="flex-1" data-testid="tab-stats-mobile">
                <BarChart2 className="mr-1.5 h-4 w-4" />
                Stats
                {showStatsTabDot && (
                  <RouteDot testid="openings-stats-notification-dot-mobile" variant="corner" />
                )}
              </TabsTrigger>
            </TabsList>
          </div>
          <div className={OPENINGS_MOBILE_ROW_CLASS} data-testid="openings-mobile-layout">
            {/* Board column — only on the Moves + Games subtabs. First in the DOM so it is the
                left column in landscape; in portrait the Stats row moves above it with
                `order` (OPENINGS_MOBILE_TOP_ROW_ORDER_CLASS). */}
            <OpeningsMobileBoardPanel
              activeTab={activeTab}
              mobileBoardRef={mobileBoardRef}
              position={chess.position}
              onPieceDrop={chess.makeMove}
              flipped={boardFlipped}
              lastMove={chess.lastMove}
              arrows={boardArrows}
              onBack={chess.goBack}
              onForward={chess.goForward}
              onReset={() => { chess.reset(); setGamesOffset(0); }}
              onFlip={() => setBoardFlipped((f) => !f)}
              canGoBack={chess.currentPly > 0}
              canGoForward={chess.currentPly < chess.moveHistory.length}
              onOpenFilterDrawer={openFilterDrawer}
              filtersNotificationDot={mobileFiltersDot}
              filterColor={filters.color}
              onTogglePlayedAs={() => {
                const newColor: Color = filters.color === 'white' ? 'black' : 'white';
                // Only the played-as step completes when the colour toggle is used.
                setFilters({ ...filters, color: newColor });
                setGamesOffset(0);
                setBoardFlipped(newColor === 'black');
                recordPlayedAs();
                trackFeature('filter-change', { target: 'played-as', value: newColor });
                if (activeTab !== 'explorer' && activeTab !== 'games') navigate('/openings/explorer');
              }}
              showPlayedAsDot={showPlayedAsDot}
              onOpenBookmarkDrawer={openBookmarkDrawer}
              showAnalyzeButton={showAnalyzeButton}
              onAnalyzePosition={handleAnalyzePosition}
              besideBoard={openingLineBesideBoard ? mobileOpeningLine : undefined}
            />

            <div className={OPENINGS_MOBILE_CONTENT_COLUMN_CLASS} data-testid="openings-mobile-content-column">
              {/* Sticky row on the non-board Stats subtab, styled like the Library page. The
                  colour switch shares it with the Filters button so there is one sticky row,
                  not two overlapping top-0 ones. On Moves/Games the filter button lives in the
                  board settings column instead, so it is not rendered here. */}
              {activeTab === 'stats' && (
                <div className={`sticky top-0 z-20 flex items-center justify-between gap-2 py-2 bg-background/80 backdrop-blur-sm ${OPENINGS_MOBILE_TOP_ROW_ORDER_CLASS}`}>
                  {/* relative wrapper: the played-as route dot sits on the switch. onAnyClick records the
                      step on a click of the already selected colour too, which the switch's own handler
                      ignores, so the dot never survives a click on its own site. */}
                  <span className="relative inline-flex">
                    <OpeningColorSwitch
                      idPrefix="mobile"
                      selected={filters.color}
                      onSelect={handleStatsColorChange}
                      onAnyClick={recordPlayedAs}
                    />
                    {showPlayedAsDot && <RouteDot testid="played-as-notification-dot-mobile" variant="corner" />}
                  </span>
                  <Button
                    variant="brand-outline"
                    // Same height as the colour buttons beside it (min-h-11 below sm, see OpeningColorSwitch).
                    className="relative min-h-11 lg:min-h-0"
                    onClick={openFilterDrawer}
                    data-testid="subnav-filter-button"
                    aria-label="Open filters"
                  >
                    <SlidersHorizontal className="mr-2 h-4 w-4" />
                    Filters
                    {mobileFiltersDot}
                  </Button>
                </div>
              )}

              {!openingLineBesideBoard && mobileOpeningLine}

              <OpeningsMobileDrawers
                filterDrawerOpen={sidebar.filterDrawerOpen}
                onFilterDrawerOpenChange={handleFilterDrawerOpenChange}
                localFilters={localFilters}
                setLocalFilters={setLocalFilters}
                onApplyMobileFilters={handleMobileFiltersApply}
                bookmarkDrawerOpen={sidebar.bookmarkDrawerOpen}
                onBookmarkDrawerOpenChange={handleBookmarkDrawerOpenChange}
                localBookmarks={localBookmarks}
                onReorderBookmarks={handleReorder}
                onLoadBookmark={handleLoadBookmarkFromSidebar}
                onLocalMatchSideChange={handleLocalMatchSideChange}
                onOpenSuggestions={openSuggestions}
                onOpenBookmarkDialog={openBookmarkDialog}
              />

              <TabsContent value="explorer" className="mt-2">{explorerTabEl}</TabsContent>
              <TabsContent value="games" className="mt-2">{gamesTabEl}</TabsContent>
              <TabsContent value="stats" className="mt-2">{statsTabEl}</TabsContent>
            </div>
          </div>
        </Tabs>
        </div>
      </main>

      {/* Bookmark label dialog */}
      <Dialog open={bookmarkDialogOpen} onOpenChange={setBookmarkDialogOpen}>
        <DialogContent data-testid="bookmark-dialog">
          <DialogHeader>
            <DialogTitle>Save Bookmark</DialogTitle>
            <DialogDescription>
              Enter a label for this opening bookmark.
            </DialogDescription>
          </DialogHeader>
          <Input
            value={bookmarkLabel}
            onChange={(e) => setBookmarkLabel(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') handleBookmarkSave();
            }}
            placeholder="Bookmark label"
            autoFocus
            data-testid="bookmark-label-input"
          />
          <DialogFooter>
            <Button
              onClick={handleBookmarkSave}
              disabled={!bookmarkLabel.trim() || createBookmark.isPending}
              data-testid="btn-bookmark-save"
            >
              {createBookmark.isPending ? 'Saving...' : 'Save'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <SuggestionsModal
        open={suggestionsOpen}
        onOpenChange={setSuggestionsOpen}
        mostPlayedData={mostPlayedData}
        bookmarks={bookmarks}
        onSaved={() => {
          if (activeTab !== 'stats') navigate('/openings/stats');
          sidebar.setSidebarOpen('bookmarks');
        }}
      />
    </div>
  );
}

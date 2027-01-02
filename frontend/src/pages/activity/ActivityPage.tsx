import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';

import { apiClient } from '@/api/client';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { ChartTooltipBox } from '@/components/ui/chart-tooltip-box';
import { Input } from '@/components/ui/input';
import { LoadError } from '@/components/ui/load-error';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { ACTIVITY_CHART_COLORS } from '@/lib/theme';
import { cn } from '@/lib/utils';
import type { ActivityGuestSource, ActivityRangeKey, ActivityStatsPayload } from '@/types/activity';

import {
  ActivityCard,
  ActivitySection,
  BIG_NUMBER_DETAIL_CLASS,
  BIG_NUMBER_VALUE_CLASS,
  BigNumber,
  ChartHost,
  LegendHost,
  Note,
  NumbersDetails,
  TileHost,
} from './ActivityLayout';
import { DisagreeReportList } from './DisagreeReportList';
import { FeedbackList } from './FeedbackList';

/** An explicit, Apply-committed start/end window. `null`
 * means the page is in preset mode, driven by `range` instead. */
interface AppliedWindow {
  start: string;
  end: string;
}

// Order matters: charts.js publishes window.__fc, which render.js binds when its mount() runs.
import './charts.js';
import './render.js';

/**
 * Globals published by the two scripts above. `charts.js` sets `window.__fc`
 * (the SVG chart toolkit) and `render.js` sets `window.__fcApp` (the render
 * layer). React never calls `__fc` directly — only render.js does — so it is
 * typed as `unknown`: it just has to exist.
 *
 * Declared here rather than in a standalone .d.ts because knip reports an
 * ambient declaration file that nothing imports as dead code.
 */
declare global {
  interface Window {
    __fc?: unknown;
    __fcApp?: {
      mount(colors: typeof ACTIVITY_CHART_COLORS): {
        update(payload: ActivityStatsPayload): void;
        setAudience(audience: Audience): void;
        setGuestSource(source: ActivityGuestSource): void;
        destroy(): void;
      };
    };
  }
}

/** Whose activity the active-user charts show: everyone, registered accounts or guests. */
type Audience = 'all' | 'reg' | 'guest';

const RANGE_OPTIONS: { value: ActivityRangeKey; label: string }[] = [
  { value: 'all', label: 'All time' },
  { value: 'd90', label: '90 days' },
  { value: 'd30', label: '30 days' },
  { value: 'd7', label: '7 days' },
];

const AUDIENCE_OPTIONS: { value: Audience; label: string }[] = [
  { value: 'all', label: 'All users' },
  { value: 'reg', label: 'Registered' },
  { value: 'guest', label: 'Guests' },
];

const GUEST_SOURCE_OPTIONS: { value: ActivityGuestSource; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'search', label: 'Search' },
  { value: 'direct', label: 'Direct' },
  { value: 'other', label: 'Other' },
];

/** Summary cards above the charts; tiles() in render.js fills them in this order. */
const TILE_IDS = ['dau', 'wau', 'mau', 'net-flow', 'bot-games', 'puzzle-sessions'];

// Touch-sized in the phone frame, compact on desktop.
const CONTROL_HEIGHT_CLASS = 'h-11 lg:h-8';
// color-scheme: the browser draws the calendar icon and the popup, dark or light like the theme.
// basis-34: room for a whole date, and two of them beside each other at 320px (Apply wraps below).
const DATE_INPUT_CLASS = 'min-w-0 flex-1 basis-34 dark:scheme-dark sm:w-auto sm:flex-none sm:basis-auto';

async function fetchActivityStats(
  range: ActivityRangeKey,
  applied: AppliedWindow | null,
  refresh: boolean
): Promise<ActivityStatsPayload> {
  const windowParams = applied ? { start: applied.start, end: applied.end } : { range };
  const { data } = await apiClient.get<ActivityStatsPayload>('/admin/activity/stats', {
    params: refresh ? { ...windowParams, refresh: 1 } : windowParams,
  });
  return data;
}

/** Local YYYY-MM-DD for today. Not `toISOString()`, which reads UTC and would
 * shift the date across midnight for anyone west of Greenwich. */
function todayIso(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${now.getFullYear()}-${month}-${day}`;
}

/**
 * Superuser-only Activity Pulse page.
 *
 * React owns the static shell, the data fetch and the controls; the
 * charts themselves are rendered imperatively by render.js. Both render.js and
 * charts.js address the DOM by id (#c-actives, #t-funnel, #conv-big, #tip, ...),
 * so renaming an id below silently drops a chart. Their colors are `var(--…)` strings, so a theme
 * switch repaints the charts without a redraw.
 *
 * check-activity-layout.mjs models the chart width from the page's `px-4` and the `p-4` of
 * CardBody, and fails when either changes.
 */
export default function ActivityPage() {
  // The hosted page never polls. queryFn reads this ref instead of a
  // second variable in the query key, so "Refresh now" can force a server-side
  // cache bypass (?refresh=1) via the SAME refetch() call TanStack Query
  // already exposes, rather than a parallel fetch path.
  const forceRefreshRef = useRef(false);
  const handleRef = useRef<ReturnType<NonNullable<Window['__fcApp']>['mount']> | null>(null);

  // Range is React state and the second element of the query key (not a
  // constant single-element array), so each range gets its own cache entry.
  const [range, setRange] = useState<ActivityRangeKey>('d30');
  const [audience, setAudience] = useState<Audience>('all');
  const [guestSource, setGuestSource] = useState<ActivityGuestSource>('all');

  // The two date inputs are uncommitted, edited freely; the
  // fetch only reacts to `applied`, set by the Apply button. Starting both on
  // today means the single most likely custom request -- analyse today -- is
  // one click. `applied` stays null in preset mode.
  const [startDate, setStartDate] = useState(todayIso());
  const [endDate, setEndDate] = useState(todayIso());
  const [applied, setApplied] = useState<AppliedWindow | null>(null);

  const { data, isPending, isError, refetch, isFetching } = useQuery({
    queryKey: ['activity-stats', range, applied?.start ?? '', applied?.end ?? ''],
    queryFn: () => {
      const refresh = forceRefreshRef.current;
      forceRefreshRef.current = false;
      return fetchActivityStats(range, applied, refresh);
    },
    // Pinned explicitly (not left to queryClient's 30s default) so a future
    // change to those defaults can never reintroduce a poll on this page —
    // data is fetched once per range on first visit and again only on an
    // explicit click. Per-key staleTime: Infinity is also what makes
    // returning to an already-viewed range render instantly from the query
    // cache instead of refetching.
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    refetchInterval: false,
  });

  // Mount the shared renderer once. destroy() is what makes React 19
  // StrictMode's double-mount in dev safe — without it the first mount's
  // resize listener keeps re-rendering into a detached DOM.
  useEffect(() => {
    const handle = window.__fcApp?.mount(ACTIVITY_CHART_COLORS) ?? null;
    handleRef.current = handle;
    return () => {
      handle?.destroy();
      handleRef.current = null;
    };
  }, []);

  // Feed each successful payload to the renderer. Separate from the mount
  // effect so a refetch re-renders the charts without tearing down listeners.
  useEffect(() => {
    if (data) handleRef.current?.update(data);
  }, [data]);

  useEffect(() => {
    handleRef.current?.setAudience(audience);
  }, [audience]);

  useEffect(() => {
    handleRef.current?.setGuestSource(guestSource);
  }, [guestSource]);

  const handleRefresh = () => {
    forceRefreshRef.current = true;
    void refetch();
  };

  const handleRangeChange = (value: string) => {
    // Radix sends '' for a click on the preset that is already active.
    if (!value) return;
    setRange(value as ActivityRangeKey);
    // A preset click always returns to preset mode, even while a custom
    // window is showing.
    setApplied(null);
  };

  const handleApplyRange = () => {
    setApplied({ start: startDate, end: endDate });
  };

  const handleAudienceChange = (value: string) => {
    if (value) setAudience(value as Audience);
  };

  const handleGuestSourceChange = (value: string) => {
    if (value) setGuestSource(value as ActivityGuestSource);
  };

  return (
    <main
      data-testid="activity-page"
      className="group/activity relative mx-auto w-full max-w-7xl flex-1 space-y-8 px-4 py-4 lg:px-6 lg:py-6"
      // Switching to a not-yet-fetched range leaves `data` on the PREVIOUS
      // range until the new payload lands, so without this the old charts
      // would sit on screen looking current. The cards dim
      // while this is set (ActivityLayout.tsx); `undefined` (not `false`) so the attribute is
      // absent rather than literally "false" once the fetch settles.
      data-loading={isFetching ? 'true' : undefined}
    >
      <header className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="space-y-1">
          <h1 className="font-brand text-2xl font-bold lg:text-3xl">Activity Pulse</h1>
          <Note className="max-w-prose">
            Who shows up, how often they come back, and what they do once they are here. Built
            from the <code>user_activity</code> calendar plus the bot-game, Train, import and
            signup tables.
          </Note>
        </div>
        <div className="space-y-1 text-sm text-muted-foreground lg:text-right">
          <p>
            <b className="text-base text-foreground tabular-nums" id="w-range">
              &nbsp;
            </b>{' '}
            <span className="lg:block" id="w-days">{isPending ? 'loading…' : ''}</span>
          </p>
          <div className="flex items-center gap-3 lg:justify-end">
            <span>
              {isFetching
                ? 'refreshing…'
                : data
                  ? `updated ${new Date(data.generated_at).toLocaleTimeString()}`
                  : 'no data'}
            </span>
            <Button
              variant="brand-outline"
              className={CONTROL_HEIGHT_CLASS}
              data-testid="btn-refresh"
              onClick={handleRefresh}
              disabled={isFetching}
            >
              Refresh now
            </Button>
          </div>
        </div>
      </header>

      {isError && (
        <Alert variant="error">
          <LoadError resource="activity stats" className="text-inherit" />
        </Alert>
      )}

      <div className="space-y-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <ToggleGroup
              type="single"
              variant="outline"
              aria-label="Time range filter"
              data-testid="filter-range"
              // No preset is active while a custom window is applied.
              value={applied === null ? range : ''}
              onValueChange={handleRangeChange}
              disabled={isFetching}
            >
              {RANGE_OPTIONS.map(({ value, label }) => (
                <ToggleGroupItem
                  key={value}
                  value={value}
                  data-testid={`filter-range-${value}`}
                  className={CONTROL_HEIGHT_CLASS}
                >
                  {label}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
            <div
              className="flex w-full flex-wrap items-center gap-2 sm:w-auto"
              role="group"
              aria-label="Custom date range"
            >
              <Input
                type="date"
                max={todayIso()}
                aria-label="Range start date"
                data-testid="filter-range-start"
                className={cn(CONTROL_HEIGHT_CLASS, DATE_INPUT_CLASS)}
                disabled={isFetching}
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
              />
              <Input
                type="date"
                max={todayIso()}
                aria-label="Range end date"
                data-testid="filter-range-end"
                className={cn(CONTROL_HEIGHT_CLASS, DATE_INPUT_CLASS)}
                disabled={isFetching}
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
              />
              <Button
                variant="brand-outline"
                className={CONTROL_HEIGHT_CLASS}
                data-testid="btn-apply-range"
                onClick={handleApplyRange}
                disabled={isFetching || startDate > endDate}
              >
                Apply
              </Button>
            </div>
          </div>
          <Note>
            Applies to every card except the two trends below, which always show the whole
            history. Set both dates the same to view a single day.
          </Note>
        </div>

        <div className="space-y-2">
          <ToggleGroup
            type="single"
            variant="outline"
            aria-label="Audience filter"
            data-testid="filter-audience"
            value={audience}
            onValueChange={handleAudienceChange}
          >
            {AUDIENCE_OPTIONS.map(({ value, label }) => (
              <ToggleGroupItem
                key={value}
                value={value}
                data-testid={`filter-audience-${value}`}
                className={CONTROL_HEIGHT_CLASS}
              >
                {label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <Note>
            Filters the active-user charts. In &quot;Retention by entry month&quot; it goes by how a
            user started: a guest who registered later still counts as a guest.
          </Note>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" id="tiles">
          {TILE_IDS.map((id) => (
            <TileHost key={id} />
          ))}
        </div>
      </div>

      <ActivitySection
        title="Are we getting better?"
        intro={
          <>
            Two rates that should rise when FlawChess becomes more useful. The shaded band is the
            likely range (95% confidence): a change counts only when it clearly leaves the band.
            The lines show when something changed, not why.
          </>
        }
      >
        <ActivityCard title="New guests who register" data-testid="activity-card-guest-registration">
          <Note>
            Share of new guests who register within a day, by the two weeks they arrived in. Most
            who register do so in the first minutes, so this measures the first impression. The
            newest group is still filling.
          </Note>
          <ToggleGroup
            type="single"
            variant="outline"
            aria-label="Guest source filter"
            data-testid="filter-guest-source"
            value={guestSource}
            onValueChange={handleGuestSourceChange}
          >
            {GUEST_SOURCE_OPTIONS.map(({ value, label }) => (
              <ToggleGroupItem
                key={value}
                value={value}
                data-testid={`filter-guest-source-${value}`}
                className={CONTROL_HEIGHT_CLASS}
              >
                {label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <ChartHost id="c-guestreg" />
          <Note id="guestreg-releases" />
          <NumbersDetails id="t-guestreg" testId="activity-details-guest-registration" />
        </ActivityCard>
        <ActivityCard title="Registered users who come back" data-testid="activity-card-returning">
          <Note>
            Of the registered users active in one week, the share active again in the next. Only
            accounts at least 30 days old count, so a wave of new signups does not move the line.
          </Note>
          <ChartHost id="c-returning" />
          <Note id="returning-releases" />
          <NumbersDetails id="t-returning" testId="activity-details-returning" />
        </ActivityCard>
      </ActivitySection>

      <ActivitySection
        title="Active users"
        intro={
          <>
            DAU, WAU and MAU are rolling distinct-user counts ending on each day — 1, 7 and 30
            day windows.
          </>
        }
      >
        <ActivityCard title={<span id="au-title">Rolling active users</span>}>
          <Note>
            A user counts as active on a day if the API saw them at least once.
          </Note>
          <LegendHost id="au-legend" />
          <ChartHost id="c-actives" />
          <NumbersDetails id="t-actives" testId="activity-details-actives" />
        </ActivityCard>
        <ActivityCard title={<span id="growth-title">Weekly user flow</span>} data-testid="activity-card-growth">
          <Note>
            Each bar is one full week, counted back from the last complete day. Above the line:
            users active that week, split into retained (also active the week before),
            resurrected (back after at least a week away) and new (first tracked day). Below the
            line: churned, active the week before and absent this week.
          </Note>
          <LegendHost id="growth-legend" />
          <ChartHost id="c-growth" />
          <NumbersDetails id="t-growth" testId="activity-details-growth" />
        </ActivityCard>
        <ActivityCard title="New accounts per day">
          <Note>Registered signups and guest sessions created, stacked.</Note>
          <LegendHost id="su-legend" />
          <ChartHost id="c-signups" />
        </ActivityCard>
        <ActivityCard title="Do they come back?">
          <Note>
            Share of users seen again within N days of their first tracked day, split by how they
            started. A guest who registered later stays on the guest line. Only users whose
            first day leaves room for the full window are counted, so the tail is not deflated by
            recency.
          </Note>
          <LegendHost id="ret-legend" />
          <ChartHost id="c-retention" />
        </ActivityCard>
        <ActivityCard title={<span id="cohort-title">Retention by entry month</span>} data-testid="activity-card-cohort">
          <Note>
            Share of each entry month's users active in week N after their first tracked day.
            Each week is its own bucket, so a line that flattens is a group that stays. Only
            users with the whole week behind them are counted, a point needs at least 20 of
            them, and the five most recent months are shown.
          </Note>
          <LegendHost id="cohort-legend" />
          <ChartHost id="c-cohort" />
          <NumbersDetails id="t-cohort" testId="activity-details-cohort" />
        </ActivityCard>
      </ActivitySection>

      <ActivitySection
        title="Signup → import"
        intro={
          <>
            An account is worth nothing until games are in it. This is where new accounts fall out
            on the way there — and which guests decide to stay.
          </>
        }
      >
        <ActivityCard title="Conversion funnel">
          <Note>
            Every account created since tracking began, followed through an import start, at
            least one game imported, and on to a real game library.
          </Note>
          <div className="grid gap-4 lg:grid-cols-2" id="funnels">
            <div className="min-w-0">
              <h4 className="mb-2 text-sm font-medium">Registered accounts</h4>
              <ChartHost id="c-funnel-reg" />
            </div>
            <div className="min-w-0">
              <h4 className="mb-2 text-sm font-medium">Guest sessions</h4>
              <ChartHost id="c-funnel-guest" />
            </div>
          </div>
          <NumbersDetails id="t-funnel" testId="activity-details-funnel" />
        </ActivityCard>
        <ActivityCard title="Guest → registered">
          <Note>
            A guest who signs up is promoted in place: the same row keeps its games, its imports
            and its original creation date, and simply stops being a guest. That makes converters
            countable, with the caveat below.
          </Note>
          <BigNumber label="Guest → registered">
            <span className={BIG_NUMBER_VALUE_CLASS} id="conv-big"></span>
            <span className={BIG_NUMBER_DETAIL_CLASS} id="conv-exp"></span>
          </BigNumber>
          <Note>
            Both promotion paths have been counted since <span id="cav-promoted">—</span>: the
            account row is stamped with a promotion timestamp when a guest signs up with either
            Google or an email and password. Before that date only the Google path left a
            detectable mark, and the recovered rows are stamped with their signup date rather than
            their true promotion date — so the earlier part of the series is a floor, not the true
            rate, and any conversion-timing chart is only meaningful from that date forward.
          </Note>
        </ActivityCard>
      </ActivitySection>

      <ActivitySection
        title="Bot games"
        intro={<span id="bot-blurb">Games played against the FlawChess bot.</span>}
      >
        <ActivityCard title="Games per day">
          <Note>
            Regular games by result, from the human&apos;s side, with finished Sparring games on top.
            The average bot rating and the human score are those of the regular games; Sparring
            has its own cards below. Bot play is bursty: a handful of users play long sets in one
            sitting.
          </Note>
          <LegendHost id="bot-legend" />
          <ChartHost id="c-bot" />
          <NumbersDetails id="t-bot" testId="activity-details-bot" />
        </ActivityCard>
        <div className="grid gap-4 lg:grid-cols-2">
          <ActivityCard title="Which opponent do they pick?">
            <Note>
              Games by persona style, Sparring included, with the share of distinct users who tried each.
            </Note>
            <ChartHost id="c-persona" />
          </ActivityCard>
          <ActivityCard title="Human score by bot rating">
            <Note>
              Score = win + ½ draw, without Sparring games. Ratings with fewer than 10 games are dropped. The ladder holds
              except at 1700, where only 16 games have been played.
            </Note>
            <ChartHost id="c-elo" />
          </ActivityCard>
        </div>
      </ActivitySection>

      <ActivitySection
        title="Train sessions"
        intro={
          <>
            Train has three drills, Personalized Puzzles, Blunder Check and Threat Check, each with
            its own sessions, and Sparring, where a session is one game. A session is Completed, Open (still inside its window) or Abandoned
            (started, not finished, window passed). Puzzle sessions nobody started are not
            counted, because opening the Train page composes one.
          </>
        }
      >

        <ActivityCard title="Completed sessions per day by account age" data-testid="activity-card-train-tenure">
          <Note>
            Completed sessions of all three drills and finished Sparring games, split by how old the account was on the day of the
            session. A steady line carried by 30+ day accounts is a loyal core; one fed by
            accounts under 7 days old depends on new signups.
          </Note>
          <LegendHost id="train-tenure-legend" />
          <ChartHost id="c-train-tenure" />
          <NumbersDetails id="t-train-tenure" testId="activity-details-train-tenure" />
        </ActivityCard>

        <div className="space-y-4 pt-2" data-testid="activity-train-puzzles">
          <h3 className="font-brand text-lg font-semibold">Personalized Puzzles</h3>
          <ActivityCard title="Personalized Puzzles: sessions per day by outcome">
            <Note>
              Completed means every puzzle was finished. Open means the session is still inside
              its window. Abandoned means it was started but its window passed unfinished.
            </Note>
            <LegendHost id="tr-legend" />
            <ChartHost id="c-train" />
            <NumbersDetails id="t-train" testId="activity-details-train" />
          </ActivityCard>
          <ActivityCard title="Personalized Puzzles: first-session drop-off and return rate">
            <Note>
              Counts puzzle sessions only, not Blunder Check or Threat Check. Cohort: users
              whose FIRST Train session started inside the selected window. Opening the Train
              page creates a session, so the zero-solved share only counts users who pressed
              Start or Resume. A user whose first session lands near the end of the window has
              had no opportunity to return yet, so the return share is a floor for recent
              windows.
            </Note>
            <div className="grid gap-4 lg:grid-cols-2">
              <BigNumber label="First session, zero solved">
                <span className={BIG_NUMBER_VALUE_CLASS} id="trf-zero-big"></span>
                <span className={BIG_NUMBER_DETAIL_CLASS} id="trf-zero-exp"></span>
              </BigNumber>
              <BigNumber label="Returned for a 2nd completed session">
                <span className={BIG_NUMBER_VALUE_CLASS} id="trf-return-big"></span>
                <span className={BIG_NUMBER_DETAIL_CLASS} id="trf-return-exp"></span>
              </BigNumber>
            </div>
            <Note id="trf-alltime" />
          </ActivityCard>
          <div className="grid gap-4 lg:grid-cols-2">
            <ActivityCard title="Personalized Puzzles: puzzles solved per day">
              <Note>Individual drill positions attempted.</Note>
              <ChartHost id="c-solves" />
            </ActivityCard>
            <ActivityCard title="Personalized Puzzles: accuracy on solved puzzles">
              <Note>
                Share correct per day. Move = played the right move; guess = called the
                position&apos;s verdict correctly.
              </Note>
              <LegendHost id="acc-legend" />
              <ChartHost id="c-acc" />
            </ActivityCard>
          </div>
          <ActivityCard title="Personalized Puzzles: difficulty by puzzle source">
            <Note>
              All puzzles solved in the selected range, as shares of each row. An own flaw is a
              position from the solver&apos;s own game where they went wrong; a red herring is a
              position with several fine moves, taken from another player&apos;s game; a similar
              player&apos;s blunder is a blunder from another player&apos;s game at a similar
              rating; a sharp filler is a lichess puzzle, a retired source that shows only
              older solves. The source decides whose game it is, so ownership is not a
              separate split here. Good move is always the first segment, so the rows compare
              from the left edge. Rows under 20 puzzles are faded.
            </Note>
            <LegendHost id="pz-difficulty-legend" />
            <ChartHost id="c-pz-difficulty" />
            <NumbersDetails id="t-pz-difficulty" testId="activity-details-pz-difficulty" />
          </ActivityCard>
        </div>

        <div className="space-y-4 pt-2" data-testid="activity-train-blunder-check">
          <h3 className="font-brand text-lg font-semibold">Blunder Check</h3>
          <ActivityCard title="Blunder Check: sessions per day by outcome">
            <Note>
              Every session counts, because a Blunder Check session is created by pressing
              Start, not by opening the page.
            </Note>
            <LegendHost id="bc-sessions-legend" />
            <ChartHost id="c-bc-sessions" />
            <NumbersDetails id="t-bc-sessions" testId="activity-details-bc-sessions" />
          </ActivityCard>
          <div className="grid gap-4 lg:grid-cols-2">
            <ActivityCard title="Blunder Check: sequences judged per day">
              <Note>
                Sequences that ended that day, the same count the weekly leaderboard uses.
              </Note>
              <ChartHost id="c-bc-windows" />
            </ActivityCard>
            <ActivityCard title="Blunder Check: score % over time">
              <Note>Points scored over points possible, per day.</Note>
              <ChartHost id="c-bc-score" />
            </ActivityCard>
          </div>
          <ActivityCard title="Blunder Check: outcome mix per day">
            <Note>
              Cleared = a sequence with no blunder, passed as safe. Caught = the blunder was
              flagged. Missed = the blunder was let through. False alarm = a safe move was
              flagged.
            </Note>
            <LegendHost id="bc-outcome-legend" />
            <ChartHost id="c-bc-outcomes" />
          </ActivityCard>
          <ActivityCard title="Blunder Check: difficulty by sequence type and game ownership">
            <Note>
              Sequences judged in the selected range, without second and third chances at a
              missed blunder, as shares of each row. A red herring is a
              sequence with no blunder, so its success is Cleared; a blunder sequence&apos;s success
              is Caught. Own = from the solver&apos;s own game, foreign = from someone else&apos;s.
              Success is always the first segment, so the four rows compare from the left edge.
              Rows under 20 sequences are faded.
            </Note>
            <LegendHost id="bc-difficulty-legend" />
            <ChartHost id="c-bc-difficulty" />
            <NumbersDetails id="t-bc-difficulty" testId="activity-details-bc-difficulty" />
          </ActivityCard>
        </div>

        <div className="space-y-4 pt-2" data-testid="activity-train-threat-check">
          <h3 className="font-brand text-lg font-semibold">Threat Check</h3>
          <ActivityCard title="Threat Check: sessions per day by outcome">
            <Note>
              Every session somebody started. Sessions prepared in the background and not yet
              started are not counted.
            </Note>
            <LegendHost id="tc-sessions-legend" />
            <ChartHost id="c-tc-sessions" />
            <NumbersDetails id="t-tc-sessions" testId="activity-details-tc-sessions" />
          </ActivityCard>
          <div className="grid gap-4 lg:grid-cols-2">
            <ActivityCard title="Threat Check: sequences judged per day">
              <Note>
                Sequences that ended that day, the same count the weekly leaderboard uses.
              </Note>
              <ChartHost id="c-tc-windows" />
            </ActivityCard>
            <ActivityCard title="Threat Check: score % over time">
              <Note>
                Points scored over points possible, per day. Before sequences were played through
                (late December 2026) a wrong answer ended the sequence, and the questions after it
                counted as possible points.
              </Note>
              <ChartHost id="c-tc-score" />
            </ActivityCard>
          </div>
          <ActivityCard title="Threat Check: outcome mix per day">
            <Note>
              Cleared = every question of the sequence passed. The others are the first wrong
              answer of the sequence (before late December 2026 it also ended the sequence). Missed = No threat pressed on a threat. Wrong arrow = an arrow that is not
              a threat, on a position that has one. False alarm = an arrow on a position without a
              clear threat. Timeout = no answer in time.
            </Note>
            <LegendHost id="tc-outcome-legend" />
            <ChartHost id="c-tc-outcomes" />
          </ActivityCard>
          <ActivityCard title="Threat Check: difficulty by question type and game ownership">
            <Note>
              Single questions answered in the selected range, as shares of each row. Split by
              question because every sequence ends at a blunder, so there are no sequence types to
              compare. Threat = the position holds a threat, and Correct means the biggest one was
              drawn; a smaller one is its own segment. Unclear = close to a threat, so No threat
              and the right arrow both count as Correct. Own = from the solver&apos;s own game,
              foreign = from someone else&apos;s. Rows under 20 questions are faded.
            </Note>
            <LegendHost id="tc-difficulty-legend" />
            <ChartHost id="c-tc-difficulty" />
            <NumbersDetails id="t-tc-difficulty" testId="activity-details-tc-difficulty" />
          </ActivityCard>
        </div>

        <div className="space-y-4 pt-2" data-testid="activity-train-sparring">
          <h3 className="font-brand text-lg font-semibold">Sparring</h3>
          <ActivityCard title="Sparring: games per day by outcome">
            <Note>
              Won, drawn and lost games are the completed ones, which count to the daily goal.
              Abandoned = left unfinished, or resigned before move 10. A game nobody finished is
              Open on its own day and the next, then Abandoned. Finished games are also in
              &quot;Games per day&quot; of the Bot games section.
            </Note>
            <LegendHost id="sp-sessions-legend" />
            <ChartHost id="c-sp-sessions" />
            <NumbersDetails id="t-sp-sessions" testId="activity-details-sp-sessions" />
          </ActivityCard>
          <ActivityCard title="Sparring: first game and return">
            <Note>
              Players whose first Sparring game started in the selected range. Somebody who started
              recently has had little time to come back, so the return share is a floor for recent
              ranges.
            </Note>
            <div className="grid gap-4 lg:grid-cols-2">
              <BigNumber label="First game completed">
                <span className={BIG_NUMBER_VALUE_CLASS} id="sp-first-big"></span>
                <span className={BIG_NUMBER_DETAIL_CLASS} id="sp-first-exp"></span>
              </BigNumber>
              <BigNumber label="Played again on a later day">
                <span className={BIG_NUMBER_VALUE_CLASS} id="sp-return-big"></span>
                <span className={BIG_NUMBER_DETAIL_CLASS} id="sp-return-exp"></span>
              </BigNumber>
            </div>
          </ActivityCard>
          <ActivityCard title="Sparring: score % per day, overall and by check">
            <Note>
              Points scored over points possible in the games started that day. Critical moves =
              the guess and the move played after it. The blunder check has no points of its own, a
              blunder takes back what its turn earned, so its line is the share of moves that were
              no blunder. All games are scored by today&apos;s point rules, also those played before
              a change.
            </Note>
            <LegendHost id="sp-score-legend" />
            <ChartHost id="c-sp-score" />
            <NumbersDetails id="t-sp-score" testId="activity-details-sp-score" />
          </ActivityCard>
          <ActivityCard title="Sparring: score % by question type">
            <Note>
              All answers in the selected range. The percentage is the Score % of the row, in the
              last row the share of moves without a blunder. A row near 100% is too easy to tell
              players apart. If &quot;No threat&quot; is far above &quot;Threat to find&quot;,
              players press No threat too readily; the two guess rows compare the same way. Some
              points = a smaller threat, or an inaccuracy at a critical move. Rows under 20 answers
              are faded.
            </Note>
            <LegendHost id="sp-types-legend" />
            <ChartHost id="c-sp-types" />
            <NumbersDetails id="t-sp-types" testId="activity-details-sp-types" />
          </ActivityCard>
          <div className="grid gap-4 lg:grid-cols-2">
            <ActivityCard title="Sparring: games by belt threshold">
              <Note>
                Completed games by their Score %, in steps of the belt ladder. Draws and losses
                count too, but only a win earns a belt, one color per game. Only full-length games
                with all three checks on.
              </Note>
              <LegendHost id="sp-belts-legend" />
              <ChartHost id="c-sp-belts" />
            </ActivityCard>
            <ActivityCard title="Sparring: checks switched off">
              <Note>
                Share of games started with a check or the live feedback off. A check that many
                switch off asks too much or teaches too little.
              </Note>
              <ChartHost id="c-sp-switches" />
            </ActivityCard>
          </div>
        </div>
      </ActivitySection>

      <ActivitySection
        title="Imports"
        intro={
          <>
            Game imports are the first thing a new user does, so import volume tracks acquisition
            rather than habit.
          </>
        }
      >
        <div className="grid gap-4 lg:grid-cols-2">
          <ActivityCard title="Games imported per day">
            <Note>Games imported by the import jobs started that day.</Note>
            <ChartHost id="c-imports" />
          </ActivityCard>
          <ActivityCard title="Importing users per day">
            <Note>Distinct users who ran at least one import job.</Note>
            <ChartHost id="c-impusers" />
          </ActivityCard>
        </div>
      </ActivitySection>

      <ActivitySection
        title="User feedback"
        intro={
          <>
            What users wrote, with the page they were on, and the grades of Threat Check and Sparring
            that players disagree with.
          </>
        }
      >
        <ActivityCard title="Feedback" data-testid="activity-card-feedback">
          <Note>
            All feedback in the selected range, newest first. The link opens the page with your
            own account, so pages built from a user's games show yours.
          </Note>
          {/* `?? []`: a server started before this key existed keeps serving without it. */}
          {data && <FeedbackList feedback={data.feedback ?? []} />}
        </ActivityCard>
        <ActivityCard title="Disagree reports" data-testid="activity-card-disagree-reports">
          <Note>
            All reports from Threat Check solutions and Sparring game reviews in the selected range,
            newest first. The first link opens the position the player saw, the opponent having just
            moved: with Threat arrows switched on in Settings, the board also draws the threats by the
            current rules. The second link is the same board with the opponent to move again, which is
            what the rules judge, so the engine shows the threat itself. Older rules = the key may
            have changed since.
          </Note>
          {/* `?? []`: a server started before this key existed keeps serving without it. */}
          {data && <DisagreeReportList reports={data.disagree_reports ?? []} />}
        </ActivityCard>
      </ActivitySection>

      <Card as="section">
        <CardHeader as="h2">Reading this correctly</CardHeader>
        <CardBody>
          <ul className="list-disc space-y-2 pl-4 text-sm text-muted-foreground marker:text-brand-brown-light [&_b]:text-foreground">
            <li>
              <b>
                Activity tracking starts <span id="cav-start">—</span>.
              </b>{' '}
              Nothing before that date exists in <code>user_activity</code>, so MAU
              is still filling its first window at the left edge of every chart.
            </li>
            <li>
              <b>
                <span id="cav-partial">Today</span> is a partial day
              </b>{' '}
              — the last bar in every daily series is incomplete.
            </li>
            <li>
              <b>Guests are real sessions, not bots.</b> A guest row is created when someone tries
              the app without signing up; they can convert later, and the same person may appear as
              two rows.
            </li>
            <li>
              <b>A promoted guest stays in the guest funnel</b>,
              dated to when the guest session started — promotion happens in place on the same
              row, so there is no second account and no second creation date.
            </li>
            <li>
              <b>
                The funnel counts accounts created on or after <span id="cav-funnel">—</span>
              </b>{' '}
              — earlier accounts are excluded, so it measures recent accounts rather than the whole
              user base. Train is open to guests, and the Train charts above count guest and
              registered sessions together.
            </li>
            <li>
              <b>Bot games and Train sessions arrived later</b> — <span id="cav-features"></span>,
              both after activity tracking began.
            </li>
            <li>
              <b>
                Purged accounts stay in the funnel, except <span id="cav-purged-reg">—</span>{' '}
                registered and <span id="cav-purged-guest">—</span> guest sessions purged before{' '}
                <span id="cav-facts">—</span>.
              </b>{' '}
              A purge (guest 30-day cleanup, or a user deleting their games) removes the games and
              the <code>import_jobs</code> rows, but the account keeps what it
              imported, so the funnel still counts it. Before that date nothing was kept, and those
              accounts would read as "never imported".
            </li>
          </ul>
        </CardBody>
      </Card>
      <ChartTooltipBox
        id="tip"
        role="status"
        aria-live="polite"
        className="pointer-events-none absolute top-0 left-0 z-50 mt-0 w-max max-w-[calc(100%-20px)] min-w-36 opacity-0"
      />
    </main>
  );
}

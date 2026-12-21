import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';

import { apiClient } from '@/api/client';
import { LoadError } from '@/components/ui/load-error';
import type { ActivityRangeKey, ActivityStatsPayload } from '@/types/activity';

import { FeedbackList } from './FeedbackList';
import { ThreatCheckReportList } from './ThreatCheckReportList';

/** An explicit, Apply-committed start/end window. `null`
 * means the page is in preset mode, driven by `range` instead. */
interface AppliedWindow {
  start: string;
  end: string;
}

// Order matters and is load-bearing: charts.js publishes window.__fc, which
// render.js binds when its mount() runs. Every rule in styles.css is scoped
// under .activity-dash, so importing it here cannot restyle the rest of the SPA.
import './styles.css';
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
      mount(): {
        update(payload: ActivityStatsPayload): void;
        destroy(): void;
      };
    };
  }
}

const FONTS_LINK_ID = 'activity-dashboard-fonts';
const FONTS_HREF =
  'https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,800&family=Source+Sans+3:ital,wght@0,400;0,600;1,400&family=IBM+Plex+Mono:wght@400;500&display=swap';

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
 * Loads the dashboard's own three Google faces for as long as this page is
 * mounted, then removes them.
 *
 * Not a cosmetic choice: check-activity-layout.mjs measures text width via
 * MONO_CHAR_RATIO / SANS_CHAR_RATIO, calibrated against IBM Plex Mono and
 * Source Sans 3. Substituting the app's font stack would silently invalidate
 * every fit assertion the harness makes about these charts. Injecting on mount
 * rather than from the app's index.html keeps the cost off every other page.
 */
function useDashboardFonts() {
  useEffect(() => {
    if (document.getElementById(FONTS_LINK_ID)) return;
    const link = document.createElement('link');
    link.id = FONTS_LINK_ID;
    link.rel = 'stylesheet';
    link.href = FONTS_HREF;
    document.head.appendChild(link);
    return () => {
      document.getElementById(FONTS_LINK_ID)?.remove();
    };
  }, []);
}

/**
 * Superuser-only Activity Pulse page.
 *
 * React owns only the static shell, the data fetch, and the Refresh button; the
 * charts themselves are rendered imperatively by render.js. Both render.js and
 * charts.js address the DOM by id (#c-actives, #t-funnel, #conv-big, #tip, ...),
 * so renaming an id below silently drops a chart.
 *
 * Deliberately NOT wrapped in a padded or max-width container: ProtectedLayout's
 * `<main className="pb-16 sm:pb-0">` is unpadded, and the .wrap chain below
 * (plus check-activity-layout.mjs's width model) depends on that staying true.
 */
export default function ActivityPage() {
  useDashboardFonts();

  // The hosted page never polls. queryFn reads this ref instead of a
  // second variable in the query key, so "Refresh now" can force a server-side
  // cache bypass (?refresh=1) via the SAME refetch() call TanStack Query
  // already exposes, rather than a parallel fetch path.
  const forceRefreshRef = useRef(false);
  const handleRef = useRef<ReturnType<NonNullable<Window['__fcApp']>['mount']> | null>(null);

  // Range is React state and the second element of the query key (not a
  // constant single-element array), so each range gets its own cache entry.
  const [range, setRange] = useState<ActivityRangeKey>('d30');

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
    const handle = window.__fcApp?.mount() ?? null;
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

  const handleRefresh = () => {
    forceRefreshRef.current = true;
    void refetch();
  };

  const handleRangeChange = (key: ActivityRangeKey) => () => {
    setRange(key);
    // A preset click always returns to preset mode, even while a custom
    // window is showing -- otherwise the click would be a no-op (the query
    // key is still driven by `applied`, not `range`).
    setApplied(null);
  };

  const handleApplyRange = () => {
    setApplied({ start: startDate, end: endDate });
  };

  const setAudience = (aud: 'all' | 'reg' | 'guest') => () => {
    // Intentionally a no-op handler: render.js's mount() binds its own click
    // listener on these buttons and owns their aria-pressed state. React must
    // not also write that attribute — dual ownership of one attribute is the
    // bug this seam avoids. The handler exists only so the element is a real
    // button with a testid for automation.
    void aud;
  };

  return (
    <main
      data-testid="activity-page"
      className="activity-dash"
      // Switching to a not-yet-fetched range leaves `data` on the PREVIOUS
      // range until the new payload lands, so without this the old charts
      // would sit on screen looking current. styles.css dims .tiles/.card
      // while this is set; `undefined` (not `false`) so the attribute is
      // absent rather than literally "false" once the fetch settles.
      data-loading={isFetching ? 'true' : undefined}
    >
      <header className="mast">
        <div className="mast-inner">
          <div>
            <div className="rulebar" aria-hidden="true"></div>
            <div className="eyebrow">FlawChess</div>
            <h1>Activity Pulse</h1>
            <p className="sub">
              Who shows up, how often they come back, and what they do once they are here. Built
              from the <span className="mono">user_activity</span> calendar plus the
              bot-game, Train, import and signup tables.
            </p>
          </div>
          <div className="window">
            <b className="mono" id="w-range">
              &nbsp;
            </b>
            <span id="w-days">{isPending ? 'loading…' : ''}</span>
            <div className="live" id="live">
              <span className="dot" id="live-dot" aria-hidden="true"></span>
              <span id="live-text">
                {isFetching
                  ? 'refreshing…'
                  : data
                    ? `updated ${new Date(data.generated_at).toLocaleTimeString()}`
                    : 'no data'}
              </span>
              <button
                type="button"
                id="btn-refresh"
                data-testid="btn-refresh"
                onClick={handleRefresh}
                disabled={isFetching}
              >
                Refresh now
              </button>
            </div>
          </div>
        </div>
      </header>

      <div className="wrap">
        {isError && (
          <div className="banner" role="alert">
            <LoadError resource="activity stats" />
          </div>
        )}

        <div className="controls">
          <div className="seg" role="group" aria-label="Time range filter">
            <button
              type="button"
              aria-pressed={applied === null && range === 'all'}
              data-testid="filter-range-all"
              onClick={handleRangeChange('all')}
              disabled={isFetching}
            >
              All time
            </button>
            <button
              type="button"
              aria-pressed={applied === null && range === 'd90'}
              data-testid="filter-range-d90"
              onClick={handleRangeChange('d90')}
              disabled={isFetching}
            >
              90 days
            </button>
            <button
              type="button"
              aria-pressed={applied === null && range === 'd30'}
              data-testid="filter-range-d30"
              onClick={handleRangeChange('d30')}
              disabled={isFetching}
            >
              30 days
            </button>
            <button
              type="button"
              aria-pressed={applied === null && range === 'd7'}
              data-testid="filter-range-d7"
              onClick={handleRangeChange('d7')}
              disabled={isFetching}
            >
              7 days
            </button>
          </div>
          <div className="seg" role="group" aria-label="Custom date range">
            <input
              type="date"
              max={todayIso()}
              aria-label="Range start date"
              data-testid="filter-range-start"
              disabled={isFetching}
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
            <input
              type="date"
              max={todayIso()}
              aria-label="Range end date"
              data-testid="filter-range-end"
              disabled={isFetching}
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
            <button
              type="button"
              data-testid="btn-apply-range"
              onClick={handleApplyRange}
              disabled={isFetching || startDate > endDate}
            >
              Apply
            </button>
          </div>
          <span className="hint">
            Applies to every card on the page. Set both dates the same to view a single day.
          </span>
        </div>

        <div className="controls">
          <div className="seg" role="group" aria-label="Audience filter">
            <button
              type="button"
              data-aud="all"
              aria-pressed="true"
              data-testid="filter-audience-all"
              onClick={setAudience('all')}
            >
              All users
            </button>
            <button
              type="button"
              data-aud="reg"
              aria-pressed="false"
              data-testid="filter-audience-reg"
              onClick={setAudience('reg')}
            >
              Registered
            </button>
            <button
              type="button"
              data-aud="guest"
              aria-pressed="false"
              data-testid="filter-audience-guest"
              onClick={setAudience('guest')}
            >
              Guests
            </button>
          </div>
          <span className="hint">
            Filters the active-user chart. The retention chart always
            compares both cohorts.
          </span>
        </div>

        <div className="tiles" id="tiles"></div>

        <section>
          <div className="sec-head">
            <h2>Active users</h2>
            <p>
              DAU, WAU and MAU are rolling distinct-user counts ending on each day — 1, 7 and 30
              day windows.
            </p>
          </div>
          <div className="card">
            <h3 id="au-title">Rolling active users</h3>
            <p className="note">
              A user counts as active on a day if the API saw them at least once.
            </p>
            <div className="legend" id="au-legend"></div>
            <div className="chart" id="c-actives"></div>
            <details className="data">
              <summary data-testid="activity-details-actives">Show the numbers</summary>
              <div className="tblwrap" id="t-actives"></div>
            </details>
          </div>
          <div className="card" data-testid="activity-card-growth">
            <h3 id="growth-title">Weekly user flow</h3>
            <p className="note">
              Each bar is one full week, counted back from the last complete day. Above the line:
              users active that week, split into retained (also active the week before),
              resurrected (back after at least a week away) and new (first tracked day). Below the
              line: churned, active the week before and absent this week.
            </p>
            <div className="legend" id="growth-legend"></div>
            <div className="chart" id="c-growth"></div>
            <details className="data">
              <summary data-testid="activity-details-growth">Show the numbers</summary>
              <div className="tblwrap" id="t-growth"></div>
            </details>
          </div>
          <div className="card">
            <h3>New accounts per day</h3>
            <p className="note">Registered signups and guest sessions created, stacked.</p>
            <div className="legend" id="su-legend"></div>
            <div className="chart" id="c-signups"></div>
          </div>
          <div className="card">
            <h3>Do they come back?</h3>
            <p className="note">
              Share of users seen again within N days of their first tracked day. Only users whose
              first day leaves room for the full window are counted, so the tail is not deflated by
              recency.
            </p>
            <div className="legend" id="ret-legend"></div>
            <div className="chart" id="c-retention"></div>
          </div>
          <div className="card" data-testid="activity-card-cohort">
            <h3 id="cohort-title">Retention by entry month</h3>
            <p className="note">
              Share of each entry month's users active in week N after their first tracked day.
              Each week is its own bucket, so a line that flattens is a group that stays. Only
              users with the whole week behind them are counted, a point needs at least 20 of
              them, and the five most recent months are shown.
            </p>
            <div className="legend" id="cohort-legend"></div>
            <div className="chart" id="c-cohort"></div>
            <details className="data">
              <summary data-testid="activity-details-cohort">Show the numbers</summary>
              <div className="tblwrap" id="t-cohort"></div>
            </details>
          </div>
        </section>

        <section>
          <div className="sec-head">
            <h2>Signup → import</h2>
            <p>
              An account is worth nothing until games are in it. This is where new accounts fall out
              on the way there — and which guests decide to stay.
            </p>
          </div>
          <div className="card">
            <h3>Conversion funnel</h3>
            <p className="note">
              Every account created since tracking began, followed through an import start, at
              least one game imported, and on to a real game library.
            </p>
            <div className="grid2" id="funnels">
              <div>
                <div className="eyebrow" style={{ marginBottom: '10px' }}>
                  Registered accounts
                </div>
                <div className="chart" id="c-funnel-reg"></div>
              </div>
              <div>
                <div className="eyebrow" style={{ marginBottom: '10px' }}>
                  Guest sessions
                </div>
                <div className="chart" id="c-funnel-guest"></div>
              </div>
            </div>
            <details className="data">
              <summary data-testid="activity-details-funnel">Show the numbers</summary>
              <div className="tblwrap" id="t-funnel"></div>
            </details>
          </div>
          <div className="card">
            <h3>Guest → registered</h3>
            <p className="note">
              A guest who signs up is promoted in place: the same row keeps its games, its imports
              and its original creation date, and simply stops being a guest. That makes converters
              countable, with the caveat below.
            </p>
            <div className="hero">
              <span className="cap">Guest → registered</span>
              <span className="big" id="conv-big"></span>
              <span className="exp" id="conv-exp"></span>
            </div>
            <p className="note" style={{ marginTop: '12px' }}>
              Both promotion paths have been counted since <span id="cav-promoted">—</span>: the
              account row is stamped with a promotion timestamp when a guest signs up with either
              Google or an email and password. Before that date only the Google path left a
              detectable mark, and the recovered rows are stamped with their signup date rather than
              their true promotion date — so the earlier part of the series is a floor, not the true
              rate, and any conversion-timing chart is only meaningful from that date forward.
            </p>
          </div>
        </section>

        <section>
          <div className="sec-head">
            <h2>Bot games</h2>
            <p>
              <span id="bot-blurb">Games played against the FlawChess bot.</span>
            </p>
          </div>
          <div className="card">
            <h3>Games per day</h3>
            <p className="note">
              Result is from the human&apos;s side. Bot play is bursty: a handful of users play long
              sets in one sitting.
            </p>
            <div className="legend" id="bot-legend"></div>
            <div className="chart" id="c-bot"></div>
            <details className="data">
              <summary data-testid="activity-details-bot">Show the numbers</summary>
              <div className="tblwrap" id="t-bot"></div>
            </details>
          </div>
          <div className="grid2">
            <div className="card">
              <h3>Which opponent do they pick?</h3>
              <p className="note">
                Games by persona style, with the share of distinct users who tried each.
              </p>
              <div className="chart" id="c-persona"></div>
            </div>
            <div className="card">
              <h3>Human score by bot rating</h3>
              <p className="note">
                Score = win + ½ draw. Ratings with fewer than 10 games are dropped. The ladder holds
                except at 1700, where only 16 games have been played.
              </p>
              <div className="chart" id="c-elo"></div>
            </div>
          </div>
        </section>

        <section>
          <div className="sec-head">
            <h2>Train sessions</h2>
            <p>
              Train has three modes, Personalized Puzzles, Blunder Check and Threat Check, each with
              its own sessions. A session is Completed, Open (still inside its window) or Abandoned
              (started, not finished, window passed). Puzzle sessions nobody started are not
              counted, because opening the Train page composes one.
            </p>
          </div>

          <div className="card" data-testid="activity-card-train-tenure">
            <h3>Completed sessions per day by account age</h3>
            <p className="note">
              Completed sessions of all three modes, split by how old the account was on the day of the
              session. A steady line carried by 30+ day accounts is a loyal core; one fed by
              accounts under 7 days old depends on new signups.
            </p>
            <div className="legend" id="train-tenure-legend"></div>
            <div className="chart" id="c-train-tenure"></div>
            <details className="data">
              <summary data-testid="activity-details-train-tenure">Show the numbers</summary>
              <div className="tblwrap" id="t-train-tenure"></div>
            </details>
          </div>

          <div className="mode-block" data-testid="activity-train-puzzles">
            <h3 className="mode-head">Personalized Puzzles</h3>
            <div className="card">
              <h3>Personalized Puzzles: sessions per day by outcome</h3>
              <p className="note">
                Completed means every puzzle was finished. Open means the session is still inside
                its window. Abandoned means it was started but its window passed unfinished.
              </p>
              <div className="legend" id="tr-legend"></div>
              <div className="chart" id="c-train"></div>
              <details className="data">
                <summary data-testid="activity-details-train">Show the numbers</summary>
                <div className="tblwrap" id="t-train"></div>
              </details>
            </div>
            <div className="card">
              <h3>Personalized Puzzles: first-session drop-off and return rate</h3>
              <p className="note">
                Counts puzzle sessions only, not Blunder Check or Threat Check. Cohort: users
                whose FIRST Train session started inside the selected window. Opening the Train
                page creates a session, so the zero-solved share only counts users who pressed
                Start or Resume. A user whose first session lands near the end of the window has
                had no opportunity to return yet, so the return share is a floor for recent
                windows.
              </p>
              <div className="grid2">
                <div className="hero">
                  <span className="cap">First session, zero solved</span>
                  <span className="big" id="trf-zero-big"></span>
                  <span className="exp" id="trf-zero-exp"></span>
                </div>
                <div className="hero">
                  <span className="cap">Returned for a 2nd completed session</span>
                  <span className="big" id="trf-return-big"></span>
                  <span className="exp" id="trf-return-exp"></span>
                </div>
              </div>
              <p className="note" id="trf-alltime" style={{ marginTop: '12px' }}></p>
            </div>
            <div className="grid2">
              <div className="card">
                <h3>Personalized Puzzles: puzzles solved per day</h3>
                <p className="note">Individual drill positions attempted.</p>
                <div className="chart" id="c-solves"></div>
              </div>
              <div className="card">
                <h3>Personalized Puzzles: accuracy on solved puzzles</h3>
                <p className="note">
                  Share correct per day. Move = played the right move; guess = called the
                  position&apos;s verdict correctly.
                </p>
                <div className="legend" id="acc-legend"></div>
                <div className="chart" id="c-acc"></div>
              </div>
            </div>
            <div className="card">
              <h3>Personalized Puzzles: difficulty by puzzle source</h3>
              <p className="note">
                All puzzles solved in the selected range, as shares of each row. An own flaw is a
                position from the solver&apos;s own game where they went wrong; a red herring is a
                position with several fine moves, taken from another player&apos;s game; a similar
                player&apos;s blunder is a blunder from another player&apos;s game at a similar
                rating; a sharp filler is a lichess puzzle, a retired source that shows only
                older solves. The source decides whose game it is, so ownership is not a
                separate split here. Good move is always the first segment, so the rows compare
                from the left edge. Rows under 20 puzzles are faded.
              </p>
              <div className="legend" id="pz-difficulty-legend"></div>
              <div className="chart" id="c-pz-difficulty"></div>
              <details className="data">
                <summary data-testid="activity-details-pz-difficulty">Show the numbers</summary>
                <div className="tblwrap" id="t-pz-difficulty"></div>
              </details>
            </div>
          </div>

          <div className="mode-block" data-testid="activity-train-blunder-check">
            <h3 className="mode-head">Blunder Check</h3>
            <div className="card">
              <h3>Blunder Check: sessions per day by outcome</h3>
              <p className="note">
                Every session counts, because a Blunder Check session is created by pressing
                Start, not by opening the page.
              </p>
              <div className="legend" id="bc-sessions-legend"></div>
              <div className="chart" id="c-bc-sessions"></div>
              <details className="data">
                <summary data-testid="activity-details-bc-sessions">Show the numbers</summary>
                <div className="tblwrap" id="t-bc-sessions"></div>
              </details>
            </div>
            <div className="grid2">
              <div className="card">
                <h3>Blunder Check: sequences judged per day</h3>
                <p className="note">
                  Sequences that ended that day, the same count the weekly leaderboard uses.
                </p>
                <div className="chart" id="c-bc-windows"></div>
              </div>
              <div className="card">
                <h3>Blunder Check: score % over time</h3>
                <p className="note">Points scored over points possible, per day.</p>
                <div className="chart" id="c-bc-score"></div>
              </div>
            </div>
            <div className="card">
              <h3>Blunder Check: outcome mix per day</h3>
              <p className="note">
                Cleared = a sequence with no blunder, passed as safe. Caught = the blunder was
                flagged. Missed = the blunder was let through. False alarm = a safe move was
                flagged.
              </p>
              <div className="legend" id="bc-outcome-legend"></div>
              <div className="chart" id="c-bc-outcomes"></div>
            </div>
            <div className="card">
              <h3>Blunder Check: difficulty by sequence type and game ownership</h3>
              <p className="note">
                Sequences judged in the selected range, without second and third chances at a
                missed blunder, as shares of each row. A red herring is a
                sequence with no blunder, so its success is Cleared; a blunder sequence&apos;s success
                is Caught. Own = from the solver&apos;s own game, foreign = from someone else&apos;s.
                Success is always the first segment, so the four rows compare from the left edge.
                Rows under 20 sequences are faded.
              </p>
              <div className="legend" id="bc-difficulty-legend"></div>
              <div className="chart" id="c-bc-difficulty"></div>
              <details className="data">
                <summary data-testid="activity-details-bc-difficulty">Show the numbers</summary>
                <div className="tblwrap" id="t-bc-difficulty"></div>
              </details>
            </div>
          </div>

          <div className="mode-block" data-testid="activity-train-threat-check">
            <h3 className="mode-head">Threat Check</h3>
            <div className="card">
              <h3>Threat Check: sessions per day by outcome</h3>
              <p className="note">
                Every session somebody started. Sessions prepared in the background and not yet
                started are not counted.
              </p>
              <div className="legend" id="tc-sessions-legend"></div>
              <div className="chart" id="c-tc-sessions"></div>
              <details className="data">
                <summary data-testid="activity-details-tc-sessions">Show the numbers</summary>
                <div className="tblwrap" id="t-tc-sessions"></div>
              </details>
            </div>
            <div className="grid2">
              <div className="card">
                <h3>Threat Check: sequences judged per day</h3>
                <p className="note">
                  Sequences that ended that day, the same count the weekly leaderboard uses.
                </p>
                <div className="chart" id="c-tc-windows"></div>
              </div>
              <div className="card">
                <h3>Threat Check: score % over time</h3>
                <p className="note">
                  Points scored over points possible, per day. Before sequences were played through
                  (late December 2026) a wrong answer ended the sequence, and the questions after it
                  counted as possible points.
                </p>
                <div className="chart" id="c-tc-score"></div>
              </div>
            </div>
            <div className="card">
              <h3>Threat Check: outcome mix per day</h3>
              <p className="note">
                Cleared = every question of the sequence passed. The others are the first wrong
                answer of the sequence (before late December 2026 it also ended the sequence). Missed = No threat pressed on a threat. Wrong arrow = an arrow that is not
                a threat, on a position that has one. False alarm = an arrow on a position without a
                clear threat. Timeout = no answer in time.
              </p>
              <div className="legend" id="tc-outcome-legend"></div>
              <div className="chart" id="c-tc-outcomes"></div>
            </div>
            <div className="card">
              <h3>Threat Check: difficulty by question type and game ownership</h3>
              <p className="note">
                Single questions answered in the selected range, as shares of each row. Split by
                question because every sequence ends at a blunder, so there are no sequence types to
                compare. Threat = the position holds a threat, and Correct means the biggest one was
                drawn; a smaller one is its own segment. Unclear = close to a threat, so No threat
                and the right arrow both count as Correct. Own = from the solver&apos;s own game,
                foreign = from someone else&apos;s. Rows under 20 questions are faded.
              </p>
              <div className="legend" id="tc-difficulty-legend"></div>
              <div className="chart" id="c-tc-difficulty"></div>
              <details className="data">
                <summary data-testid="activity-details-tc-difficulty">Show the numbers</summary>
                <div className="tblwrap" id="t-tc-difficulty"></div>
              </details>
            </div>
            <div className="card" data-testid="activity-card-tc-reports">
              <h3>Threat Check: Disagree? reports</h3>
              <p className="note">
                All reports in the selected range, newest first. The first link opens the position
                the solver saw, the opponent having just moved: with Threat arrows switched on in
                Settings, the board also draws the threats by the current rules. The second link is
                the same board with the opponent to move again, which is what the rules judge, so
                the engine shows the threat itself. Older rules = the key may have changed since.
              </p>
              {/* `?? []`: a server started before this key existed keeps serving without it. */}
              {data && <ThreatCheckReportList reports={data.threat_check_reports ?? []} />}
            </div>
          </div>
        </section>

        <section>
          <div className="sec-head">
            <h2>Imports</h2>
            <p>
              Game imports are the first thing a new user does, so import volume tracks acquisition
              rather than habit.
            </p>
          </div>
          <div className="grid2">
            <div className="card">
              <h3>Games imported per day</h3>
              <p className="note">Games imported by the import jobs started that day.</p>
              <div className="chart" id="c-imports"></div>
            </div>
            <div className="card">
              <h3>Importing users per day</h3>
              <p className="note">Distinct users who ran at least one import job.</p>
              <div className="chart" id="c-impusers"></div>
            </div>
          </div>
        </section>

        <section>
          <div className="sec-head">
            <h2>User feedback</h2>
            <p>What users wrote, and the page they were on when they wrote it.</p>
          </div>
          <div className="card" data-testid="activity-card-feedback">
            <h3>Feedback</h3>
            <p className="note">
              All feedback in the selected range, newest first. The link opens the page with your
              own account, so pages built from a user's games show yours.
            </p>
            {/* `?? []`: a server started before this key existed keeps serving without it. */}
            {data && <FeedbackList feedback={data.feedback ?? []} />}
          </div>
        </section>

        <footer>
          <div className="eyebrow">Reading this correctly</div>
          <ul className="caveats">
            <li>
              <b>
                Activity tracking starts <span id="cav-start">—</span>.
              </b>{' '}
              Nothing before that date exists in <span className="mono">user_activity</span>, so MAU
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
              the <span className="mono">import_jobs</span> rows, but the account keeps what it
              imported, so the funnel still counts it. Before that date nothing was kept, and those
              accounts would read as "never imported".
            </li>
          </ul>
        </footer>
      </div>
      <div className="tip" id="tip" role="status" aria-live="polite"></div>
    </main>
  );
}

# Frontend Rules

Rules specific to `frontend/` (React 19 + TypeScript + Vite 8, react-chessboard 5.x, chess.js, TanStack Query, Tailwind CSS). Shared cross-stack rules (no magic numbers, type safety, function size limits, communication style) live in the root `CLAUDE.md`.

## Code Style & Safety

- **Theme constants in theme.ts** — all theme-relevant color constants (WDL colors, gauge zone colors, glass overlays, opacity factors) must be defined in `frontend/src/lib/theme.ts` and imported from there. Never hard-code color values that have semantic meaning (win/loss/draw, danger/warning/success, muted states) directly in components.
- **Seven app themes** (Classic, Chess Clock, Pawn of Exile, id `exile`, Steampunk Library, id `old-library`, and the light ones Frozen Lake, Zen Garden and FlawChess Valley, `lib/appTheme.ts`, picked in Settings) — a color that differs between them is a CSS variable with a value in EVERY theme block of `index.css`, or, if it only depends on dark or light, in the two mode blocks after them; its `theme.ts` constant is `'var(--…)'`, which works in `style` and SVG attributes but cannot be parsed in JS. `<html>` keeps `class="dark"` in all themes, and the light ones only switch the `dark:` utilities off, so never assume a dark surface: a veil over a surface is `bg-tint/10` or `oklch(var(--tint) / 0.1)`, never `bg-white/10`, and win, draw, loss, warning and severity colors used as text are the `-ink` ones (`text-win-ink`, `SEV_MISTAKE_INK`). Text on a `bg-brand-brown` fill is `text-brand-foreground`, never `text-white`. A page's own root is `bg-page`, not `bg-background` (every theme paints the page on `body`; Classic's picture shows only in the app, `.app-page`, and on the homepage, `.home-page`, from 1024 px up; below 1240 px the homepage has its own, `menders-hero.webp`, laid out around the hero's logo, `.home-hero`); a theme's frame around the board reaches exactly `--board-rim` out, the room `ChessBoard` keeps for it inside its own box, so a board size in page code always includes the frame; a new board needs `<BoardBackdrop>` and `useBoardPieces()`, tints its squares with `squareHighlightStyle(color)` (every theme but Classic draws its own mark in that color) and draws its arrows with `useArrowLook()` and `<ThemedArrow>`, or a plain `<path>` in Classic (whatever the look, the arrow's color fills most of it, because the color carries the meaning); a bot's name or picture is rendered from `useThemedPersona(persona)`, while stored data keeps the registry name. Exile sets `CardHeader` text in small capitals, so a chess move in a header needs the `keep-case` class. Instruments (evaluation bars, result bars, meters, sliders, switches, progress bars, the countdown ring) get their material in the "Instruments" block of `index.css`, laid over a color that keeps its meaning: a new stacked result bar takes the class `result-bar` and `GLASS_OVERLAY`, a new track with a dot `meter-track` and `meter-dot`. A clock or accuracy readout in a side's color goes through `<LcdDigits>` (Chess Clock's seven-segment digits; its font has only `0-9 : . - %`). The slow motion beside the page (snow, dust, a leaf) is `<ThemeMotion>`, CSS only, and so are the moving parts of the corner pictures (`.theme-corner`), except the Steampunk Library's hourglass (`<Hourglass>`, sand simulated on a small canvas): a page narrower or wider than the usual `max-w-7xl` tells it with `leaves-side-room` or `wide-page`, so that nothing moves behind its text. The art of a theme comes from `scripts/gen_<theme>_theme_art.py`; the scene behind the page is path traced from `scripts/theme_shaders/*.glsl`, darkened behind the content column by the veil in `body::before`, and listed in `PAGE_ART` (`lib/themePortal.ts`), which loads it before the theme's entrance. FlawChess Valley's pictures come from the image model of the bot portraits instead: masters and prompts in `assets/themes-source/flawchess-valley`. Which themes to check after a UI change: Classic and one light theme always; the others when a shared component (`components/ui`, cards, headings, nav), the board or colors changed. All but Classic are finished novelties: a new feature gets no version of its own for them, the standard look with the theme's variables is enough.
- **`noUncheckedIndexedAccess` is enabled** — every array/Record index access returns `T | undefined`. Narrow before use: assign to a local and check (`const val = arr[i]; if (val) { ... }`), use `!` when the index is provably in bounds, or `?? fallback` for Records. Never use `// @ts-ignore` to suppress these.
- **Knip runs in CI** — `npm run knip` detects dead exports and unused dependencies; CI fails if it finds issues. When removing a feature, also remove its exports. When adding exports, ensure they're actually imported somewhere.
- **`max-depth` (4) gates `npm run lint`** — the only hard complexity rule, enforced at `error`. Fix a new breach rather than baselining it. Cognitive complexity is report-only via `npm run lint:cognitive`.
- **`npm run lint` and `npm test` do not type-check** — run `npm run build` (`tsc -b` + vite) before integrating a change to shared types or property access. `tsc -b` skips test files, so after changing a wire type also grep `__tests__` for its fixtures.
- **Vitest runs on the `vmForks` pool**, where `window.location` cannot be redefined ("Cannot redefine property: location"). A test file that has to replace it goes into `DEFAULT_POOL_TEST_FILES` in `vite.config.ts`.
- **Minimum font size is `text-sm`** — never use `text-xs` (or smaller) in new code. Even for badges, captions, metadata, footnotes, and "supporting" labels — `text-sm` is the floor. Sub-`text-sm` becomes unreadable on real devices and at high DPI. If a row feels too dense at `text-sm`, fix the layout (more whitespace, fewer columns, shorter labels), don't shrink the type. Applies to all Tailwind utilities (`text-xs`, raw `font-size` < 14px, `[font-size:0.75rem]`, etc.) and to UI copy on both desktop and mobile.
  - **Exception: hover/tap-activated info tooltips** (Radix popover bodies with the HelpCircle trigger pattern — `MetricStatPopover`, `ScoreConfidenceTooltip`, `EvalConfidenceTooltip`, `AchievableScorePopover`, etc.) may use `text-xs`; these are short, transient, opt-in surfaces where denser text reads as a visual aside rather than primary content.

## Layout Targets (phones & foldables)

Every page must work well on the screens below. Reference foldable: Samsung Galaxy Z Fold8 (device scale 2.625). Progress per page: `docs/mobile-foldable-layout.md`; update its checkboxes with every layout change.

**DevTools device presets are too tall: they give the page the whole screen.** On a real device the OS keeps a status bar at the top and a navigation bar or taskbar at the bottom (Fold8, both screens: about 41px + 47px), and a browser tab loses its toolbar on top of that. A layout that just fits a preset is cut off on the device. **Always check at the usable height**, the installed-PWA size below (CSS px):

| Target | DevTools preset (full screen) | Check at (usable) | Frame |
|---|---|---|---|
| Phone, portrait (minimum: iPhone SE) | 375x667 | 375x647, and 375x553 in Safari | phone |
| Fold cover screen, portrait | 475x751 | 475x663 (measured) | phone |
| Fold inner screen, portrait | 704x933 | 704x845 | phone |
| Fold inner screen, landscape | 933x704 | 933x617 (measured) | phone, two columns on board pages |
| Fold with a larger display zoom (scale 3) | 416x657, 616x816, 816x616 | 416x569, 616x728, 816x528 | same as above |
| Desktop | | 1280x800 and up | desktop |

- The measured rows come from device screenshots and reproduce them in an iframe (rest: same 88px OS bars). To re-measure, compare a known CSS distance, e.g. the 28px move rows, with the screenshot.
- The OS bars sit outside the web view, so `env(safe-area-inset-*)` does not report them and CSS cannot subtract them. Size against the real viewport (`dvh`/`svh`, `useFitBoardToViewport`, measured boxes), never against a preset's height.
- Usable heights land near 560px, the `short:` threshold meant for phones held sideways. Check that `short:` rules do the right thing at 816x528 and 375x553.
- Slots that appear and disappear (bubble lines, the Analysis move-info strip) need their height reserved in a height-fitted board's budget as a fixed amount, so the board doesn't resize between moves. Growth beyond the reserve may come out of a neighbour instead: the move-info strip's phone reserve is its one-row height (`EXPLAIN_BAR_PX`), and its Best / Punish row only changes how many move rows show (Phase 270 D-13).

Not targets: phones and the cover screen in landscape. They must stay usable (nothing unreachable), but need no optimization.

- **The phone frame runs below `lg` (1024px) in both orientations**: bottom bar instead of the desktop nav header, phone text sizes (see `index.css`). Switch between phone and desktop layouts at `lg`, not `sm`/`md`, so unfolding or rotating never mixes the two frames. Some older pages still split at `md`.
- **Touch sizes follow the phone frame**: a control that is touch-sized on phones (`h-11`, `h-12`, `min-h-11`, a `before:` tap area) shrinks to its compact desktop size at `lg:`, never `sm:`/`md:`, so foldables keep the large targets. Reuse `components/train/buttonStyles.ts` and `components/bots/chipStyles.ts`.
- **Board pages go side by side in landscape below `lg`**: board left and sized to the screen height, everything else on the right, with the side column growing into the spare width. Use the `trainside:` variant and its JS twins in `hooks/useIsDesktop.ts` (`useIsTrainSideLayout`, `useIsTrainSideBand`); fit the board with `useFitBoardToViewport`. Don't add a new breakpoint.
- **Full-height board screens drop the header** (Analysis, Openings, bot game, Train drills) and must not scroll just to reach the board, a clock or an action. Back, Settings and secondary board tools move into a **More** button (three vertical dots, upward menu) in the last column of the bottom bar, e.g. `AnalysisMoreMenu`, `BotGameMoreMenu`. Primary actions stay in the bar itself.
- **Scrolling pages**: Library, Endgames, Train and the Bots list have no header below `lg` (`HEADERLESS_ROUTES` in `App.tsx`); Admin and Activity keep it. Keep or drop it case by case. Ask, don't decide alone.
- **Clear the fixed bottom bar once.** `main` already adds `pb-16` for it, so account for that before adding page padding, include the safe-area inset (`pb-safe*`), and make sure nothing interactive sits under the bar.
- **Dialogs and fixed screens fit the foldable in landscape without scrolling** (933x617 and 816x528): everything in a dialog, drawer or setup screen, above all its primary button, is in sight when it opens. `max-h` with `overflow-y-auto` is only the safety net, not a pass. If one column is too tall, go wider with two columns (`trainside:max-lg:`, example `PersonaDetailSurface`) before shrinking text or touch targets. Pages and lists that are long by nature may scroll.
- **Measure the tallest case, not a sample**: the longest text, every optional line showing (warnings, errors, hints), and Pawn of Exile and FlawChess Valley (a quote on every bot) and Zen Garden (12px dialog frame) next to Classic. `scrollHeight - clientHeight` of the dialog must be 0.
- **Verify in the browser**, not only in tests: same-origin iframes at the usable sizes above (`resize_window` is unreliable). Check horizontal overflow, page scroll height and what the bottom bar covers.

## UI & Components

- **Mobile friendly UI** — use responsive design patterns (Tailwind breakpoints, flexible layouts) so all pages and components work well on small screens.
- **Always apply changes to mobile too** — when modifying a component with separate desktop and mobile sections (e.g. Openings page sidebar vs mobile drawer), apply the same change to both unless the change is desktop-specific by nature. Search for duplicated markup before considering a change complete. Includes styling (button variants, colors), adding/removing UI elements (info popovers, icons), and behavior.
- **Primary vs secondary buttons** — the look lives in the `Button` variants (`components/ui/button.tsx`); never hand-roll button colors with `className`/`bg-*`. Primary = `variant="default"` (solid brand brown, the single high-emphasis CTA). Secondary = `variant="brand-outline"` (brown outline; Save/Suggest, Reset Filters). Do NOT use `variant="secondary"` for secondary actions — it's reserved for neutral gray chips/toggles. When a user says "secondary button", they mean `brand-outline`.

## Error Handling & Sentry

Sentry is initialized in `frontend/src/instrument.ts`. Dashboard: https://flawchess.sentry.io

- **Global TanStack Query errors** are already captured in `frontend/src/lib/queryClient.ts` via `QueryCache.onError` and `MutationCache.onError`. Do NOT add duplicate `Sentry.captureException()` in components using `useQuery`/`useMutation`.
- **Manual fetch/axios calls in catch blocks** (auth forms, direct API calls outside TanStack Query) MUST call `Sentry.captureException(error, { tags: { source: '...' } })`.
- **Skip expected failures** — e.g. checking if Google OAuth is available (`.catch(() => setGoogleAvailable(false))`) is expected to fail in dev.
- **Always handle `isError` in data-loading ternary chains** — every `useQuery` result rendered with a loading/data/empty chain must include an `isError` branch showing "Failed to load [X]. Something went wrong. Please try again in a moment." Never let errors fall through to empty-state messages like "No games imported yet" — this misleads users into thinking they have no data when the API simply failed.

## Umami analytics (outbound links, feature events, identity)

### Outbound links

Umami does **not** track outbound clicks automatically. Every `<a>` leaving flawchess.com (including `mailto:`) needs an explicit `data-umami-event` attribute, otherwise the click is invisible:

```tsx
<a href={gameUrl} data-umami-event="outbound-platform-game" data-umami-event-platform={game.platform} target="_blank" rel="noopener noreferrer">
```

- **Naming**: `outbound-<destination>`, kebab-case. Reuse the same name for the same destination across pages so totals aggregate (`outbound-github`, `outbound-support-email`).
- **Many low-value links of one kind** (the Home acknowledgements list) share one event name plus a `data-umami-event-<prop>` attribute for the specific target, so the dashboard shows one row with a breakdown instead of a dozen near-zero rows.
- Events land in the **app** Umami site (`0ca19960-…`, tag in `frontend/index.html`), separate from the stories site. Only fires on `flawchess.com` because of `data-domains`, so localhost clicks are never recorded.
- Dynamically rendered links (game cards) need no extra wiring: the tracker observes DOM mutations and binds new elements.
- **Never put `data-umami-event` on an internal react-router `<Link>`.** On an `<a href>` without `target="_blank"` the tracker calls `preventDefault()` then assigns `location.href` itself, downgrading a client-side navigation into a full page reload. For internal links call `trackEvent()` from `frontend/src/lib/analytics.ts` in `onClick` instead; the attribute is only for `<button>` elements and outbound `target="_blank"` links.
- Track only what the browser knows and the database cannot. Signups, imports, analysis runs, train guesses and bookmark saves already live in the database and must not be duplicated as events. Since Phase 229 every authenticated session (guests included) is identified with `users.id` as the Umami `distinct_id`, so Umami behavior joins to those rows instead of duplicating them.

### Feature events

Every new user-facing feature ships with its event in the same change, through the typed `trackFeature` registry in `frontend/src/lib/analytics.ts`. Free-form events are a build error by design.

- **Register first.** Add the target (and its value union) to `FeatureEventMap` and its const arrays in `analytics.ts`, then call `trackFeature(name, props)` from the user-initiated handler. Never from a `useEffect` on a value, and never on mount or state restore (D-03): that fires without a user action. The one exception is `MobileFilterDrawer`, whose open-transition effect is safe only because every parent opens it from a tap; never open a drawer programmatically without moving its tracking into the trigger handler.
- **Enumerated literals only (D-04).** Values are literal unions. Never a FEN, username, opening name, game or bookmark id, or free text.
- **Reuse the 9 verbs** (`tab-switch`, `toggle`, `filter-change`, `option-change`, `board-tool`, `popover-open`, `panel-open`, `action`, `nav-click`) instead of adding a new event name. Never rename an existing event name or target: a rename splits the Umami history (D-01).
- **Popovers and panels.** Explanation popovers use `useTrackedPopoverOpen`, open-state panels use `useTrackedOpen`. An `InfoPopover` `testId` becomes the `popover-open` target via `popoverTargetFromTestId`, which only strips numeric segments, per-TC segments after `tc`/`card` (one row per explanation, not per time control) and view suffixes, so never interpolate a non-numeric free value (SAN, FEN, name, opening) into an `InfoPopover` `testId`.
- **Sliders** track in `onValueCommit` through `useDebouncedTrackFeature` (one event per adjustment burst, final value), never on every change. Radix commits on every keyboard step, so direct `trackFeature` in the commit handler sends one event per arrow press. Never debounce `onValueChange`: it drives the engines.
- **Skip what the URL or database already says.** URL-routed tabs need no event (their pageview covers it, D-02). Skip high-frequency interactions such as move stepping, piece drag and chart scrubbing (D-06). A handler whose whole effect creates a row (train retry, bookmark save) stays un-evented because the row is DB-known, but settings rows overwritten in place (import settings, train schedule, reminder and privacy toggles) do get an event, since the table keeps only the latest value and change history and switch-offs would otherwise be lost.
- **Excluded routes.** `/admin`, `/activity` and auth flows send nothing; `trackFeature` enforces it (D-14).
- Legacy events (`signup-cta`, `import-cta`, `guest-start`, `pwa-*`, `settings-*`, `engine-gate-*`, `outbound-*`) keep `trackEvent` and their names (D-05).

### Identity

`main.tsx` identifies at boot from the `auth_token` JWT `sub` (`identifyFromStoredToken`), and `ProtectedLayout` re-identifies with the account tag (guest or registered). Impersonation tokens never identify. Logout's full-page navigation is the identity reset (Umami v3 has no reset API), so keep it a hard navigation, not a client-side route change.

## Browser Automation Rules

These keep the UI compatible with the Claude Chrome extension and other automated testing tools. Required on all new frontend code:

1. **`data-testid` on every interactive element** — buttons, links, inputs, select triggers, toggle items, collapsible triggers. Kebab-case, component-prefixed: `data-testid="btn-import"`, `data-testid="nav-bookmarks"`, `data-testid="filter-time-control-bullet"`.
2. **Semantic HTML** — `<button>` for clickable non-link elements, `<a>` for navigation, `<nav>` for navigation regions, `<main>` for page content, `<form>` for data entry. Never `<div onClick>` or `<span onClick>`.
3. **ARIA labels on icon-only buttons** — any button without visible text needs `aria-label`. Example: `<Button aria-label="Flip board" data-testid="board-btn-flip">`.
4. **Major layout containers** — page containers, section headings, and modal dialogs need `data-testid`. Example: `data-testid="dashboard-page"`, `data-testid="import-modal"`.
5. **Chess board** — the container must have `data-testid="chessboard"` and the `id="chessboard"` option set (generates stable square IDs like `chessboard-square-e4`). Board moves must support both drag-drop and click-to-click (two clicks: source then target).

**Naming convention:**
- `btn-{action}` — standalone action buttons
- `nav-{page}` — navigation links
- `filter-{name}` — filter controls
- `board-btn-{action}` — board control buttons
- `{component}-{element}-{id?}` — dynamic elements (e.g. `bookmark-card-3`)
- `square-{coord}` — chess squares (e.g. `square-e4`)

/**
 * Centralized theme constants.
 * Board square colors, primary accent colors, WDL colors, semantic zone colors, etc.
 * — single source of truth so branding changes only need one edit.
 *
 * A `var(--…)` value differs between the app themes (lib/appTheme.ts); its values live in
 * index.css. Such a constant works in `style` and in SVG attributes, but not where JS parses
 * the color.
 */

// Board square colors (classic: warm wood tones)
export const BOARD_DARK_SQUARE = 'var(--board-dark)';
export const BOARD_LIGHT_SQUARE = 'var(--board-light)';
/** The board resize grip's lines (Phase 268): dark enough to read on the light corner square. */
export const BOARD_RESIZE_GRIP_COLOR = 'var(--board-grip)';
/** The translucent circle behind the grip while hovered or dragged (lichess look). */
export const BOARD_RESIZE_GRIP_HOVER_BG = 'var(--board-grip-hover)';

// Square fills. Apart from the two colors above, which are also the coordinate ink on the opposite
// square: the Exile theme's squares are see-through (components/board/BoardBackdrop.tsx).
export const darkSquareStyle = { backgroundColor: 'var(--board-dark-fill)' } as const;
export const lightSquareStyle = { backgroundColor: 'var(--board-light-fill)' } as const;

// Move from/to square highlight (translucent yellow) — shared by the Openings
// ChessBoard last-move highlight and the Library eval-chart MiniBoard scrub.
export const MOVE_HIGHLIGHT_SQUARE = 'rgba(255, 255, 0, 0.35)';
/** The square of the piece picked up by click-to-move: the same yellow, stronger. */
export const SELECTED_SQUARE_HIGHLIGHT = 'rgba(255, 255, 0, 0.5)';

/** A highlighted square's fill, with the color as a CSS variable too: see squareHighlightStyle. */
export type SquareHighlightStyle = { backgroundColor: string; '--square-highlight': string };

/**
 * Tints a whole square. Every board highlight goes through here: in every theme but Classic, index.css
 * finds the variable and draws the theme's own mark in that color (a glow, a ring of ink) instead of the
 * flat square.
 */
export function squareHighlightStyle(color: string): SquareHighlightStyle {
  return { backgroundColor: color, '--square-highlight': color };
}

// Analysis-board last-move overlay, colored by the played move's severity:
// red blunder, orange mistake, yellow inaccuracy
// (the shared MOVE_HIGHLIGHT_SQUARE), green for a clean move. Same hues as the
// SEV_* palette at the 0.35 alpha of the legacy yellow so all four read evenly.
export const MOVE_HIGHLIGHT_BLUNDER = 'oklch(0.58 0.19 25 / 0.35)';
export const MOVE_HIGHLIGHT_MISTAKE = 'oklch(0.70 0.16 55 / 0.35)';
export const MOVE_HIGHLIGHT_GOOD = 'oklch(0.55 0.16 145 / 0.35)';
// The played move's from/to tint by flaw severity, on every board that marks a flaw (Flaw
// card, Archive card, Games card, analysis board): inaccuracy keeps the plain yellow.
// Phase 279 folded the four copies of this map into this one.
export const MOVE_HIGHLIGHT_SEVERITY: Record<FlawSeverity, string> = {
  blunder: MOVE_HIGHLIGHT_BLUNDER,
  mistake: MOVE_HIGHLIGHT_MISTAKE,
  inaccuracy: MOVE_HIGHLIGHT_SQUARE,
};
// Gem/great last-move square highlight — the badge accent hues (MAIA_ACCENT
// violet / GREAT_ACCENT blue) at the same 0.35 alpha as the severity/good
// highlights above, so a scrubbed gem/great move's squares read in its own
// badge color instead of the generic "clean move" green.
export const MOVE_HIGHLIGHT_GEM = 'oklch(0.58 0.20 290 / 0.35)';
export const MOVE_HIGHLIGHT_GREAT = 'oklch(0.58 0.18 220 / 0.35)';
// Engine-line last-move square highlight (Train reveal stepping):
// the engine-pointer blue (BEST_MOVE_ARROW's hue) at the same 0.35 alpha as
// the other MOVE_HIGHLIGHT_* overlays, so a stepped engine move's squares
// read as "engine line", not as a played-move verdict color.
export const MOVE_HIGHLIGHT_BEST = 'rgba(37, 99, 235, 0.35)';

// WDL colors — used in all win/draw/loss visualizations
// Richer base colors; the glass overlay softens them visually when applied
export const WDL_WIN = 'oklch(0.50 0.14 145)';
export const WDL_DRAW = 'oklch(0.60 0.02 260)';
export const WDL_LOSS = 'oklch(0.50 0.15 25)';

// Celebration confetti palette — a mixed, festive set for the bot-win confetti
// burst. MUST be plain hex: canvas-confetti parses colors by
// stripping every non-hex char from the string, so oklch()/named colors are
// silently mangled into muddy browns (its hexToRgb only understands hex). Kept
// here so the celebration palette lives with the other colors, not hardcoded at
// the call site. Bright green + gold + amber + blue + pink + violet so the burst
// reads as a rainbow celebration rather than a single flat hue.
export const CONFETTI_COLORS = [
  '#22C55E', // green (win)
  '#FFD700', // gold
  '#FF9E1B', // amber
  '#3B9EFF', // blue
  '#FF5DA2', // pink
  '#A970FF', // violet
];

// Solid WDL accent borders (e.g. game card left edges).
// Matched to the strength/weakness card severity palette in arrowColor.ts.
export const WDL_BORDER_WIN = '#036C22';
export const WDL_BORDER_DRAW = '#6B7280';
export const WDL_BORDER_LOSS = '#9E2020';

// Severity colors (B/M/I — flaw stats panel and library game cards)
export const SEV_BLUNDER = 'var(--sev-blunder)';
export const SEV_MISTAKE = 'var(--sev-mistake)';
export const SEV_INACCURACY = 'var(--sev-inaccuracy)';
// The same as text: orange and yellow letters cannot be read on a light theme's cards.
export const SEV_MISTAKE_INK = 'var(--sev-mistake-ink)';
export const SEV_INACCURACY_INK = 'var(--sev-inaccuracy-ink)';

// Severity pill composites — the same oklch hues at 14% (background) and 30%
// (border) alpha. Shared by the severity count badges (SeverityBadge) and the
// severity filter toggles (FlawFilterControl) so both read as one colored pill.
export const SEV_BLUNDER_BG = 'oklch(0.58 0.19 25 / 0.14)';
export const SEV_MISTAKE_BG = 'oklch(0.70 0.16 55 / 0.14)';
export const SEV_INACCURACY_BG = 'oklch(0.82 0.13 95 / 0.14)';
export const SEV_BLUNDER_BORDER = 'oklch(0.58 0.19 25 / 0.30)';
export const SEV_MISTAKE_BORDER = 'oklch(0.70 0.16 55 / 0.30)';
export const SEV_INACCURACY_BORDER = 'oklch(0.82 0.13 95 / 0.30)';

// Eval chart area fill and line colors (EvalChart.tsx).
// White-ahead region (above midline) = lighter grey; black-ahead region
// (below midline) = dark grey, mirroring the white/black pieces.
export const EVAL_CHART_AREA_WHITE_AHEAD = 'var(--side-white)';
export const EVAL_CHART_AREA_BLACK_AHEAD = 'var(--side-black)';

// EvalBar semantic re-exports (EvalBar.tsx).
// The analysis board's vertical centipawn bar shares the same palette as the
// eval chart: white-ahead fill on top, black-ahead fill on bottom.
export const EVAL_BAR_WHITE = EVAL_CHART_AREA_WHITE_AHEAD;
export const EVAL_BAR_BLACK = EVAL_CHART_AREA_BLACK_AHEAD;

// Side-identity swatches in the MoveStats accuracy pills. Matched to how the
// game-card header glyphs read (■ in near-white foreground text, □ showing the
// dark charcoal band through its outline) — deliberately stronger than the
// softer eval-bar greys so the swatch pops on the same-colored pill.
export const SIDE_SWATCH_WHITE = 'oklch(0.985 0 0)';
export const SIDE_SWATCH_BLACK = 'var(--swatch-black)';

// MaiaMoveQualityBar's text on its light and dark segments. The segments keep their colors in
// every theme, so the dark ink stays dark on the light themes too. PURE_WHITE is not
// SIDE_SWATCH_WHITE above, which is a slightly different off-white.
export const SEGMENT_INK = 'var(--segment-ink)';
export const PURE_WHITE = '#ffffff';

// Analysis eval-bar source accents. The two bars flanking the
// analysis board are color-coded by their source so the pair is legible at a
// glance: Stockfish (blue) on the right, Maia human-model (red) on the left. The
// accent tints the bar's advantage fill + frame, the source's card-header caption,
// and the small "SF"/"Maia" cap rendered above each bar.
export const STOCKFISH_ACCENT = 'var(--stockfish-accent)'; // blue
// Violet (not red): red/orange/yellow read as move-quality severity, green is the
// should-have-played arrow, and blue is Stockfish and the allowed tactic: violet sits in
// an open hue gap and reads as a distinct "human" identity.
export const MAIA_ACCENT = 'var(--maia-accent)'; // violet
// Gem-tier pill background — same hue as MAIA_ACCENT at the
// same 14% alpha as the SEV_*_BG severity-pill composites, for the "has gem"
// Library filter toggle (FlawFilterControl) to read as one colored pill family
// with the severity/tag toggles it sits alongside.
export const MAIA_ACCENT_BG = 'oklch(0.58 0.20 290 / 0.14)';
// Great-move corner-marker identity color. The
// "great" tier sits one step below gem in the maia_prob band (0.30, 0.70] —
// a distinct blue hue (not gem's violet 290, not Stockfish's 255, not the
// desaturated Book blue 250) so all four board-marker identities read apart
// even though three share the "cool" family. Hue 220 + a higher chroma than
// Book's 0.04 keeps it legible as an alert-tier badge, not a muted context
// marker.
export const GREAT_ACCENT = 'var(--great-accent)'; // blue
// Great-tier pill background — same hue as GREAT_ACCENT, same 14% alpha
// convention as MAIA_ACCENT_BG/SEV_*_BG, for the "has great" Library filter toggle.
export const GREAT_ACCENT_BG = 'oklch(0.58 0.18 220 / 0.14)';
// FlawChess Engine source accent. Tints
// the FlawChessEngineLines card frame + header caption + "FC" eval-bar fill/cap —
// the third source alongside Stockfish (blue) and Maia (violet). Gold/amber (not the
// app's brand brown) gives the house engine a warm identity that's clearly distinct
// from Stockfish's cold blue and doesn't collide with the brand-brown primary UI.
// Rendered as colored text/elements on the dark card, so a bright gold is legible.
export const FLAWCHESS_ENGINE_ACCENT = 'var(--flawchess-accent)'; // gold/amber
// Train "Flaw fixed" mastery look. Bronze border + halo, identical to the homepage
// feature-card treatment (Home.tsx) so it reads as the same "brand glow". The soft
// variant is for the Archive's Mastered grid: the full 24px halo is built for one
// moment on screen, and on every card in a grid the halos bleed into each other.
export const FLAW_FIXED_GLOW =
  'border border-[rgb(var(--brand-glow)/0.85)] shadow-[0_0_24px_rgb(var(--brand-glow)/0.35)]';
export const FLAW_FIXED_GLOW_SOFT =
  'border border-[rgb(var(--brand-glow)/0.85)] shadow-[0_0_16px_rgb(var(--brand-glow)/0.3)]';
// Solid FlawChess primary badge: the fill of
// the first (best) line's practical-score badge and the terminal-position badge. It is
// the board arrow's gold (FLAWCHESS_ENGINE_ARROW) so badge and arrow
// match; white text is only ~2.5:1 on it, so FlawChess badges use DARK text (~7:1).
// Every later line fades from it with its practical-score drop (flawChessSecondaryBadgeColor).
export const FLAWCHESS_ENGINE_BADGE_PRIMARY = 'rgb(213, 152, 0)';
// Book/opening-theory corner-marker identity color.
// Chroma 0.04 is deliberately the LOWEST of any corner-marker hue (gem 0.20,
// Stockfish 0.16, FlawChess 0.14, severities 0.13-0.19), so the book badge
// visually recedes behind every alert/insight badge — it marks context
// ("this ply is opening theory"), not a signal worth alarm. Hue 250 sits in
// the cool-blue family without colliding with Stockfish's 255. Reserved
// EXCLUSIVELY for the book/opening-theory marker family (BookIcon +
// boardMarkers's book branch) — never reuse as a general-purpose muted blue.
export const BOOK_MARKER_COLOR = 'oklch(0.60 0.04 250)';
// End-of-game badge on the final position (boardMarkers's gameEnd branch): a neutral dark disc
// with a light ring. Not red: that is the blunder badge. The ring keeps it visible on a black king.
export const GAME_END_MARKER_COLOR = 'oklch(0.27 0.01 60)';
export const GAME_END_MARKER_RING = 'oklch(1 0 0 / 0.85)';
export const EVAL_CHART_LINE = 'var(--eval-line)';
// Muted grey for the rotated "Midgame" / "Endgame" text labels centered on the
// phase boundaries — legible over both the light and dark eval-bar regions.
export const EVAL_CHART_PHASE_LABEL = 'var(--eval-phase-label)';
// White outline drawn around eval-chart flaw markers whose tags match an active
// flaw-tag filter (mirrors the TagChip active-filter ring, on the chart).
export const EVAL_MARKER_FILTER_OUTLINE = 'oklch(var(--tactic-ink))';
// Eval-chart scrub cursor: the vertical crosshair line and the active-ply dot.
// Matches --foreground in forced dark mode, i.e. the same near-white as the
// scrub slider's `bg-foreground` thumb, so cursor and knob read as one control.
export const EVAL_CHART_CURSOR = 'var(--eval-cursor)';

// Tag families (flaw chip color-by-family).
// Every flaw family renders in a single neutral light grey
// so only the tactic-motif
// families (TAC_* below) carry distinct hue and stand out. Each family still has
// its own constant, all aliasing the grey. This applies everywhere FAM_* is consumed: the tag chips, the Tags/eval
// tooltips, and the Flaws filter panel.
const FAM_NEUTRAL = 'oklch(var(--tag-ink))';
const FAM_NEUTRAL_BG = 'oklch(var(--tag-ink) / 0.15)';
export const FAM_TEMPO = FAM_NEUTRAL;
export const FAM_TEMPO_BG = FAM_NEUTRAL_BG;
export const FAM_OPPORTUNITY = FAM_NEUTRAL;
export const FAM_OPPORTUNITY_BG = FAM_NEUTRAL_BG;
export const FAM_IMPACT = FAM_NEUTRAL;
export const FAM_IMPACT_BG = FAM_NEUTRAL_BG;
export const FAM_PHASE = FAM_NEUTRAL;
export const FAM_PHASE_BG = FAM_NEUTRAL_BG;

// Tactic motif family colors.
// Every tactic family renders in one neutral white, so all tactic families read as one
// group and stand out from the grey flaw families (FAM_* above) by brightness, not hue.
// The per-family constant names exist only so consumers key by family name; the values
// all alias the shared TAC_NEUTRAL. Do not introduce distinct hues. Hue is reserved for
// the two orientations (TAC_MISSED green / TAC_ALLOWED blue below): a neutral indigo sat
// too close to the allowed blue (Phase 276 D-06).
// Cross-stack contract: TAC_* names match the backend FAMILY_TO_MOTIF_INTS keys.
const TAC_NEUTRAL = 'oklch(var(--tactic-ink))'; // white
const TAC_NEUTRAL_BG = 'oklch(var(--tactic-ink) / 0.15)';
export const TAC_FORK = TAC_NEUTRAL;
export const TAC_FORK_BG = TAC_NEUTRAL_BG;
export const TAC_SKEWER = TAC_NEUTRAL;
export const TAC_SKEWER_BG = TAC_NEUTRAL_BG;
export const TAC_PIN = TAC_NEUTRAL;
export const TAC_PIN_BG = TAC_NEUTRAL_BG;
export const TAC_X_RAY = TAC_NEUTRAL;
export const TAC_X_RAY_BG = TAC_NEUTRAL_BG;
export const TAC_DOUBLE_CHECK = TAC_NEUTRAL;
export const TAC_DOUBLE_CHECK_BG = TAC_NEUTRAL_BG;
export const TAC_DISCOVERED_CHECK = TAC_NEUTRAL;
export const TAC_DISCOVERED_CHECK_BG = TAC_NEUTRAL_BG;
export const TAC_DISCOVERED_ATTACK = TAC_NEUTRAL;
export const TAC_DISCOVERED_ATTACK_BG = TAC_NEUTRAL_BG;
export const TAC_TRAPPED_PIECE = TAC_NEUTRAL;
export const TAC_TRAPPED_PIECE_BG = TAC_NEUTRAL_BG;
export const TAC_HANGING = TAC_NEUTRAL;
export const TAC_HANGING_BG = TAC_NEUTRAL_BG;
export const TAC_MATE = TAC_NEUTRAL;
export const TAC_MATE_BG = TAC_NEUTRAL_BG;
// Tier-3 "Advanced" families. Same single-blue convention as above.
export const TAC_DEFLECTION = TAC_NEUTRAL;
export const TAC_DEFLECTION_BG = TAC_NEUTRAL_BG;
export const TAC_INTERMEZZO = TAC_NEUTRAL;
export const TAC_INTERMEZZO_BG = TAC_NEUTRAL_BG;
export const TAC_INTERFERENCE = TAC_NEUTRAL;
export const TAC_INTERFERENCE_BG = TAC_NEUTRAL_BG;
export const TAC_CAPTURING_DEFENDER = TAC_NEUTRAL;
export const TAC_CAPTURING_DEFENDER_BG = TAC_NEUTRAL_BG;
// Attraction + sacrifice. Same single-blue convention.
export const TAC_ATTRACTION = TAC_NEUTRAL;
export const TAC_ATTRACTION_BG = TAC_NEUTRAL_BG;
export const TAC_SACRIFICE = TAC_NEUTRAL;
export const TAC_SACRIFICE_BG = TAC_NEUTRAL_BG;
// Move-type families: en-passant + under-promotion. Same single-blue convention.
export const TAC_EN_PASSANT = TAC_NEUTRAL;
export const TAC_EN_PASSANT_BG = TAC_NEUTRAL_BG;
export const TAC_UNDER_PROMOTION = TAC_NEUTRAL;
export const TAC_UNDER_PROMOTION_BG = TAC_NEUTRAL_BG;
// promotion (28): perfect-precision residual, sibling of
// under-promotion. Same single-blue convention.
export const TAC_PROMOTION = TAC_NEUTRAL;
export const TAC_PROMOTION_BG = TAC_NEUTRAL_BG;

// Active-filter ring — applied to TagChip when its tag matches an active
// useFlawFilterStore filter. Ring only: no fill, bold, or size change. The ring
// color is applied inline (per-family) so only the Tailwind ring-width + offset
// classes are constant here; callers combine this with a family color string.
export const ACTIVE_FILTER_RING_CLASS = 'ring-2 ring-offset-1';

// "Stockfish is still working" tint: border + fill shared by the Quick Scan banner
// (EvalCoverageHeader), the opening-card eval placeholder bar (EvalCpuPlaceholder) and the Library Stats coverage
// line while analysis is incomplete. Pair with the pulsing Cpu icon in
// ANALYSIS_PENDING_ICON_CLASS. Same tones as the Alert "warning" variant: the previous
// light-theme tint (bg-amber-50/60 + text-amber-700) put near-white text on a pale fill
// in the app's permanent dark theme and was barely readable.
export const ANALYSIS_PENDING_TINT_CLASS = 'border border-amber-500/30 bg-amber-500/10';

// The Train nav badge (pending items across the modes) and the mode cards' count badges. Red while
// the day's streak goal is open;
// grey once it is met (Phase 282 D-30: one finished mode completes the day), so the count of the
// other modes' items stays visible without reading as overdue.
export const TRAIN_NAV_BADGE_DUE_CLASS = 'bg-red-500 text-white';
export const TRAIN_NAV_BADGE_DONE_CLASS = 'bg-(--badge-done) text-white';

export const ANALYSIS_PENDING_ICON_CLASS = 'text-warning-ink';

// One-time "what changed" notice on the Train Today card (the blunder-check launch notice,
// Phase 251 D-21): a quiet brand-brown tint, deliberately not the amber warning tone.
export const LAUNCH_NOTICE_TINT_CLASS = 'border border-brand-brown/40 bg-brand-brown/10';

// A newly launched mode card on the Train landing (Phase 282 D-38): a gold border with a soft, static
// halo, and the "New" pill beside the mode name. Gold (FLAWCHESS_ENGINE_ACCENT, the tour spotlight's
// color), because red is the count badge and bronze is the "Flaw fixed" glow. Nothing animates: the
// Start button's route dot already moves. Dark text on the fill, as on the gold engine badge.
export const TRAIN_NEW_MODE_CARD_CLASS =
  'border border-[oklch(0.78_0.14_80/0.7)] shadow-[0_0_16px_oklch(0.78_0.14_80/0.3)]';
export const TRAIN_NEW_MODE_PILL_CLASS = 'bg-[oklch(0.78_0.14_80)] text-black';

// The material over a colored bar segment (WDL bars): glass in Classic, LCD cells, ice or
// brush strokes in other themes. See-through, so the segment's color keeps its meaning.
export const GLASS_OVERLAY = 'var(--bar-sheen)';

// Semantic zone colors — matched to WDL red/green/amber/blue in brightness
// Note: in the classic theme ZONE_DANGER uses the same oklch values as WDL_LOSS and ZONE_SUCCESS
// the same as WDL_WIN; they are intentionally identical (zone colors track the
// WDL palette) but kept as separate exports for semantic clarity.
export const ZONE_DANGER = 'var(--zone-danger)';       // red zone (same hue as WDL_LOSS)
export const ZONE_NEUTRAL = 'var(--zone-neutral)';     // blue zone (L/C match WDL)
export const ZONE_SUCCESS = 'var(--zone-success)';     // green zone (same hue as WDL_WIN)

// Opening finding cards: the move pill in the header is the card's zone colour mixed at this
// share into transparent (the verdict colour without competing with the left spine).
export const MOVE_PILL_TINT_PCT = 35;
// Fallback pill fill when a card has no spine colour (below the game floor).
export const MOVE_PILL_NEUTRAL_BG = 'oklch(var(--tint) / 0.10)';

// Blue for the typical middle: the 25-75 percentile-bar dot and other neutral
// endgame marks (matches MY_SCORE_COLOR / Recovery line).
export const GAUGE_NEUTRAL = 'var(--gauge-neutral)';

// Percentile bar: one 0-100 axis for every peer-ranked metric.
// The track is a faint trough, the 25-75 "typical half of players" band sits a
// little brighter, and the median tick marks 50. The dot reuses ZONE_DANGER /
// GAUGE_NEUTRAL / ZONE_SUCCESS (red below 25, blue 25-75, green above 75).
export const PERCENTILE_TRACK = 'oklch(var(--tint) / 0.07)';
export const PERCENTILE_TYPICAL_BAND = 'oklch(var(--tint) / 0.13)';
export const PERCENTILE_MEDIAN_TICK = 'oklch(var(--tint) / 0.35)';
// Faint dashed "0 = equal" tick on baseline-centred eval verdict bars (Openings): the bar is
// centred on the colour's average eval, so equal (0) sits off-centre and gets its own marker.
export const VERDICT_ZERO_TICK = 'oklch(var(--tint) / 0.22)';

// Activity Pulse charts (pages/activity): five series hues without a meaning of their own, plus the
// WDL colors where a bar means won, open or lost. The page hands them to its chart scripts.
export const ACTIVITY_CHART_COLORS = {
  ink: 'var(--foreground)',
  ink3: 'var(--muted-foreground)',
  grid: 'var(--border)',
  rule: 'var(--input)',
  surface: 'var(--charcoal)',
  s1: 'var(--activity-1)',
  s2: 'var(--activity-2)',
  s3: 'var(--activity-3)',
  s4: 'var(--activity-4)',
  s5: 'var(--activity-5)',
  win: WDL_WIN,
  draw: WDL_DRAW,
  loss: WDL_LOSS,
} as const;

// Library Stats tempo x phase heatmap: a cell is tinted
// WDL_WIN / WDL_LOSS by color-mix with transparent, only like the gap bars (gap
// outside the band AND significant; the zoneless cell on significance alone). The percent
// rises from MIN to MAX with the GapBar position beyond the band (saturating); the MIN
// floor keeps a just-outside cell visibly tinted, and a MAX below 100 keeps the
// foreground text readable on the strongest red and green. Neutral and empty cells use the
// gap bar's trough so they match the bars.
export const GAP_HEATMAP_TINT_MIN_PERCENT = 35;
export const GAP_HEATMAP_TINT_MAX_PERCENT = 90;
export const GAP_HEATMAP_NEUTRAL_FILL = PERCENTILE_TRACK;
/** Over a tinted cell: lifts the strong greens and reds where the text on them is dark. */
export const GAP_HEATMAP_VEIL = 'linear-gradient(var(--heatmap-veil), var(--heatmap-veil))';

// Endgame Metrics cards: the bracket under the WDL bar marks which
// segments the headline rate counts (wins, wins + draws); the segments it does not
// count are dimmed with a card-colored veil. Neutral greys, no red/green meaning.
export const METRIC_BRACKET_COLOR = 'var(--metric-bracket)';
export const METRIC_BRACKET_DIM_OVERLAY = 'var(--metric-veil)';

// Time-pressure charts: one grey "typical" band replaces the red/blue/green
// zone bands, and every line, dot and tooltip swatch uses one neutral series color.
export const TYPICAL_BAND_FILL = 'oklch(var(--tint) / 0.09)';
export const NEUTRAL_SERIES_COLOR = 'var(--series-ink)';

// Endgame Type Breakdown: each conversion / recovery / vs.-engine cell shows
// a grey typical range with a "you" dot colored like the percentile dot. The value text is red below the range, green
// above it and white inside it. Lighter than
// ZONE_DANGER / ZONE_SUCCESS so the text reads on the charcoal card.
export const TYPICAL_BELOW_VALUE = 'var(--below-ink)';
export const TYPICAL_ABOVE_VALUE = 'var(--above-ink)';

// Minimum games required for reliable stats — rows/charts below this threshold are dimmed
export const MIN_GAMES_FOR_RELIABLE_STATS = 10;

// Inactivity-gap break-label font (px). 14 = the CLAUDE.md text-sm floor; a deliberately
// prominent marker, not a compact annotation.
export const BREAK_LABEL_FONT_SIZE = 14;

// Inactivity-gap Palmtree glyph size (px). Deliberately larger than the label text so the
// icon reads as the primary break marker while the compact "1.1y" text stays at text-sm.
export const BREAK_LABEL_GLYPH_SIZE = 22;

// Opacity applied to stats/charts with unreliable data (below MIN_GAMES_FOR_RELIABLE_STATS)
export const UNRELIABLE_OPACITY = 0.5;

// Time Pressure chart line colors
// Blue for user's score line — same hue as recovery line in EndgameConvRecovChart
const MY_SCORE_COLOR = GAUGE_NEUTRAL;     // internal alias for SCORE_TIMELINE_LINE_ENDGAME

// Impersonation pill.
// Orange (hue ~40) — distinct from amber Guest badge (hue ~80) and WDL_LOSS (hue ~25).
// Semantic: "elevated state, admin attention"; must read legibly on dark surface.
export const IMPERSONATION_PILL_BG = 'oklch(0.50 0.18 40)';
export const IMPERSONATION_PILL_FG = 'oklch(0.95 0.02 40)';
export const IMPERSONATION_PILL_BORDER = 'oklch(0.60 0.18 40)';

// Endgame ELO Timeline chart combo palette. 8 combos = 2 platforms x 4 time controls. Two constants per combo
// (bright Endgame ELO stroke + dark Actual ELO stroke) instead of an opacity
// modifier, so both tones preserve their hue reading on the dark charcoal surface.
// Hues chosen to clear WCAG AA 3:1 non-text contrast against oklch(0.145 0 0);
// adjacent combos separated by >=40 deg hue to stay visually distinct.

import type { EloComboKey } from '@/types/endgames';
import type { FlawSeverity } from '@/types/library';
import type { BeltColor } from '@/types/sparring';
import type { MedalKind } from '@/types/train';
import type { TrainRatingBand } from '@/lib/trainScore';

export const ELO_COMBO_COLORS: Record<EloComboKey, { bright: string; dark: string }> = {
  chess_com_bullet:    { bright: 'oklch(0.62 0.22 30)',  dark: 'oklch(0.42 0.18 30)'  },
  chess_com_blitz:     { bright: 'oklch(0.65 0.20 260)', dark: 'oklch(0.45 0.16 260)' },
  chess_com_rapid:     { bright: 'oklch(0.70 0.18 80)',  dark: 'oklch(0.50 0.14 80)'  },
  chess_com_classical: { bright: 'oklch(0.60 0.22 310)', dark: 'oklch(0.40 0.18 310)' },
  lichess_bullet:      { bright: 'oklch(0.62 0.20 0)',   dark: 'oklch(0.42 0.16 0)'   },
  lichess_blitz:       { bright: 'oklch(0.62 0.18 220)', dark: 'oklch(0.42 0.14 220)' },
  lichess_rapid:       { bright: 'oklch(0.65 0.18 140)', dark: 'oklch(0.45 0.14 140)' },
  lichess_classical:   { bright: 'oklch(0.60 0.18 340)', dark: 'oklch(0.40 0.14 340)' },
};

// Neutral fill color for score/eval bullets on Openings cards.
// Tufte/Few bullet-chart convention: the bar carries position only; the colored
// zone bands behind it carry the qualitative verdict. High contrast against the
// 0.35-opacity zone fills; zero chroma so it reads as genuinely neutral.
// Endgame consumers keep the zone-colored bar via the `barColor` prop default.
export const BULLET_BAR_NEUTRAL = 'var(--bullet-bar)';

// Categorical "neutral" board arrow color (Move Explorer). Used for arrows
// whose move falls in the in-between score band, has too few games, or has
// low statistical confidence. Rendered at ARROW_LOW_EMPHASIS_OPACITY (0.30)
// in ChessBoard.tsx so it visually reads as a transparent grey on both the
// warm-wood light squares and the darker square — high contrast against
// DARK_GREEN/DARK_RED in the same overlay.
//
// Hex (not oklch) because the Move Explorer + ChessBoard rely on string
// equality `arrow.color === NEUTRAL_ARROW_COLOR` to choose the low-emphasis opacity
// branch, so NEUTRAL_ARROW_COLOR in arrowColor.ts re-exports this exact string.
export const ARROW_NEUTRAL = '#6B7280';  // Tailwind gray-500 / matches WDL_BORDER_DRAW

// Static group opacity ChessBoard paints every board arrow at, on top of the arrow
// color's own alpha. Engine quality badges multiply their opacity by it too so a badge
// reads exactly as translucent as its arrow.
export const ARROW_OPACITY = 0.75;
// RGB triplet shared by BEST_MOVE_ARROW and the Stockfish secondary arrows (graded ones
// are `rgba(${STOCKFISH_ARROW_RGB}, alpha)`).
export const STOCKFISH_ARROW_RGB = '37, 99, 235';  // Tailwind blue-600
// Alpha of the solid top-move arrow; the top move's best-star badge uses the same value
// as its group opacity so the icon reads as translucent as its arrow.
export const STOCKFISH_PRIMARY_ALPHA = 0.8;
// Engine best-move arrow (Stockfish blue with built-in alpha so it reads as a translucent
// engine-suggestion pointer): a calm overlay on the Flaw card and the scrubbed Game-card
// board, visually secondary to the tinted squares of the flawed move. rgba (not oklch)
// so the alpha is explicit.
export const BEST_MOVE_ARROW = `rgba(${STOCKFISH_ARROW_RGB}, ${STOCKFISH_PRIMARY_ALPHA})`;

// FlawChess Engine board arrow — the practical-play move rendered on the
// analysis board (game + free). Bright gold/amber (matching FLAWCHESS_ENGINE_ACCENT's
// hue) so it pops against both the dark and light board squares and reads as the FC
// engine's identity color, distinct from the blue Stockfish arrow. rgba (not
// oklch) like the other arrow tokens: oklch() does not reliably paint in the SVG `fill`
// presentation attribute, which left the arrow invisible. sRGB of oklch(0.80 0.15 80).
// RGB triplet shared by FLAWCHESS_ENGINE_ARROW and the graded FlawChess secondary arrows.
export const FLAWCHESS_ARROW_RGB = '213, 152, 0';
export const FLAWCHESS_ENGINE_ARROW = `rgb(${FLAWCHESS_ARROW_RGB})`;  // deep gold/amber, fully opaque
// Alpha of the FlawChess top-move arrow (opaque, above): the start of its secondary fade.
export const FLAWCHESS_PRIMARY_ALPHA = 1;

// Non-primary engine lines: ONE translucent color per
// engine for every board arrow after the first (primary stays solid: BEST_MOVE_ARROW
// blue / FLAWCHESS_ENGINE_ARROW gold). Card badges use the *_BADGE_SECONDARY tokens
// below instead. Same RGB as the engine's primary arrow at lower alpha; rgba (not oklch)
// because oklch() does not reliably paint in an SVG `fill`. ChessBoard additionally
// multiplies engine arrows by ARROW_OPACITY 0.75.
// For STOCKFISH only, once the engine has searched deep enough to grade a line, its arrow
// alpha follows its expected-score drop vs the top line (STOCKFISH_SECONDARY_ALPHA_*
// below). STOCKFISH_SECONDARY_LINE is now the fixed PRE-DEPTH-GATE fallback look.
// The FlawChess arrows follow the same alpha range from their practical-score drop
// (engineArrowGrades.flawChessSecondaryAlphas); they have no depth gate, so no fallback.
export const STOCKFISH_SECONDARY_LINE = 'rgba(37, 99, 235, 0.45)';  // BEST_MOVE_ARROW blue @ 45%
// Graded secondary alpha floor: a blunder-sized expected score
// drop gets MIN (floor so blunder arrows stay visible). A line equal to the top move gets
// its engine's PRIMARY alpha (STOCKFISH_PRIMARY_ALPHA / FLAWCHESS_PRIMARY_ALPHA), so a
// near-equal second move looks near-equal to the top move: there is no step between rank
// 0 and rank 1 (the old 0.6 cap made an equal move look much weaker). The matching
// quality badge uses the same value as its group opacity. Shared by the FlawChess
// secondary arrows despite the name.
export const STOCKFISH_SECONDARY_ALPHA_MIN = 0.25;

// Non-primary engine-card BADGES: a faded copy of the engine's primary
// badge, not the arrow color. The FC primary badge is a darker gold than the board arrow
// (white text needs contrast), so reusing the FlawChess secondary arrow color gave a different-looking
// gold nearly as strong as the primary.
// OPAQUE, pre-mixed toward the classic light board square (not an alpha): a translucent fill fades
// toward whatever is behind it, so the same alpha read lighter on the board but DARKER on
// the near-black card. Mixing toward the light square fades the badge the way the board
// arrows/icons fade, on any background. White text on the blue stays at ~2.8:1+ (bold
// short evals); the gold FlawChess badges carry dark text instead.
// Both engines' secondaries are graded per line (engineArrowGrades.fadedBadgeColor): the
// mix share runs from 1 (line equal to the top move, i.e. the opaque primary badge color,
// no step between rank 0 and rank 1) down to MIN (blunder-sized drop), tracking the arrow
// alpha. STOCKFISH_BADGE_SECONDARY is the fixed pre-depth-gate look (75% mix).
export const SECONDARY_BADGE_MIX_MIN = 0.5;
// The mix target. A literal, not BOARD_LIGHT_SQUARE: the mix is computed in JS, and that
// constant is a CSS variable. Both themes' light squares are close enough to share it.
export const SECONDARY_BADGE_MIX_BASE = '#F0DAB7';
export const STOCKFISH_BADGE_SECONDARY = 'rgb(88, 129, 222)';  // blue-600 75% over SECONDARY_BADGE_MIX_BASE
// Stockfish best-line badge: the opaque arrow blue, i.e. the top of the secondary fade
// scale. Opaque (not BEST_MOVE_ARROW's 0.8 alpha) for the same card-background reason
// as the secondaries, so an equal-eval second line renders the same fill as the first.
export const STOCKFISH_BADGE_PRIMARY = `rgb(${STOCKFISH_ARROW_RGB})`;

// Tactic Line Explorer payoff-ply arrows. Lighter alpha than BEST_MOVE_ARROW
// so payoff arrows visually recede behind the punchline arrow (same blue, less prominent).
export const PAYOFF_MOVE_ARROW = 'rgba(59, 130, 246, 0.5)';  // Tailwind blue-500 @ 50%

// Next-move arrow on the analysis board: while on the main line, a translucent white
// pointer for the move actually played next in the game. Rendered on top of the other
// arrows (see BoardArrow.onTop) so it stays visible, and a bit thinner than the standard
// engine arrows so it reads as a subtle "you played this next" hint.
export const NEXT_MOVE_ARROW = 'var(--next-move-arrow)';

// Orientation-coded tactic colors (chips, strip tags, Best / Punish buttons, arrows, depth
// badges, eval-chart tooltip, move-list tint; Games + Flaw card + analysis board). One rule
// everywhere (Phase 276): MISSED is green, the move that should have been played, and
// ALLOWED is the Stockfish blue, the opponent's best reply. The arrows take these colors
// with or without a tactic; the depth number alone marks a tactic.
//
// The green is the best-move green (MOVE_QUALITY_BEST, hue 145): the move that should have
// been played IS the best move, so the arrow and the best-move badge share one color
// (owner, 2026-12-06, after seeing a mint, a lime and a sage candidate on real screens).
// Every chip also says "missed" on it or in its row label.
// BG variants end in `/ 0.15)` so the chips' HIGHLIGHT_BG helper (alpha 0.15 -> 0.3 on
// hover) still applies.
// Text and chip tier: MOVE_QUALITY_BEST itself (L 0.40) is unreadable as text on the
// charcoal cards (about 2:1), so the chips, strip tag, Best button and move-list tint take
// a lighter step of the same hue and chroma. The arrow below is the exact best green.
export const TAC_MISSED = 'oklch(var(--missed-ink))';
export const TAC_MISSED_BG = 'oklch(var(--missed-ink) / 0.15)';
export const TAC_MISSED_BORDER = 'oklch(var(--missed-ink) / 0.30)';
// Allowed is the Stockfish arrow's blue family. The arrow is the exact Stockfish blue
// (TAC_ALLOWED_ARROW below); as text that blue is dim on the charcoal cards (about 3:1),
// so the chips, strip tag, Punish button and move-list tint take a lighter blue (about
// 6:1), the same split as the missed green (owner, 2026-12-06). Space-separated triplet
// for the modern `rgb(r g b / a)` syntax.
const TAC_ALLOWED_TEXT_RGB = 'var(--allowed-ink)';
export const TAC_ALLOWED = `rgb(${TAC_ALLOWED_TEXT_RGB})`;
export const TAC_ALLOWED_BG = `rgb(${TAC_ALLOWED_TEXT_RGB} / 0.15)`;
export const TAC_ALLOWED_BORDER = `rgb(${TAC_ALLOWED_TEXT_RGB} / 0.30)`;

// Board-arrow twins of the two orientation colors. rgba, not oklch: oklch() does not
// reliably paint in the SVG `fill` attribute (see FLAWCHESS_ENGINE_ARROW). ChessBoard
// multiplies them by ARROW_OPACITY like every other arrow.
// TAC_MISSED_ARROW is every arrow of an opened Best line and the should-have-played arrow
// of the analysis board and the miniboards: the engine's best move from the position before
// a flawed move. The analysis-board arrow first took a lower alpha of its own (0.4) and was
// brought back to this one on the owner's request (2026-12-06); it stays thin. A
// translucent MOVE_QUALITY_BEST: the triplet is what oklch(0.40 0.17 145) renders as in
// sRGB, at the Stockfish arrow's alpha so the green and the blue arrow read as peers.
const TAC_MISSED_ARROW_RGB = '0, 92, 0';
export const TAC_MISSED_ARROW = `rgba(${TAC_MISSED_ARROW_RGB}, ${STOCKFISH_PRIMARY_ALPHA})`;
// The Best line's arrows after its tactic has resolved: the same green, receding like the
// blue PAYOFF_MOVE_ARROW does for a Punish line.
export const TAC_MISSED_PAYOFF_ARROW = `rgba(${TAC_MISSED_ARROW_RGB}, 0.5)`;
// The opponent's best reply IS the Stockfish best-move arrow.
export const TAC_ALLOWED_ARROW = BEST_MOVE_ARROW;

// The active tag in the Missed/Allowed switch (TacticLineExplorer)
// gets a solid white border so the selected line reads at a glance against its
// colored fill.
export const TAC_SWITCH_ACTIVE_BORDER = 'oklch(var(--tactic-ink))';

// Lighter missed/allowed variants used only for the depth-number badges, which sit on
// the green should-have-played arrow and the blue reply arrow (Flaw card, Game card,
// analysis board). The chip-tier lightness reads muddy on a same-hue
// arrow, so the numbers are raised for contrast against the arrow fill (the black outline
// does the rest). Same hues as TAC_MISSED / TAC_ALLOWED.
export const TAC_MISSED_LABEL = 'oklch(0.90 0.10 145)'; // lighter green
export const TAC_ALLOWED_LABEL = 'oklch(0.86 0.09 262)'; // lighter blue

// Game-volume bars behind the timeline charts (endgame, flaw trend, rating; first used
// by the Endgame ELO Timeline). Muted gray with alpha so the
// bars read as "context, not data" on the charcoal-texture card surface.
// L=0.55 / chroma=0 keeps the bar visually distinct from all 8 ELO_COMBO_COLORS
// hues; alpha=0.25 lets the texture noise show through, reinforcing the
// passive-context reading.
export const VOLUME_BAR_COLOR = 'oklch(0.55 0 0 / 0.25)';
// 257 D-17: the Flaws Timeline splits the Blunders area into two stacked transparent bands
// under the unchanged Blunders line: facepalm blunders at the bottom in a darker red, the other
// blunders above in the Blunders red. Untyped (D-04), so neither orientation tint (missed / allowed).
// The one source of the facepalm dark red (L C H); the band fill and the swatch below are
// both built from it so retuning the hue cannot leave one of them behind.
const FACEPALM_OKLCH = '0.42 0.17 25';
export const FACEPALM_BAND_FILL = `oklch(${FACEPALM_OKLCH} / 0.70)`;
export const OTHER_BLUNDER_BAND_FILL = 'oklch(0.58 0.19 25 / 0.25)';
// The legend / tooltip swatch of the facepalm band: the band hue without the transparency.
export const FACEPALM_BAND_SWATCH = `oklch(${FACEPALM_OKLCH})`;
// The facepalm rate as a large number on a card. Classic: the band's dark red. Themes with
// lighter cards need a lighter red to stay readable.
export const FACEPALM_NUMBER = 'var(--facepalm-number)';
// The "???" facepalm-blunder badge dot: the band's dark red, so the badge, the band and the
// KPI tile read as one concept and stay distinct from the brighter "??" blunder red.
export const SEV_FACEPALM = FACEPALM_BAND_SWATCH;
// The light label on the solid Facepalm fill (selected Facepalm tag, Facepalm severity chip).
// A fixed near-white, not the theme foreground token, because the fill is dark red in every
// theme. Dark red text on a 14% tint failed UAT for contrast (260-G1).
export const SEV_FACEPALM_ON = 'oklch(0.985 0 0)';

// Primary line of the per-opening Score over time chart (expanded repertoire row): the
// rolling expected score from the opening eval.
export const SCORE_OVER_TIME_EXPECTED_LINE = 'var(--expected-line)';

// Secondary line of the same chart: the actual rolling score. Neutral grey with alpha so it
// reads as context next to the blue primary line.
export const SCORE_OVER_TIME_ACTUAL_LINE = 'var(--actual-line)';

// Endgame vs Non-Endgame Score timeline.
// Two line strokes (endgame + non-endgame) with a colored shaded band between
// them indicating which side leads. Low alpha on the fills (0.28) so the
// grid, axis labels, and the two primary lines remain dominant while still
// conveying the sign of the gap at a glance.
// - LINE_ENDGAME reuses MY_SCORE_COLOR (brand blue) — keeps "user's endgame"
//   visually anchored to the same hue used on the Time Pressure chart.
// - LINE_NON_ENDGAME uses a light blue so the two lines
//   share the blue family but stay visually distinct via lightness + dash
//   pattern (endgame = dashed brand blue, non-endgame = dotted light blue).
// - FILL_ABOVE (green) and FILL_BELOW (red) reuse WDL win/loss hues at 0.28
//   alpha so the signed band reads clearly against the chart background. Sign
//   convention: above == endgame > non_endgame (green), below == endgame < non_endgame (red).
export const SCORE_TIMELINE_LINE_ENDGAME = MY_SCORE_COLOR;
export const SCORE_TIMELINE_LINE_NON_ENDGAME = 'var(--non-endgame-line)';
export const SCORE_TIMELINE_FILL_ABOVE = 'oklch(0.50 0.14 145 / 0.28)';
export const SCORE_TIMELINE_FILL_BELOW = 'oklch(0.50 0.15 25 / 0.28)';

// "Moves by Rating" chart. Line/label COLOR encodes the Stockfish-graded quality
// bucket (the MOVE_QUALITY_* palette below), and played/best emphasis is carried by
// stroke WIDTH alone. The "you are here" ELO reference line is white.
export const MOVES_BY_RATING_REFERENCE_LINE = 'oklch(var(--tactic-ink))'; // white "you are here" marker

// Move-quality 5-bucket palette (Stockfish-graded Maia
// moves on the Moves-by-Rating chart). Color encodes QUALITY, not
// player identity: dark-green = the grading search's own
// best-scoring candidate, light-green = a clean non-best move ("good"), and
// the 3 severity tiers reuse SEV_INACCURACY/SEV_MISTAKE/SEV_BLUNDER verbatim
// (never re-derive their oklch values — see liveFlaw.ts/flawThresholds.ts,
// the single-sourced grading pipeline classifyMoveQuality
// reuses). Both greens share WDL_WIN's hue (145) but sit at distinct
// lightness from each other and from WDL_WIN itself (which stays reserved
// for its own win/draw/loss semantic, not quality). MOVE_QUALITY_PENDING is
// the neutral "graded not yet arrived" line color (progressive/
// streaming grading — lines render immediately in this muted gray before the
// first shallow Stockfish eval commits a real quality color).
export const MOVE_QUALITY_BEST = 'oklch(0.40 0.17 145)'; // dark green
export const MOVE_QUALITY_GOOD = 'oklch(0.72 0.13 145)'; // light green
export const MOVE_QUALITY_INACCURACY = SEV_INACCURACY;
export const MOVE_QUALITY_MISTAKE = SEV_MISTAKE;
export const MOVE_QUALITY_BLUNDER = SEV_BLUNDER;
export const MOVE_QUALITY_PENDING = 'oklch(0.65 0.02 260)'; // muted neutral gray

const QUALITY_INKS: Record<string, string> = {
  [FLAWCHESS_ENGINE_ARROW]: 'var(--flawchess-line-ink)',
  [MOVE_QUALITY_GOOD]: 'var(--quality-good-ink)',
  [MOVE_QUALITY_INACCURACY]: SEV_INACCURACY_INK,
  [MOVE_QUALITY_MISTAKE]: SEV_MISTAKE_INK,
};
/** A move quality or FlawChess arrow color as text or a thin line: the same hue, dark enough for the light themes. */
export function qualityInk(color: string): string {
  return QUALITY_INKS[color] ?? color;
}

// Bot-game clock low-time urgent color (applied by the
// shared PlayerBar via its `clockUrgent` prop, which both bot-game layouts
// set from `isLowTime`). Below LOW_TIME_THRESHOLD_MS (chessClock.ts), the clock's
// digits switch to this destructive red, matching
// the shadcn `--destructive` CSS-variable token value so the urgent state
// reads consistently with the app's other destructive surfaces (resign
// confirm button, etc.) without hard-coding a duplicate literal.
export const CLOCK_LOW_TIME_URGENT = 'oklch(0.577 0.245 27.325)';

// Bot persona per-style accent colors. One accent
// per style — Attacker/Trickster/Grinder/Wall — used for the Bots page grid's
// section headers and the placeholder-avatar background tint. Distinct
// from every existing WDL/MAIA/severity/tactic hue above: Attacker (15) sits
// just below the blunder red (25) but at a
// higher chroma so it reads as its own "aggressive" identity rather than a
// severity color; Trickster (320) is a playful magenta, clearly apart from
// MAIA_ACCENT's violet (290); Grinder (165) is an earthy blue-green, apart
// from the best-move and TAC_MISSED green (145); Wall (235) is a steady blue-gray,
// distinct from Stockfish (255) and GREAT_ACCENT (220). `_BG` variants follow
// the established 14% alpha convention (MAIA_ACCENT_BG et al.) for section
// header washes and placeholder-avatar tints.
export const ATTACKER_ACCENT = 'oklch(0.60 0.20 15)'; // fiery red-orange
export const ATTACKER_ACCENT_BG = 'oklch(0.60 0.20 15 / 0.14)';
export const TRICKSTER_ACCENT = 'oklch(0.60 0.20 320)'; // playful magenta
export const TRICKSTER_ACCENT_BG = 'oklch(0.60 0.20 320 / 0.14)';
export const GRINDER_ACCENT = 'oklch(0.55 0.14 165)'; // earthy blue-green
export const GRINDER_ACCENT_BG = 'oklch(0.55 0.14 165 / 0.14)';
export const WALL_ACCENT = 'oklch(0.55 0.12 235)'; // steady blue-gray
export const WALL_ACCENT_BG = 'oklch(0.55 0.12 235 / 0.14)';

// Persona win-stars row. Declared as
// their own independent named constants — NOT an alias/import of
// FLAWCHESS_ENGINE_ACCENT — even though STAR_FILLED numerically matches it
// (same gold/amber hue), so the two can diverge independently in the future
// without an accidental cross-feature recolor.
export const STAR_FILLED = 'oklch(0.78 0.14 80)'; // gold/amber
export const STAR_EMPTY = 'oklch(0.45 0 0)'; // mid-grey outline

// Train verdict colors — alias the existing WDL palette
// so "correct"/"incorrect" verdict rows read with the same green/red the
// rest of the app already uses for win/loss, rather than inventing a
// parallel pair of hues for the same semantic.
export const TRAIN_VERDICT_CORRECT = WDL_WIN;
export const TRAIN_VERDICT_INCORRECT = WDL_LOSS;

// Train score-screen rating bands (green/yellow/red).
// Green/red alias the same WDL hues as the verdict colors above; yellow is a
// genuinely new amber value. Deliberately NOT SEV_INACCURACY, even though
// both are amber-family: SEV_INACCURACY belongs to the flaw-severity
// taxonomy elsewhere in the app and repurposing it here would couple two
// unrelated scales (a future retune of one would silently retune the
// other). The named threshold constants themselves (TRAIN_RATING_GREEN_MIN /
// TRAIN_RATING_YELLOW_MIN) are pure logic and live in lib/trainScore.ts, not
// here — this file only carries color, never a threshold value.
export const TRAIN_RATING_GREEN = WDL_WIN;
export const TRAIN_RATING_YELLOW = 'oklch(0.75 0.15 85)'; // amber
export const TRAIN_RATING_RED = WDL_LOSS;
export const TRAIN_RATING_BAND_COLOR: Record<TrainRatingBand, string> = {
  green: TRAIN_RATING_GREEN,
  yellow: TRAIN_RATING_YELLOW,
  red: TRAIN_RATING_RED,
};
/** The band as a number: only the amber is too pale for it in the light themes. */
export const TRAIN_RATING_BAND_INK: Record<TrainRatingBand, string> = {
  ...TRAIN_RATING_BAND_COLOR,
  yellow: 'var(--train-yellow-ink)',
};

// Train "Points: +N" flash badge foregrounds. The badge now
// covers 4 background tiers (ZONE_DANGER/SEV_MISTAKE/SEV_INACCURACY/
// WDL_WIN) instead of the old fixed white-text pill — 3 of those
// backgrounds are dark enough for near-white text, but SEV_INACCURACY sits
// at oklch lightness 0.82 (a light amber), which white text cannot clear
// for legible contrast. Two named foregrounds, not one, so each tier picks
// the correct-contrast text explicitly rather than a single compromise gray.
export const TRAIN_POINTS_FG_ON_DARK = 'oklch(0.98 0 0)'; // near-white, for the 3 dark tiers
export const TRAIN_POINTS_FG_ON_LIGHT = 'oklch(0.20 0 0)'; // near-black, for the light yellow tier
// Train "+0" points badge (an answer or solve that earned nothing): a neutral gray, neither gain nor loss.
export const TRAIN_POINTS_NEUTRAL_BG = 'oklch(0.45 0 0)';

// Train reveal-board best-move arrow — blue marks the engine's BEST move (matching what blue means
// everywhere else in the app: an engine/analysis pointer), never the user's
// played move. The played move is colored by its own move quality
// (MOVE_QUALITY_* above) in lib/trainArrows.ts. Aliases the existing blue
// BEST_MOVE_ARROW value (same aliasing style as TRAIN_VERDICT_CORRECT/
// TRAIN_RATING_GREEN above).
export const TRAIN_BEST_MOVE_ARROW = BEST_MOVE_ARROW;

// Train reveal focus dimming. The
// rule is "the other arrows fade to ~20-30%, never hidden": arrows and
// quality badges outside the focused set stay on the board at a low opacity,
// the focused set is drawn near-opaque.
export const TRAIN_FOCUS_ARROW_LIT_OPACITY = 0.92;
export const TRAIN_FOCUS_ARROW_DIM_OPACITY = 0.22;
export const TRAIN_FOCUS_BADGE_LIT_OPACITY = 1;
export const TRAIN_FOCUS_BADGE_DIM_OPACITY = 0.32;

// Train bot chat-row bubble. Two named borders, not
// one: the nudge state (a piece dropped before the guess) must read as a
// visually distinct "pay attention" moment from the bubble's resting state,
// without introducing a whole new hue family for a single-purpose outline.
export const TRAIN_BUBBLE_BORDER = 'var(--bubble-border)'; // classic: neutral warm grey-brown
export const TRAIN_BUBBLE_NUDGE_BORDER = 'oklch(0.75 0.15 85)'; // amber, same family as TRAIN_RATING_YELLOW

// Blunder-check countdown ring (replaces the host avatar during the drill): green while
// plenty of time is left, amber past half, red in the low-time window. The track is the
// unfilled part of the ring, and the whole ring while no clock runs.
export const BLUNDER_CHECK_TIMER_SAFE = ZONE_SUCCESS;
export const BLUNDER_CHECK_TIMER_WARN = TRAIN_RATING_YELLOW;
export const BLUNDER_CHECK_TIMER_DANGER = ZONE_DANGER;
export const BLUNDER_CHECK_TIMER_TRACK = 'var(--timer-track)';

// Threat Check (Phase 273) arrows: the drawn answer while it is graded, then by its grade,
// and the threat key on the solution. On the solution an arrow's colour says what the move is,
// not how it was graded (Phase 282 D-29): every threat red (a smaller one thin), a drawn arrow
// that is no threat neutral grey, so it cannot be mistaken for the red threat beside it (D-43).
export const THREAT_CHECK_ARROW_DRAWN_WRONG = MOVE_QUALITY_PENDING;
export const THREAT_CHECK_ARROW_PENDING = MOVE_QUALITY_PENDING;
export const THREAT_CHECK_ARROW_CORRECT = MOVE_QUALITY_GOOD;
export const THREAT_CHECK_ARROW_WRONG = MOVE_QUALITY_BLUNDER;
// D-70: a real threat, but not the biggest one. Part of the points, so neither green nor red.
// The drill's grade flash only: the solution draws a smaller threat thin and red (D-29).
export const THREAT_CHECK_ARROW_PARTIAL = MOVE_QUALITY_INACCURACY;
export const THREAT_CHECK_ARROW_KEY = MOVE_QUALITY_BLUNDER;
// Analysis-board threat arrows (Phase 273 D-68, beta setting): the Threat Check key's red, every
// accepted move alike (the key is not ranked: each is an equally correct arrow in the drill).
export const ANALYSIS_THREAT_ARROW = THREAT_CHECK_ARROW_KEY;

// Train reveal tour spotlight: the one class every tour target
// carries while its step is active. The rule, keyframes and the gold --tour-glow-halo
// var live in index.css; box-shadow only (a halo, no ring), so no layout shift.
export const TOUR_SPOTLIGHT_CLASS = 'train-tour-spotlight';

// Feature-discovery route dot (D-01, D-02): the one red pulsating dot that
// walks the user from one unexplored feature to the next.
export const ROUTE_DOT_COLOR_CLASS = 'bg-red-500';

// Train streak flame + freeze meter. The streak count
// sits inside a 3-layer flame (red outer, orange middle, yellow core); the 0-7
// `shield_level` buffer renders as snowflake "freezes" in an icy blue. Hot vs
// cold is deliberate: a buffer drawn as flames read as the streak itself, so
// the two concepts live in opposite color families instead of sharing the
// flame ramp.
export const TRAIN_FLAME_OUTER = 'oklch(0.60 0.21 29)'; // red
export const TRAIN_FLAME_MIDDLE = 'oklch(0.73 0.18 55)'; // orange
export const TRAIN_FLAME_CORE = 'oklch(0.90 0.15 95)'; // yellow
// White with a black outline: the outline carries the contrast against the
// yellow core and orange middle the number spans.
export const TRAIN_FLAME_NUMBER = 'white';
export const TRAIN_FLAME_NUMBER_OUTLINE = 'black';
// Streak 0: an unlit grey outline flame with a grey number.
export const TRAIN_FLAME_UNLIT = 'var(--flame-unlit)';
export const TRAIN_FREEZE_COLOR = 'var(--freeze)'; // icy blue

// Weekly leaderboard medals, drawn after the 🥇 emoji: a two-strap
// ribbon V above a filled disc with a darker rim and the place number in the
// rim colour. Used on the dark card (tally, "Last week:" podium, dialog); not
// confetti colours. Tunable through the admin "Leaderboard medals demo".
export interface MedalPalette {
  face: string;
  rim: string;
  number: string;
}
export const MEDAL_PALETTES: Record<MedalKind, MedalPalette> = {
  gold: { face: 'oklch(0.86 0.16 90)', rim: 'oklch(0.72 0.15 72)', number: 'oklch(0.52 0.12 62)' },
  silver: { face: 'oklch(0.90 0.005 260)', rim: 'oklch(0.72 0.01 260)', number: 'oklch(0.50 0.015 260)' },
  bronze: { face: 'oklch(0.74 0.12 58)', rim: 'oklch(0.60 0.12 46)', number: 'oklch(0.44 0.09 40)' },
};
// Sparring's belts (Phase 291), the same in every theme like the medals. The edge is always clearly lighter or
// darker than the face, so white shows on light surfaces and black on dark ones.
interface BeltPalette {
  face: string;
  edge: string;
  /** The row's rating on the belt. */
  ink: string;
}
export const BELT_PALETTES: Record<BeltColor, BeltPalette> = {
  white: { face: 'oklch(0.97 0.005 90)', edge: 'oklch(0.60 0.01 90)', ink: 'oklch(0.25 0 0)' },
  yellow: { face: 'oklch(0.90 0.18 100)', edge: 'oklch(0.58 0.12 95)', ink: 'oklch(0.25 0.03 95)' },
  orange: { face: 'oklch(0.73 0.19 52)', edge: 'oklch(0.47 0.13 48)', ink: 'oklch(0.18 0.03 50)' },
  green: { face: 'oklch(0.55 0.15 150)', edge: 'oklch(0.80 0.13 150)', ink: 'oklch(1 0 0)' },
  blue: { face: 'oklch(0.50 0.17 255)', edge: 'oklch(0.76 0.11 250)', ink: 'oklch(1 0 0)' },
  purple: { face: 'oklch(0.46 0.20 305)', edge: 'oklch(0.75 0.13 305)', ink: 'oklch(1 0 0)' },
  red: { face: 'oklch(0.53 0.22 27)', edge: 'oklch(0.77 0.13 25)', ink: 'oklch(1 0 0)' },
  brown: { face: 'oklch(0.38 0.07 50)', edge: 'oklch(0.66 0.08 60)', ink: 'oklch(1 0 0)' },
  black: { face: 'oklch(0.17 0 0)', edge: 'oklch(0.65 0 0)', ink: 'oklch(1 0 0)' },
};
/** Fades the bands of the drill cards (`ModeBand`): in full color they drew more attention than Start and the
 * size buttons (288 D-98). Not plain gray, which looks cold on Classic's warm cards. Sparring's belt keeps its color. */
export const MODE_BAND_TONE_CLASS = 'opacity-60 saturate-[0.35]';
/** The bands' colors before the fade, the same in all themes, like the belts'. */
export const JIGSAW_BAND = {
  face: 'oklch(0.50 0.065 58)',
  faceAlt: 'oklch(0.45 0.06 58)',
  edge: 'oklch(0.72 0.07 70)',
  loose: 'oklch(0.76 0.15 80)',
  looseEdge: 'oklch(0.93 0.07 88)',
};
/** Close to Classic's board squares. Not the theme's own: in some themes the board's two square colors are the same, its picture has them. */
export const THREAT_BAND = {
  light: 'oklch(0.82 0.05 80)',
  dark: 'oklch(0.61 0.07 62)',
  whitePiece: 'oklch(0.99 0 0)',
  blackPiece: 'oklch(0.20 0 0)',
};
/** The belt is not known: an outline in the page's muted text color. */
export const BELT_NONE_PALETTE: BeltPalette = {
  face: 'none',
  edge: 'var(--muted-foreground)',
  ink: 'var(--muted-foreground)',
};
export const MEDAL_RIBBON_LEFT = 'oklch(0.55 0.16 255)'; // blue strap
export const MEDAL_RIBBON_RIGHT = 'oklch(0.58 0.20 25)'; // red strap

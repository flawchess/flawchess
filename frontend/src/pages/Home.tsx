import { Navigate, useNavigate } from 'react-router';
import { Link } from 'react-router';
import * as Sentry from '@sentry/react';
import { useQuery } from '@tanstack/react-query';
import { toast } from 'sonner';
import rookUrl from '@/assets/rook-3d.webp';
import { useAuth } from '@/hooks/useAuth';
import { apiClient } from '@/api/client';
import type { UserProfile } from '@/types/users';
import { PublicHeader } from '@/components/layout/PublicHeader';
import { Button } from '@/components/ui/button';
import { LoadError } from '@/components/ui/load-error';
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion';
import { QUESTION_SECONDS } from '@/generated/threatCheck';
import { cn } from '@/lib/utils';
import { trackEvent } from '@/lib/analytics';
import { hasImportedGames } from '@/hooks/useUserProfile';
import { peekReturnTo } from '@/lib/returnTo';
import { lastSectionLandingPath } from '@/lib/lastSection';
import { Search, Bot, Puzzle, TrophyIcon, Timer, Compass, Loader2, UserPlus, DoorOpen } from 'lucide-react';
import type { ComponentType } from 'react';
import { FlawChessIcon } from '@/components/icons/FlawChessIcon';

// A feature bullet: plain text, or a bold lead term ("Blunder Check:") followed by text.
type FeatureBullet = string | { term: string; text: string };

// Feature sections — the first entry is rendered in the hero (desktop right column +
// mobile standalone section); the rest alternate image left/right below.
// All screenshots are landscape orientation with a 2fr/3fr text/image ratio.
// Order follows the pitch: training (the payoff) in the hero, then the analysis that
// feeds it, then the engine and the bots it drives, then the statistics pages.
const FEATURES: {
  slug: string;
  icon: ComponentType<{ className?: string; strokeWidth?: number }>;
  heading: string;
  desc: string | FeatureBullet[];
  screenshot: { src: string; alt: string };
  imagePosition: 'left' | 'right';
}[] = [
  {
    slug: 'train',
    icon: Puzzle,
    heading: 'Personalized Training',
    desc: [
        {
          term: 'Personalized Puzzles',
          text: 'You keep making the same mistakes. Solve puzzles built from your own blunders until they stick, with quiet positions mixed in so you can\'t assume there\'s a tactic.',
        },
        {
          term: 'Blunder Check',
          text: 'Don\'t skip the safety check before a move. Replay sequences from real games, yours included, and call each move good or blunder before it\'s played.',
        },
        {
          term: 'Threat Check',
          text: `Always ask what your opponent is up to. After each of their moves, you have ${QUESTION_SECONDS} seconds to spot the biggest threat.`,
        },
        {
          term: 'Sparring',
          text: 'Play games against human-like bots with those same checks at every move: spot the threat, judge how critical the position is, confirm your move.',
        },
    ],
    screenshot: { src: '/screenshots/personalized-puzzle.png', alt: 'Personalized puzzle solved: the best move arrow on the board, the coach verdict with points earned, the original game blunder, and the engine line' },
    imagePosition: 'right',
  },
  {
    slug: 'game-analysis',
    icon: Search,
    heading: 'Game and Tactic Analysis',
    desc: [
        'Run Stockfish over thousands of your chess.com and lichess games.',
        'Every mistake is tagged with the tactic behind it (fork, pin, skewer, and 20+ motifs), and you can filter your games by tactic, depth, and severity.',
        'Spot your facepalm blunders: the ones that should have been easy to see at your level.',
        'Track your blunder rate over time, and see how often you fall for each tactic versus your opponents.',
        'Discover gem moves: the only good move in a position that most players at your rating would miss.',
    ],
    screenshot: { src: '/screenshots/game-card-2.png', alt: 'Library game card showing a facepalm blunder on the board, the Stockfish eval chart, move-quality counts, and allowed tactic and context chips' },
    imagePosition: 'left',
  },
  {
    slug: 'flawchess-engine',
    icon: FlawChessIcon,
    heading: 'Your Best Practical Move',
    desc: [
        'The FlawChess Engine shows your best practical move, not just the objective one: every move is scored by how likely you are to find and execute it, including the follow-ups.',
        'Judged against a typical human opponent, not perfect defense: each move is scored against the replies a player at their level would realistically pick, so the practical best can differ from the Stockfish best.',
        'Tuned to your level: powered by Stockfish + Maia, with a “Play style” dial that shifts from human-realistic to engine-precise.',
    ],
    screenshot: { src: '/screenshots/flawchess-engine.png', alt: 'FlawChess Engine board view showing the practical score and objective Stockfish evaluation for each candidate move' },
    imagePosition: 'right',
  },
  {
    slug: 'bots',
    icon: Bot,
    heading: 'Human-like Bots',
    desc: [
        'Play against 36 named opponents driven by the FlawChess Engine: they blunder, overpress, and grind like real players, not like a computer with a handicap.',
        'Four playing styles (Attacker, Trickster, Grinder, Wall) at nine levels, rated from about 800 to above 2400 on the Lichess scale, each with its own opening book and personality.',
        'Every finished game lands in your library, ready for Stockfish, Maia, and FlawChess Engine analysis like any other game.',
    ],
    screenshot: { src: '/screenshots/bots.png', alt: 'Bots page showing four playing-style columns (Attacker, Trickster, Grinder, Wall) with named animal opponents, approximate ratings, and difficulty stars' },
    imagePosition: 'left',
  },
  {
    slug: 'opening-explorer',
    icon: Compass,
    heading: 'Opening Explorer & Insights',
    desc: [
        'Get a detailed statistical analysis for every move you’ve played.',
        'Compare your win/draw/loss rate to the Stockfish evaluation at the end of the opening.',
        'Scan the first 8 moves of all your games to surface opening strengths and weaknesses.',
        'Bookmark your favorite openings, compare their performance, and see how your opening study impacts your win rate over time.',
        'Scout your opponent\'s repertoire before a match.',
    ],
    screenshot: { src: '/screenshots/opening-explorer.png', alt: 'Board with move explorer showing win/draw/loss rate and stockfish evaluation per candidate move' },
    imagePosition: 'right',
  },
  {
    slug: 'endgame-analytics',
    icon: TrophyIcon,
    heading: 'Endgame Analytics',
    desc: [
      'Measure how well you convert winning endgames and recover from losing ones.',
      'Track your Endgame ELO over time by platform and time control.',
      'Get personalized feedback on what your stats mean.',
    ],
    screenshot: { src: '/screenshots/endgame-metrics-and-elo-llm-badge.png', alt: 'Endgame metrics and Endgame ELO timeline over time' },
    imagePosition: 'left',
  },
  {
    slug: 'time-management',
    icon: Timer,
    heading: 'Time Management Stats',
    desc: [
        'See your average time advantage or deficit when entering the endgame.',
        'Find out if you crack under time pressure more than your opponents.',
        'Compare your flag rate to your opponents\' per time control.',
    ],
    screenshot: { src: '/screenshots/time-management-stats.png', alt: 'Average clock difference over time and time-pressure-vs-performance charts' },
    imagePosition: 'right',
  },
];

// ─── FAQ ──────────────────────────────────────────────────────────────────────

// Single source for both the rendered accordion and the JSON-LD FAQPage schema.
//
// Why the schema is needed at all: Radix's AccordionContent is not rendered while
// collapsed, so the prerendered HTML (vite-prerender-plugin, see src/prerender.tsx)
// contains only the questions — every answer body is invisible to crawlers. The
// JSON-LD block below is what actually gets the answers indexed, and it makes the
// page eligible for FAQ rich results.
//
// `answer` is plain text and is ALWAYS the schema source of truth. `richAnswer` is
// only for the few entries that need inline links; when present it supersedes
// `answer` in the UI, so its prose must mirror `answer` or the two will drift.
const FAQ_ITEMS: {
  value: string;
  question: string;
  answer: string;
  richAnswer?: React.ReactNode;
}[] = [
  {
    value: 'improve',
    question: 'How can I improve my chess with FlawChess?',
    answer:
      'In three ways. First, analysis finds the flaws: Stockfish runs over your whole chess.com and lichess history and tags mistakes with missed and allowed tactics. Second, training helps you fix them: your own blunders come back as puzzles on a spaced-repetition schedule, mixed with quiet positions where several moves are fine, until the patterns stick. Blunder Check replays move sequences from real games and has you call each move good or blunder before it is played, building the habit that prevents easy-to-see blunders, Threat Check has you spot your opponent\'s biggest threat after each of their moves, and Sparring puts both into a full game against a bot. Third, you can practise against human-like bots powered by the FlawChess Engine: 36 named opponents with different ELO ratings and playing style. Every game you finish becomes an analyzable game in your library like any other.',
  },
  {
    value: 'data',
    question: 'What data do you access from my chess.com or lichess account?',
    answer:
      'Only your games — no passwords or personal information. Your games are publicly accessible via their APIs, and FlawChess reads them just like any other analysis tool.',
  },
  {
    value: 'free',
    question: 'Is it free?',
    answer: 'Yes, FlawChess is completely free to use.',
  },
  {
    value: 'flawchess-engine',
    question: 'How does the FlawChess Engine work?',
    answer:
      'It combines Stockfish with Maia, a human-like neural network, to score each move by how likely you are to find it and convert the resulting position against an opponent at your level, instead of assuming perfect play from both sides. Read the full deep-dive in "FlawChess Engine explained" on GitHub.',
    richAnswer: (
      <>
        It combines Stockfish with Maia, a human-like neural network, to score each move by how
        likely you are to find it and convert the resulting position against an opponent at your
        level, instead of assuming perfect play from both sides. Read the full deep-dive in{' '}
        <a
          href="https://github.com/flawchess/flawchess/blob/main/docs/flawchess-engine-explained-2026-07-06.md"
          data-umami-event="outbound-engine-explainer"
          className="text-primary underline-offset-4 hover:underline"
          target="_blank"
          rel="noopener noreferrer"
        >
          FlawChess Engine explained
        </a>
        .
      </>
    ),
  },
  {
    value: 'mobile',
    question: 'Can I use it on mobile?',
    answer:
      'Yes. FlawChess is a Progressive Web App — install it from your browser for a native-like experience on iPhone and Android.',
  },
  {
    value: 'endgames',
    question: 'What endgame analytics does FlawChess offer?',
    answer:
      'FlawChess tracks your win/draw/loss rates by Endgame Type (rook, minor piece, pawn, queen, and more), plus conversion rates when you enter the endgame ahead and recovery rates when you enter behind, scored against Stockfish evaluation. All statistics are filterable by time control, color, and recency.',
  },
  {
    value: 'requests',
    question: 'Where can I make feature requests?',
    answer:
      'Open an issue on GitHub (https://github.com/flawchess/flawchess). Contributions and feedback are welcome.',
    richAnswer: (
      <>
        Open an issue on{' '}
        <a
          href="https://github.com/flawchess/flawchess"
          data-umami-event="outbound-github"
          className="text-primary underline-offset-4 hover:underline"
          target="_blank"
          rel="noopener noreferrer"
        >
          GitHub
        </a>
        . Contributions and feedback are welcome.
      </>
    ),
  },
  {
    value: 'who',
    question: 'Who develops FlawChess?',
    answer:
      'FlawChess is an open source project developed independently. Find the code on GitHub (https://github.com/flawchess/flawchess), contribute, or reach out at support@flawchess.com.',
    richAnswer: (
      <>
        FlawChess is an open source project developed independently. Find the code on{' '}
        <a
          href="https://github.com/flawchess/flawchess"
          data-umami-event="outbound-github"
          className="text-primary underline-offset-4 hover:underline"
          target="_blank"
          rel="noopener noreferrer"
        >
          GitHub
        </a>
        , contribute, or reach out at{' '}
        <a
          href="mailto:support@flawchess.com"
          data-umami-event="outbound-support-email"
          className="text-primary underline-offset-4 hover:underline"
        >
          support@flawchess.com
        </a>
        .
      </>
    ),
  },
];

// schema.org FAQPage. `<` is escaped so a future answer containing "</script>"
// cannot break out of the inline script tag.
const FAQ_JSON_LD = JSON.stringify({
  '@context': 'https://schema.org',
  '@type': 'FAQPage',
  mainEntity: FAQ_ITEMS.map(({ question, answer }) => ({
    '@type': 'Question',
    name: question,
    acceptedAnswer: { '@type': 'Answer', text: answer },
  })),
}).replace(/</g, '\\u003c');

// schema.org WebApplication: tells crawlers what FlawChess is (a free web app) rather
// than leaving them to infer it from the copy. `description` mirrors the meta
// description in index.html; keep the two in sync. `featureList` is derived from
// FEATURES so it follows the page order: each heading, then its bullets' lead terms
// (the training modes). Not eligible for Google's software rich
// result (that needs a rating or review), but still read as entity data.
const WEB_APP_JSON_LD = JSON.stringify({
  '@context': 'https://schema.org',
  '@type': 'WebApplication',
  name: 'FlawChess',
  url: 'https://flawchess.com/',
  description:
    'Find and fix your chess flaws. Analyze your chess.com and lichess games for free, train on your own blunders, spot threats, and spar with human-like bots.',
  applicationCategory: 'GameApplication',
  operatingSystem: 'Any',
  browserRequirements: 'Requires JavaScript and a modern browser.',
  isAccessibleForFree: true,
  offers: { '@type': 'Offer', price: '0', priceCurrency: 'USD' },
  featureList: FEATURES.flatMap(({ heading, desc }) => [
    heading,
    ...(Array.isArray(desc) ? desc : []).flatMap((item) => (typeof item === 'string' ? [] : [item.term])),
  ]),
  license: 'https://www.gnu.org/licenses/agpl-3.0.html',
  sameAs: ['https://github.com/flawchess/flawchess'],
}).replace(/</g, '\\u003c');

// ─── Homepage content (unauthenticated) ───────────────────────────────────────

// Hero shows the first feature in its right column (desktop) and as a standalone
// charcoal section (mobile). The remaining features render in the alternating
// screenshots grid below.
const heroFeature = FEATURES[0]!;
const featureSections = FEATURES.slice(1);
const HeroIcon = heroFeature.icon;
const heroDescItems = Array.isArray(heroFeature.desc) ? heroFeature.desc : [heroFeature.desc];

function renderBullet(item: FeatureBullet): React.ReactNode {
  if (typeof item === 'string') return item;
  return <><strong className="font-semibold text-foreground">{item.term}:</strong> {item.text}</>;
}

export function HomePageContent() {
  const { loginAsGuest, isLoading } = useAuth();
  const navigate = useNavigate();

  const handleGuestLogin = async () => {
    try {
      await loginAsGuest();
      navigate('/');
    } catch (error) {
      Sentry.captureException(error, { tags: { source: 'guest-login-home' } });
      toast.error('Failed to start guest session. Please try again.');
    }
  };

  return (
    <>
      <PublicHeader />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: WEB_APP_JSON_LD }} />

      {/* Hero — radial bronze glow is centered on just the hero content (not the
          stacked mobile hero-feature section below, which has its own charcoal section).
          home-page, home-hero: hooks for the Classic theme's page picture (index.css). */}
      <div className="home-page bg-[radial-gradient(ellipse_at_center,rgb(var(--brand-glow)/0.12),transparent_65%)]">
      <section data-testid="hero-section" className="max-w-6xl mx-auto px-4 py-8 lg:py-12">
        <div className="grid grid-cols-1 lg:grid-cols-[2fr_3fr] gap-8 lg:gap-12 items-center">
          {/* Left column: existing hero content — centered at all breakpoints. In one column the slogan
              comes first (the header right above already shows the logo), and the logo shrinks on a low
              screen so that both buttons stay in sight (.home-hero in index.css: text or spacing that
              changes here changes the heights there). */}
          <div className="flex flex-col text-center" data-testid="hero-left-column">
            <div className="home-hero max-lg:my-4 lg:mb-4">
              <img
                src={rookUrl}
                alt="FlawChess logo"
                className="mx-auto size-(--logo-size)"
              />
            </div>
            <h1 className="max-lg:order-first text-3xl lg:text-4xl font-bold leading-tight font-brand">
              Engines are flawless, humans play{' '}
              <span className="bg-gradient-to-r from-slogan-from to-slogan-to bg-clip-text text-transparent">
                FlawChess
              </span>
            </h1>
            {/* Decorative light-burst divider — golden bronze glow matching the hero radial. Desktop only. */}
            <div
              aria-hidden="true"
              className="relative mx-auto mt-6 hidden h-10 w-full max-w-lg lg:block"
              data-testid="hero-divider"
            >
              {/* Thin line, transparent → bronze → bright center → bronze → transparent */}
              <div className="absolute inset-x-0 top-1/2 h-px -translate-y-1/2 bg-[linear-gradient(to_right,transparent,rgb(var(--brand-glow)/0.85)_25%,var(--brand-glow-core)_50%,rgb(var(--brand-glow)/0.85)_75%,transparent)]" />
              {/* Outer wide soft halo */}
              <div className="absolute left-1/2 top-1/2 h-10 w-72 -translate-x-1/2 -translate-y-1/2 bg-[radial-gradient(ellipse_at_center,rgb(var(--brand-glow)/0.35),transparent_70%)] blur-md" />
            </div>
            <p className="mt-4 text-base leading-relaxed text-muted-foreground">
              Find and fix your chess flaws. Analyze your chess.com and lichess games for free, train on puzzles built from your own blunders, spot threats, and play or spar with human-like bots.
            </p>
            <div className="mt-6 lg:mt-8 flex flex-row items-center justify-center gap-3">
              <Button
                size="lg"
                asChild
                className="min-h-11 min-w-40"
                data-testid="hero-cta-signup"
              >
                <Link
                  to="/login?tab=register"
                  onClick={() => trackEvent('signup-cta', { source: 'hero' })}
                >
                  <UserPlus className="mr-1.5 h-4 w-4" />
                  Sign up free
                </Link>
              </Button>
              <Button
                size="lg"
                variant="brand-outline"
                className="min-h-11 min-w-40"
                data-testid="btn-guest"
                data-umami-event="guest-start"
                onClick={handleGuestLogin}
                disabled={isLoading}
              >
                {isLoading ? (
                  <>
                    <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                    Starting...
                  </>
                ) : (
                  <>
                    <DoorOpen className="mr-1.5 h-4 w-4" />
                    Use as Guest
                  </>
                )}
              </Button>
            </div>
            {/* Callout pills — desktop only (hidden on mobile / small desktop) */}
            <div className="mt-10 hidden lg:flex flex-wrap justify-center gap-2">
              <span className="bg-muted text-muted-foreground w-44 rounded-full px-4 py-1 text-center text-sm">
                All features free
              </span>
              <span className="bg-muted text-muted-foreground w-44 rounded-full px-4 py-1 text-center text-sm">
                No signup required
              </span>
            </div>
          </div>

          {/* Right column: hero feature preview — lg and up only.
              Title → image → bullets stacking matches the feature sections below.
              Below lg the preview renders as a standalone charcoal section further down. */}
          <div data-testid="hero-feature-preview" className="hidden lg:block">
            <div className="flex items-center gap-4 mb-4">
              <HeroIcon className="h-7 w-7 lg:h-10 lg:w-10 text-muted-foreground shrink-0" strokeWidth={1.5} />
              <h2 className="text-xl lg:text-2xl font-bold">{heroFeature.heading}</h2>
            </div>
            <img
              src={heroFeature.screenshot.src}
              alt={heroFeature.screenshot.alt}
              className="rounded-lg border border-[rgb(var(--brand-glow)/0.85)] shadow-[0_0_24px_rgb(var(--brand-glow)/0.35)] w-full mb-4"
            />
            <ul className="list-disc pl-5 space-y-1 text-base leading-relaxed text-muted-foreground">
              {heroDescItems.map((item, i) => <li key={i}>{renderBullet(item)}</li>)}
            </ul>
          </div>
        </div>
      </section>
      </div>

      {/* Hero feature — standalone section (mobile / small desktop only).
          Title → image → bullets, matching the feature sections below. Hidden on lg+
          because the hero's right column already shows the same content there. */}
      <section
        data-testid={`feature-${heroFeature.slug}-mobile`}
        className="lg:hidden bg-surface-dark py-12"
      >
        <div className="max-w-5xl mx-auto px-4 flex flex-col gap-6">
          <div className="flex items-center gap-4">
            <HeroIcon className="h-7 w-7 lg:h-10 lg:w-10 text-muted-foreground shrink-0" strokeWidth={1.5} />
            <h2 className="text-xl lg:text-2xl font-bold">{heroFeature.heading}</h2>
          </div>
          <img
            src={heroFeature.screenshot.src}
            alt={heroFeature.screenshot.alt}
            className="rounded-lg border border-[rgb(var(--brand-glow)/0.85)] shadow-[0_0_24px_rgb(var(--brand-glow)/0.35)] w-full"
          />
          <ul className="list-disc pl-5 space-y-1 text-base leading-relaxed text-muted-foreground">
            {heroDescItems.map((item, i) => <li key={i}>{renderBullet(item)}</li>)}
          </ul>
        </div>
      </section>

      {/* Feature sections — alternating image left/right (skips the hero feature) */}
      <div id="features" data-testid="screenshots-section" className="scroll-mt-16">
        {featureSections.map(({ slug, icon: Icon, heading, desc, screenshot, imagePosition }, index) => {
          // On desktop, even-indexed features get charcoal bg. On mobile the hero-feature
          // section (charcoal) sits in front of the feature list, so the mobile
          // alternation is flipped: odd-indexed features get charcoal on mobile to avoid
          // two consecutive charcoal bands at the top of the stack.
          const bgClass = index % 2 === 0
            ? 'lg:bg-surface-dark'
            : 'max-lg:bg-surface-dark';
          const gridCols = imagePosition === 'left'
            ? 'lg:grid-cols-[3fr_2fr]'
            : 'lg:grid-cols-[2fr_3fr]';

          const titleBlock = (
            <div className="flex items-center gap-4">
              <Icon className="h-7 w-7 lg:h-10 lg:w-10 text-muted-foreground shrink-0" strokeWidth={1.5} />
              <h2 className="text-xl lg:text-2xl font-bold">{heading}</h2>
            </div>
          );
          const bulletsBlock = Array.isArray(desc) ? (
            <ul className="list-disc pl-5 space-y-1 text-base leading-relaxed text-muted-foreground">
              {desc.map((item, i) => <li key={i}>{renderBullet(item)}</li>)}
            </ul>
          ) : (
            <p className="text-base leading-relaxed text-muted-foreground">{desc}</p>
          );
          const imageBlock = (
            <img
              src={screenshot.src}
              alt={screenshot.alt}
              className="rounded-lg border border-[rgb(var(--brand-glow)/0.85)] shadow-[0_0_24px_rgb(var(--brand-glow)/0.35)] w-full"
            />
          );
          const desktopTextCol = (
            <div>
              {titleBlock}
              <div className="mt-3">{bulletsBlock}</div>
            </div>
          );
          return (
            <section
              key={slug}
              data-testid={`feature-${slug}`}
              className={cn('py-12 lg:py-16', bgClass)}
            >
              {/* Mobile layout: title → image → bullets stacked in a single column. */}
              <div className="lg:hidden max-w-5xl mx-auto px-4 flex flex-col gap-6">
                {titleBlock}
                {imageBlock}
                {bulletsBlock}
              </div>
              {/* Desktop layout: 2-col grid alternating image left/right, text column
                  stacks title above bullets. */}
              <div className={cn('hidden lg:grid max-w-5xl mx-auto px-4 gap-12 items-center', gridCols)}>
                {imagePosition === 'left' ? (
                  <>
                    {imageBlock}
                    {desktopTextCol}
                  </>
                ) : (
                  <>
                    {desktopTextCol}
                    {imageBlock}
                  </>
                )}
              </div>
            </section>
          );
        })}
      </div>

      {/* Development banner */}
      <div className="max-w-2xl mx-auto px-4 pt-12">
        <p
          className="mx-auto max-w-lg rounded-lg border border-[rgb(var(--brand-glow)/0.85)] shadow-[0_0_24px_rgb(var(--brand-glow)/0.35)] px-4 py-3 text-sm text-muted-foreground text-center"
          data-testid="beta-badge"
        >
          🏗️ Under active development. Bug
          reports and feature requests are welcome on{' '}
          <a
            href="https://github.com/flawchess/flawchess"
            data-umami-event="outbound-github"
            className="text-primary underline-offset-4 hover:underline"
            target="_blank"
            rel="noopener noreferrer"
          >
            GitHub
          </a>{' '}
          or via{' '}
          <a
            href="mailto:support@flawchess.com"
            data-umami-event="outbound-support-email"
            className="text-primary underline-offset-4 hover:underline"
          >
            support@flawchess.com
          </a>.
        </p>
      </div>

      {/* FAQ */}
      <section id="faq" className="max-w-2xl mx-auto px-4 py-12 scroll-mt-16">
        <h2 className="text-xl font-bold mb-6">Frequently asked questions</h2>
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: FAQ_JSON_LD }} />
        <Accordion type="single" collapsible data-testid="faq-accordion">
          {FAQ_ITEMS.map(({ value, question, answer, richAnswer }) => (
            <AccordionItem key={value} value={value} data-testid={`faq-item-${value}`}>
              <AccordionTrigger>{question}</AccordionTrigger>
              <AccordionContent>{richAnswer ?? answer}</AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </section>

      {/* Acknowledgements */}
      <section data-testid="acknowledgements-section" className="max-w-2xl mx-auto px-4 py-12">
        <h2 className="text-xl font-bold mb-6">Acknowledgements</h2>
        <p className="text-base text-muted-foreground leading-relaxed mb-4">
          FlawChess is built with and inspired by these projects:
        </p>
        <ul className="list-disc pl-5 space-y-1.5 text-base text-muted-foreground">
          <li>
            <a
              href="https://lichess.org"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="lichess"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              Lichess
            </a>{' '}
            &mdash; open-source chess platform and game data API
          </li>
          <li>
            <a
              href="https://chess.com"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="chess-com"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              Chess.com
            </a>{' '}
            &mdash; chess platform and game data API
          </li>
          <li>
            <a
              href="https://www.openingtree.com"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="openingtree"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              OpeningTree.com
            </a>{' '}
            &mdash; inspiration for position-based opening analysis
          </li>
          <li>
            <a
              href="https://chessgoals.com/rating-comparison"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="chessgoals"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              ChessGoals
            </a>{' '}
            &mdash; cross-platform rating comparison data
          </li>
          <li>
            <a
              href="https://python-chess.readthedocs.io"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="python-chess"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              python-chess
            </a>{' '}
            &mdash; chess logic, move generation, and Zobrist hashing
          </li>
          <li>
            <a
              href="https://stockfishchess.org"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="stockfish"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              Stockfish
            </a>{' '}
            &mdash; open-source chess engine for position evaluation
          </li>
          <li>
            <a
              href="https://maiachess.com"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="maia"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              Maia Chess
            </a>{' '}
            &mdash; human-like neural model powering the move-probability predictions
          </li>
          <li>
            <a
              href="https://fastapi.tiangolo.com"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="fastapi"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              FastAPI
            </a>{' '}
            &mdash; async Python web framework
          </li>
          <li>
            <a
              href="https://github.com/jhlywa/chess.js"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="chess-js"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              chess.js
            </a>{' '}
            &mdash; chess move validation and game state
          </li>
          <li>
            <a
              href="https://github.com/Clariity/react-chessboard"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="react-chessboard"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              react-chessboard
            </a>{' '}
            &mdash; interactive chessboard component
          </li>
          <li>
            <a
              href="https://recharts.org"
              data-umami-event="outbound-acknowledgement"
              data-umami-event-target="recharts"
              className="text-primary underline-offset-4 hover:underline"
              target="_blank"
              rel="noopener noreferrer"
            >
              Recharts
            </a>{' '}
            &mdash; composable chart library
          </li>
        </ul>
      </section>

      {/* Footer CTA */}
      <section className="text-center py-16" data-testid="footer-cta">
        <p className="text-muted-foreground mb-4">Free to use. No credit card required.</p>
        <div className="flex flex-row items-center justify-center gap-3">
          <Button
            size="lg"
            asChild
            className="min-h-11 min-w-40"
            data-testid="footer-cta-signup"
          >
            <Link
              to="/login?tab=register"
              onClick={() => trackEvent('signup-cta', { source: 'home-footer' })}
            >
              <UserPlus className="mr-1.5 h-4 w-4" />
              Sign up free
            </Link>
          </Button>
          <Button
            size="lg"
            variant="brand-outline"
            className="min-h-11 min-w-40"
            data-testid="footer-btn-guest"
            onClick={handleGuestLogin}
            disabled={isLoading}
          >
            {isLoading ? (
              <>
                <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
                Starting...
              </>
            ) : (
              <>
                <DoorOpen className="mr-1.5 h-4 w-4" />
                Use as Guest
              </>
            )}
          </Button>
        </div>
      </section>

      {/* Page footer */}
      <footer
        className="text-sm text-muted-foreground text-center py-6 border-t border-border"
        data-testid="page-footer"
      >
        &copy; {new Date().getFullYear()} FlawChess
        <Link to="/privacy" className="ml-4 text-primary underline-offset-4 hover:underline">
          Privacy Policy
        </Link>
      </footer>
    </>
  );
}

// ─── Public export ────────────────────────────────────────────────────────────

export function HomePage() {
  const { token, logout } = useAuth();
  // Only fetch profile when authenticated to avoid a 401 that would trigger
  // the response interceptor's redirect-to-login on the public homepage.
  const { data: profile, isLoading, isError, refetch } = useQuery<UserProfile>({
    queryKey: ['userProfile'],
    queryFn: async () => {
      const res = await apiClient.get<UserProfile>('/users/me/profile');
      return res.data;
    },
    enabled: !!token,
    staleTime: 300_000,
  });

  if (token) {
    // Wait for profile to load to avoid flashing the wrong page. For returning
    // users the cache is warm (staleTime 5 min) so this is near-instant.
    if (isLoading) {
      return (
        <div className="flex min-h-screen items-center justify-center">
          <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
        </div>
      );
    }
    // Every post-auth flow (guest start, login, signup, Google callback) lands
    // here, so this is the single place that returns a user to the protected
    // page they originally opened (e.g. /train from a newsletter link). Without
    // it, zero-game signups would land on the import page and the Train/Bots
    // intent would be lost.
    const returnTo = peekReturnTo();
    if (returnTo !== null) {
      return <Navigate to={returnTo} replace />;
    }
    // Bug fix: without a profile (the API is down) everybody looked like an account without games
    // and was sent to the import page. Stay here: a refetch after the outage redirects. The buttons
    // are for a failure that is not an outage, since this page has no navigation.
    if (isError && profile === undefined) {
      return (
        <div
          className="flex min-h-screen flex-col items-center justify-center px-4"
          data-testid="home-profile-error"
        >
          <LoadError resource="your profile" variant="centered" className="flex-none py-6" />
          <div className="flex gap-3">
            <Button data-testid="btn-home-profile-retry" onClick={() => void refetch()}>
              Try again
            </Button>
            <Button variant="brand-outline" data-testid="btn-home-profile-logout" onClick={logout}>
              Logout
            </Button>
          </div>
        </div>
      );
    }
    // Guests land on Train, the hero feature, which works without an import.
    // They used to land on the import page, where a large share of guests who
    // never came back left without importing (2026-12 retention analysis).
    if (profile?.is_guest) {
      return <Navigate to="/train" replace />;
    }
    // Registered accounts with games land on the section they used last (the
    // games library when none is stored, see lib/lastSection.ts); without games,
    // on the import page.
    const hasGames = hasImportedGames(profile);
    return <Navigate to={hasGames ? lastSectionLandingPath() : '/library/import'} replace />;
  }

  return <HomePageContent />;
}

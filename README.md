<p align="center">
  <img src="frontend/public/icons/logo-128.png" alt="FlawChess logo" width="128" />
</p>

<h1 align="center">FlawChess</h1>

<p align="center">
  <em>Engines are flawless, humans play FlawChess</em>
</p>

<p align="center">
  Live at <a href="https://flawchess.com"><strong>flawchess.com</strong></a>
</p>

<p align="center">
  <a href="https://github.com/flawchess/flawchess/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/flawchess/flawchess/actions/workflows/ci.yml/badge.svg" /></a>
  <a href="https://github.com/flawchess/flawchess/actions/workflows/github-code-scanning/codeql"><img alt="CodeQL" src="https://github.com/flawchess/flawchess/actions/workflows/github-code-scanning/codeql/badge.svg" /></a>
  <a href="https://docs.renovatebot.com"><img alt="Renovate" src="https://img.shields.io/badge/renovate-enabled-brightgreen?logo=renovatebot" /></a>
  <img alt="License" src="https://img.shields.io/badge/license-AGPL--3.0-blue" />
  <img alt="Python" src="https://img.shields.io/badge/python-3.14-blue" />
  <img alt="React" src="https://img.shields.io/badge/react-19-blue" />
  <img alt="FastAPI" src="https://img.shields.io/badge/fastapi-0.141-green" />
  <img alt="PostgreSQL" src="https://img.shields.io/badge/postgresql-18-blue" />
</p>

## What is FlawChess?

A free, open-source chess analysis and training platform. Import your games from chess.com and lichess, let Stockfish find the flaws in every game, and train on puzzles built from your own blunders. It also covers openings, endgames, and time management, and includes the FlawChess Engine, which ranks moves by the practical score you'll actually achieve against a real opponent at your level, not the objective-best move a conventional engine would play.

![Personalized puzzle built from one of your own blunders](frontend/public/screenshots/personalized-puzzle.png)

## Features

- **Personalized training**: four modes on a schedule of training days you pick, with a session streak.
  - **Personalized Puzzles**: a spaced-repetition drill built from your own blunders rather than a generic puzzle set. Each session mixes real blunders with quiet positions where several moves are fine, so you commit to "one critical move or several fine moves?" before playing; positions you miss come back after 4 days and ones you solve after 10, until solved twice in a row and retired. Mastered and parked puzzles stay browsable in an Archive tab.
  - **Blunder Check**: not deep calculation, just a quick sanity check. Move sequences from real games are replayed, and you call each move good or blunder before it's played, then find a better move. The blunders are facepalm blunders matched to your level, so the drill builds the habit of a fast last look before committing to a move.
  - **Threat Check**: many blunders are a threat you missed. A sequence from a real game is replayed, and after each opponent move you have 12 seconds to draw the biggest threat as an arrow, or to call that there is none. After the last question you play a good move yourself, without a clock.
  - **Sparring**: a full game against one of the named bots, with the same checks at every move from move 6 on: draw the bot's threat, judge whether one move or several are fine, confirm your move. You get points for the routine, not just the result.
- **Game & tactic analysis**: Stockfish over your entire game history, with every mistake tagged by the tactic behind it (fork, pin, skewer, and 20+ motifs), blunder-rate trends over time, facepalm blunders (the ones that should have been easy to see at your level), and gem-move detection for the only good move most players at your rating would miss, plus an Explain bar on every mistake and blunder that plays the better move (Best) or the refutation (Punish) right on the board.
- **FlawChess Engine**: an in-browser engine that ranks your moves by expected practical score: the best move you'll actually pull off against an opponent who defends like a real player at your level. Fuses Stockfish's objective evaluation with Maia's human move-prediction (expectimax inside an MCTS budget allocator), and surfaces the traps and swindles a conventional engine ignores.
- **Human-like bots**: 36 named opponents driven by the FlawChess Engine, spanning four playing styles (Attacker, Trickster, Grinder, Wall) at nine levels, rated from about 800 to above 2400 on the Lichess scale, each a fully pinned personality with its own opening book, resign and draw-offer policy, and bio. Clocked play, and every finished game lands in your library as an analyzable game like any other.
- **Endgame analytics**: WDL by endgame type (rook, minor piece, pawn, queen, mixed), conversion rates when up material and recovery rates when down, Endgame ELO timeline per platform/time control, and LLM-narrated personalized feedback explaining what your stats mean.
- **Opening explorer & insights**: step through any position and see your WDL per candidate move; an automatic 16-half-move scan surfaces opening strengths and weaknesses with deep-links into the explorer; works for scouting opponents too.
- **Time management stats**: clock advantage/deficit at endgame entry, performance under matching time pressure vs opponents, flag rates per time control.
- **Opening comparison & tracking**: bookmark openings and compare WDL trends over time, filter by time control to see what works where.
- **System opening filter**: filter by your pieces only to analyze system openings like the London across all opponent variations.
- **Cross-platform import**: combine chess.com and lichess games, filter by color, time control, rated games and recency, and choose in Settings whether bot games count.
- **Mobile-friendly PWA**: installable on Android and iOS, optimized for touch.
- **Open source**: self-hostable, AGPL-3.0 licensed.

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | FastAPI, Python 3.14, SQLAlchemy 2.x, Alembic |
| Frontend | React 19, TypeScript, Vite 8, Tailwind CSS |
| Database | PostgreSQL 18 |
| Chess | python-chess (Zobrist hashing), chess.js, react-chessboard |
| Auth | FastAPI-Users (JWT + Google OAuth) |
| Monitoring | Sentry |
| Hosting | Docker Compose, Caddy (auto-TLS), Hetzner Cloud CPX42 (8 vCPU, 16 GB RAM, 160 GB NVMe) |

## Engine Binaries (GPLv3 License Note)

The files `frontend/public/engine/stockfish-18-lite-single.js` and `frontend/public/engine/stockfish-18-lite-single.wasm` are vendored from the `stockfish` npm package v18.0.8 ([nmrugg/stockfish.js](https://github.com/nmrugg/stockfish.js)) and are licensed under the [GNU General Public License v3 (GPL-3.0)](https://www.gnu.org/licenses/gpl-3.0.html). These binaries are loaded in a dedicated Web Worker process, which keeps the GPL non-infective for the FlawChess application code (Worker process boundary). All other FlawChess code is AGPL-3.0 licensed (see the LICENSE file).

- Package: `stockfish` v18.0.8
- Vendored files: `stockfish-18-lite-single.js`, `stockfish-18-lite-single.wasm`
- License: GPL-3.0
- Source: https://github.com/nmrugg/stockfish.js

## Sound Assets

The files under `frontend/public/sound/` come from four sources. Check which group
a file belongs to before assuming its license.

**1. `Move.mp3` and `LowTime.mp3`** — `Move.mp3` is cut from a recording downloaded from
[sounddino.com](https://sounddino.com/en/effects/chess/) on 2026-08-13:
`/mp3/6/the-sound-of-arranging-pieces-one-by-one-on-a-chessboard.mp3`, 2nd of 9
hits (at 2.83s). The source is a multi-hit field recording rather than a
one-shot, so "which hit" is what makes the cut reproducible; it was isolated by
onset detection, cut to a 90ms window from 3ms before the attack, and faded out.

`LowTime.mp3` (the bot-game clock warning, a ticking clock) is from the same
site, downloaded on 2026-08-14: `clock-stopwatch-ticking.mp3` (title tag "Clock:
stopwatch ticking"), 6 ticks with onsets at 12.502 to 13.504s. It is not a
straight cut: each tick was extracted as its own 90ms grain (3ms pre-roll, 20ms
tail taper) and re-placed at 1.5x tempo, giving 7.5 ticks/s in 0.82s, which keeps
the pitch and the click transients intact. It was replaced by a Walnut clip on
2026-10-03 and restored from git history (commit `086099405`) on 2026-11-13. The
license note below applies to it as well.

**`Move` deliberately sits below the event sounds** (RMS ≈ 0.070 / 0.50 peak).
The move sound fires on every single ply, so at parity with capture and check it
dominates the mix and grates over a game, while a much quieter clip proved too
quiet to register. Keep the gap if you replace it.

sounddino.com publishes no license or terms page. Its only usage statement is the
category-page claim that the clips are royalty-free, require no attribution, and
are free for commercial use. We rely on that claim rather than on an explicit
per-file grant, which is a deliberate risk-based decision: this is a short generic
clip and replacing it is a one-file swap. **Do not describe these files as AGPLv3+
or CC0.** If a claim is ever raised, re-cut a replacement from a CC0 source
(Freesound filtered to CC0, or OpenGameArt) and update this section.

**2. `Coin.mp3`** — the Pixabay sound effect
[drop coin](https://pixabay.com/sound-effects/film-special-effects-drop-coin-384921/),
downloaded on 2026-11-12 and used under the
[Pixabay terms](https://pixabay.com/service/terms/) (Content License: free use
including commercial, no attribution required, modification allowed). The
download was trimmed to its first 0.45s and faded out. **Do not describe this
file as AGPLv3+ or CC0**: the Pixabay license does not allow distributing the
clip on its own, only as part of a larger work such as this app.

**3. Everything else** (`Capture.mp3`, `Check.mp3`, `Checkmate.mp3`,
`GameStart.mp3`, `Defeat.mp3`, `Notify.mp3`, `FullScore.mp3`,
`PartialScore.mp3`, `WinChime.mp3`) — the self-authored, synthesized "Walnut"
set (wood clicks and marimba), released CC0 (no attribution required). Each
clip was level-matched to the clip it replaced, so the relative loudness of the
set is unchanged. This replaced a mix of sounddino cuts and lila `sfx` clips
(AGPLv3+, by Enigmahack); none of the lila files remain.

`WinChime.mp3` plays only at the two moments that end something: a bot-game
win, and a Train session that finishes in the green band (≥75%). A fully solved
single puzzle plays `FullScore.mp3` instead, so one puzzle does not sound like
the whole session. Keep the distinction if either is re-cut: they are
deliberately at the same level, so only the phrase separates them.

Points landing in the Train session score (blunder check and personalized
puzzles) play `Coin.mp3`, one per point, overlapping.

`Question.mp3` (the blunder-check question) is the first two tones of the Walnut
low-time clip that `LowTime.mp3` used to be (that pair played twice; the clip is
in git history at commit `516a64af7`): `ffmpeg -i LowTime.mp3 -t 0.455 -af
afade=t=out:st=0.44:d=0.015`. It is part of the Walnut set and independent of the
current ticking `LowTime.mp3`.

**4. `Belt.mp3`** (a new Sparring belt), a koto, and **`Sparring.mp3`** (Start on
the Sparring card), a shakuhachi: both synthesized by
`scripts/gen_sparring_sounds.py` without samples, released CC0. They are as loud
as `WinChime.mp3`, which weekly medals keep.

Note on lila's sound sets, should any be vendored again: only `sfx`, `piano`,
`futuristic`, `nes` (Enigmahack, AGPLv3+) and `lisp` (CC BY-NC-SA 4.0,
NonCommercial so unusable here) carry a license in lila's `COPYING.md`. Its
default `standard` set is **not** among them and falls under the catch-all "The
other sounds in public/sound" bullet in that file's **Exceptions (non-free)**
section, so it must not be vendored.

## Getting Started

### Prerequisites

- Python 3.14 + [uv](https://docs.astral.sh/uv/)
- Node.js 20+
- Docker

### Setup

```bash
git clone https://github.com/flawchess/flawchess.git
cd flawchess
cp .env.example .env  # Edit with your settings
bin/run_local.sh
```

The script starts PostgreSQL (Docker), installs dependencies, runs migrations, seeds the openings reference table, installs the pinned Stockfish binary (via `bin/install_stockfish.sh` — same release and SHA-256 as the prod Docker image), and launches both backend and frontend. The API is at `http://localhost:8000` (docs at `/docs`), frontend at `http://localhost:5173`.

> **Note:** Google OAuth and Sentry are optional — the app works with email/password auth and without error monitoring. Leave those `.env` values empty to skip them.

> **Stockfish:** `bin/install_stockfish.sh` installs the pinned `sf_18` binary for your platform (Linux x86_64, macOS Apple Silicon, or macOS Intel) to `~/.local/stockfish/sf`, SHA-256 verified. The backend auto-discovers it (no `STOCKFISH_PATH` needed in dev); set `STOCKFISH_PATH` only to point at a binary in a non-standard location. Other platforms: install Stockfish manually and set `STOCKFISH_PATH`.

### Running Tests

```bash
uv run pytest          # Run all tests (serial)
uv run pytest -x       # Stop on first failure
uv run pytest -n auto  # Run in parallel across all CPU cores (much faster locally)
```

Each test run, and each `pytest-xdist` worker under `-n auto`, gets its own database cloned from a migrated template, so parallel and concurrent runs are fully isolated. `-n auto` is roughly 2x faster than serial on a multi-core machine. The template auto-refreshes whenever you add a migration, so there is no manual rebuild step. CI runs the suite serially for deterministic, bisectable logs; `-n auto` is a local convenience.

### Test Coverage

Backend uses `pytest-cov` (already in dev dependencies):

```bash
uv run pytest --cov=app --cov-report=term-missing   # Terminal report with missing lines
uv run pytest --cov=app --cov-report=html           # HTML report at htmlcov/index.html
```

Frontend uses Vitest's coverage (v8 provider):

```bash
cd frontend
npx vitest run --coverage                           # Terminal + HTML at coverage/index.html
```

### Linting & Type Checking

```bash
uv run ruff check .           # Backend lint
uv run ruff format .          # Backend format
uv run ty check app/ tests/ scripts/   # Backend type check (zero errors required)
cd frontend && npm run lint   # Frontend lint
```

The CI pipeline runs these in order: ruff (lint) → [ty](https://github.com/astral-sh/ty) (type check) → pytest (tests). All three must pass.

## Remote Stockfish Worker

Want to help out? You can run a standalone Stockfish worker to support the FlawChess server and speed up game analysis. No Docker or full dev setup required. See [REMOTE_WORKER.md](REMOTE_WORKER.md) for setup instructions (Linux, macOS, and Windows).

## Backups & Recovery

Two independent layers:

1. **Hetzner whole-server snapshots:** daily, 7-day rolling retention, managed by Hetzner. The fast path
   after a disk or server loss.
2. **Offsite logical dumps on Backblaze B2:** a nightly `pg_dump` of both databases and the roles, encrypted
   with [age](https://age-encryption.org) to a key that is not on the server, and stored under Object Lock
   with a server key that cannot delete. 14 daily backups, and the first backup of each month is kept for
   12 months. This layer covers damage noticed after day 7, losing the Hetzner account, and a compromised
   server.

- **Data loss window:** up to 24 hours (no WAL archiving, no point-in-time recovery)
- **Monitoring:** the morning health check fails when the newest complete backup is too old
- **Restore test:** `bin/restore_drill.sh` restores a backup into a throwaway container, run monthly

Setup, the restore procedure and key handling: [docs/restore-runbook.md](docs/restore-runbook.md).

## Changelog & Releases

Release notes are published per milestone on the [GitHub Releases](https://github.com/flawchess/flawchess/releases) page. The full history across all milestones lives in [CHANGELOG.md](CHANGELOG.md), which follows a [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) -inspired format.

## Contributing

Contributions are welcome. Please open an issue to discuss a feature or bug before submitting a pull request — this keeps effort aligned and avoids duplicate work.

Code style:
- Python: [Ruff](https://docs.astral.sh/ruff/) for linting and formatting, [ty](https://github.com/astral-sh/ty) for static type checking — `uv run ty check app/ tests/ scripts/` must pass with zero errors
- TypeScript: ESLint (`npm run lint` in the `frontend/` directory)

## License

AGPL-3.0 — see [LICENSE](LICENSE). If you run a modified version of FlawChess as a network
service, the AGPL requires you to make your modified source available to its users (see
LICENSE §13).

## Links

- Live app: https://flawchess.com
- Contact: support@flawchess.com

#!/usr/bin/env node
/**
 * persona-match.mjs: named bots play each other, to rate bots that are too weak for the engine anchors of
 * `calibration-harness.mjs`. The bottom row (Phase 289) is measured against the row above it, whose ratings are known.
 *
 * Both sides play through the app's `selectBotMove` with the settings the app gives them (`personaBotSettings`). Only
 * bots without search: a searching bot belongs into the harness.
 *
 * Each game is counted twice: at the moment the harness would have adjudicated it, which is how the opponents
 * themselves were rated and what the fit uses, and played out to the end as in the app. `--books` starts from the
 * initial position with the bots' opening books, as in the app; the default starts from the harness openings without
 * books, again like the ratings of the opponents.
 *
 * Usage (needs `maia_gpu_server.py`, or a lot of patience):
 *   CALIBRATION_MAIA_SOCKET=<socket> node --import ./scripts/lib/frontend-alias-hook.mjs scripts/persona-match.mjs \
 *     --bots attacker-600,wall-600 --opponents attacker-800,wall-800 --games 150 [--books] [--seed 1] --out <rows.tsv>
 *
 * The output has the columns of `reports/data/persona-calibration-cells.tsv` (the adjudicated results).
 */
import fs from 'node:fs';
import path from 'node:path';
import { parseArgs } from 'node:util';

import { loadOpeningPrefixSet } from '@/lib/openings';
import { mulberry32 } from '@/lib/engine/botSampling';
import { styleBookWeighting } from '@/lib/engine/botStyle';
import { selectBookMove } from '@/lib/engine/openingBook';
import { selectBotMove } from '@/lib/engine/selectBotMove';
import { styleLinesFor } from '@/lib/engine/styleOpeningLines';
import { personaBotSettings } from '@/lib/personas/personaBotSettings';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import { HUMAN_BLEND } from '@/lib/playStyle';
import { applyUciMove, classifyTerminalResultWhitePov, evaluateNonTerminalCutoffsWhitePov } from './lib/calibration-game-loop.mjs';
import { OPENING_BOOK } from './lib/calibration-openings.mjs';
import { makeNodeProviders } from './lib/calibration-providers.mjs';
import { createMaiaSession, FRONTEND_DIR, resolveFrontendModule } from './lib/node-engine-providers.mjs';
import { createStockfishPool } from './lib/stockfish-pool.mjs';

/** Games in flight. They share the GPU's batches, so more of them cost little. */
const PARALLEL_GAMES = 48;
const STOCKFISH_PROCESSES = 4;
/** Nobody mates by then: a draw. Counted in half-moves. */
const PLAYED_OUT_PLY_CAP = 400;
/** Keeps the random numbers of one pairing's games apart from another's. */
const PAIRING_SEED_STEP = 100_003;
const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

const { values: args } = parseArgs({
  options: {
    bots: { type: 'string' },
    opponents: { type: 'string' },
    games: { type: 'string', default: '150' },
    seed: { type: 'string', default: '1' },
    books: { type: 'boolean', default: false },
    out: { type: 'string' },
  },
});

function personasOf(list) {
  return list.split(',').map((id) => {
    const persona = PERSONA_REGISTRY[id];
    if (persona === undefined) throw new Error(`unknown bot ${id}`);
    if (persona.blend !== HUMAN_BLEND) throw new Error(`${id} searches: measure it with calibration-harness.mjs`);
    return persona;
  });
}

const engines = {};

/** The app's opening book, as `resolveBookMove` in useBotGameEngineDispatch.ts applies it. */
async function bookMove(chess, persona, rng) {
  const { botElo, style } = personaBotSettings(persona);
  const side = chess.turn();
  const history = chess.history();
  const policy = await engines.policy(chess.fen(), botElo, side);
  const weighting = styleBookWeighting(styleLinesFor(persona.style, side), history, style.bookBoost);
  return selectBookMove(history, chess.moves({ verbose: true }), engines.prefixSet, policy, rng, weighting);
}

async function botMove(chess, player, rng) {
  if (player.inBook) {
    const move = await bookMove(chess, player.persona, rng);
    if (move !== null) return move;
    player.inBook = false;
  }
  const { botElo: elo, blend, style, samplingTemperature } = personaBotSettings(player.persona);
  return selectBotMove(chess.fen(), { elo, blend, budget: {}, style, samplingTemperature }, { policy: engines.policy, rng });
}

/** One game; both results are 'white_win' | 'black_win' | 'draw'. */
async function playGame(white, black, startFen, rng) {
  const chess = new engines.Chess(startFen);
  const players = { w: { persona: white, inBook: args.books }, b: { persona: black, inBook: args.books } };
  const sustainState = { side: null, count: 0 };
  let adjudicated = null;
  for (let ply = 1; ; ply++) {
    applyUciMove(chess, await botMove(chess, players[chess.turn()], rng));
    const terminal = classifyTerminalResultWhitePov(chess);
    if (terminal !== null) return { adjudicated: adjudicated ?? terminal.result, playedOut: terminal.result, plies: ply };
    if (adjudicated === null) {
      const { cutoff } = await evaluateNonTerminalCutoffsWhitePov({ pool: engines.pool, fen: chess.fen(), ply, sustainState });
      adjudicated = cutoff?.result ?? null;
    }
    if (ply >= PLAYED_OUT_PLY_CAP) return { adjudicated: adjudicated ?? 'draw', playedOut: 'draw', plies: ply };
  }
}

/** The bot's `[wins, draws, losses]` index of a result. */
function outcomeIndex(result, botIsWhite) {
  if (result === 'draw') return 1;
  return (result === 'white_win') === botIsWhite ? 0 : 2;
}

/** The rows for `reports/data/persona-calibration-cells.tsv`. */
function writeRows(pairings) {
  if (!args.out) return;
  const lines = ['persona_id\tstyle\trung\tblend\tbot_elo\tanchor\twins\tdraws\tlosses\tbeyond_ladder'];
  for (const { bot, opponent, adjudicated } of pairings) {
    lines.push([bot.id, bot.style, bot.rung, bot.blend, bot.botElo, opponent.id, ...adjudicated, 'false'].join('\t'));
  }
  fs.writeFileSync(args.out, `${lines.join('\n')}\n`);
}

async function main() {
  const bots = personasOf(args.bots);
  const opponents = personasOf(args.opponents);
  const games = Number(args.games);
  // The app fetches its list of openings from its own server.
  globalThis.fetch = async (url) => new Response(fs.readFileSync(path.join(FRONTEND_DIR, 'public', url)));

  const { ort, session } = await createMaiaSession();
  engines.pool = await createStockfishPool({ size: STOCKFISH_PROCESSES });
  engines.policy = makeNodeProviders(session, ort, null).policy;
  engines.Chess = (await resolveFrontendModule('chess.js')).Chess;
  engines.prefixSet = await loadOpeningPrefixSet();

  const pairings = bots.flatMap((bot) =>
    opponents.filter((o) => o.id !== bot.id).map((opponent) => ({ bot, opponent, adjudicated: [0, 0, 0], playedOut: [0, 0, 0], plies: 0 })),
  );
  // Round by round and saved after every game, so that an interrupted run leaves about equally many games per pairing.
  const jobs = Array.from({ length: games }, (_, game) => pairings.map((pairing, index) => ({ pairing, index, game }))).flat();
  const startedAt = performance.now();
  await Promise.all(
    Array.from({ length: PARALLEL_GAMES }, async () => {
      for (let job = jobs.shift(); job !== undefined; job = jobs.shift()) {
        const { pairing, index, game } = job;
        const botIsWhite = game % 2 === 0;
        const sides = botIsWhite ? [pairing.bot, pairing.opponent] : [pairing.opponent, pairing.bot];
        // Each opening is played with both colors.
        const startFen = args.books ? START_FEN : OPENING_BOOK[Math.floor(game / 2) % OPENING_BOOK.length].fen;
        const rng = mulberry32(Number(args.seed) + index * PAIRING_SEED_STEP + game);
        const result = await playGame(...sides, startFen, rng);
        pairing.adjudicated[outcomeIndex(result.adjudicated, botIsWhite)]++;
        pairing.playedOut[outcomeIndex(result.playedOut, botIsWhite)]++;
        pairing.plies += result.plies;
        writeRows(pairings);
      }
    }),
  );

  for (const { bot, opponent, adjudicated, playedOut, plies } of pairings) {
    console.log(`${bot.id} - ${opponent.id}: adjudicated ${adjudicated.join('/')}, played out ${playedOut.join('/')}, ${(plies / games).toFixed(0)} plies`);
  }
  console.log(`${pairings.length * games} games in ${((performance.now() - startedAt) / 1000).toFixed(0)} s`);
  engines.pool.quitAll();
  process.exit(0);
}

await main();

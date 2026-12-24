#!/usr/bin/env node
/**
 * Compares the GPU server's move probabilities with the wasm model's on the calibration openings, at three ratings.
 * Needs a running `maia_gpu_server.py`.
 *
 * Run via: CALIBRATION_MAIA_SOCKET=<socket> node --import ./scripts/lib/frontend-alias-hook.mjs \
 *   scripts/lib/maia-socket-session.check.mjs
 */
import assert from 'node:assert/strict';
import { createMaiaSession } from './node-engine-providers.mjs';
import { makeNodeProviders, resetMaiaRunMemo } from './calibration-providers.mjs';
import { OPENING_BOOK } from './calibration-openings.mjs';

const ELOS = [700, 1500, 2300];
/**
 * The model computes in half precision, so backends never agree exactly: onnxruntime's CPU runs with and without graph
 * optimization differ by 0.1 points at most and 0.24% of the probability on average.
 */
const MAX_PROBABILITY_DIFFERENCE = 0.02;
const MAX_MEAN_SHIFTED_PROBABILITY = 0.01;

async function probabilities({ ort, session }) {
  resetMaiaRunMemo();
  const { policy } = makeNodeProviders(session, ort, null);
  const out = [];
  const startedAt = performance.now();
  for (const { fen } of OPENING_BOOK) {
    for (const elo of ELOS) out.push(await policy(fen, elo, fen.split(' ')[1]));
  }
  return { out, msPerCall: (performance.now() - startedAt) / out.length };
}

assert.ok(process.env.CALIBRATION_MAIA_SOCKET, 'set CALIBRATION_MAIA_SOCKET');
const gpu = await probabilities(await createMaiaSession());
delete process.env.CALIBRATION_MAIA_SOCKET;
const wasm = await probabilities(await createMaiaSession());

let largest = 0;
let shifted = 0;
wasm.out.forEach((moves, i) => {
  assert.deepEqual(Object.keys(gpu.out[i]).sort(), Object.keys(moves).sort());
  for (const [uci, p] of Object.entries(moves)) {
    const difference = Math.abs(p - gpu.out[i][uci]);
    largest = Math.max(largest, difference);
    shifted += difference / 2 / wasm.out.length;
  }
});
console.log(
  `${wasm.out.length} positions, largest difference ${largest.toFixed(4)}, shifted on average ${shifted.toFixed(4)}; ` +
    `per call ${wasm.msPerCall.toFixed(1)} ms wasm, ${gpu.msPerCall.toFixed(1)} ms GPU`,
);
assert.ok(largest < MAX_PROBABILITY_DIFFERENCE);
assert.ok(shifted < MAX_MEAN_SHIFTED_PROBABILITY);
process.exit(0);

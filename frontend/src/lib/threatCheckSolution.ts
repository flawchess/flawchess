/**
 * Threat Check solution helpers (Phase 273, D-35, D-41, D-42, D-46): which lines a question's
 * solution shows as chips, the board overlay, and the avatar's copy. Pure, so the copy rules
 * (AC-12) are unit-testable.
 *
 * A question shows at most three lines (D-41, UAT): the drawn move when it was wrong, the threat,
 * and what the game itself continued with on the anchor (D-42). The grader's quiet and
 * near-threat lines are grading evidence and are never shown; its smaller threats (D-70) are
 * named and drawn thin beside the threat (Phase 282 D-29).
 */

import type { BoardArrow, SquareMarker } from '@/components/board/ChessBoard';
import { isFacepalmBlunder } from '@/lib/facepalm';
import { NO_GAME_MOVE_HEAD, gameBlunderParts } from '@/lib/gameBlunderSentence';
import type { GameBlunderPart, GameMoveHead } from '@/lib/gameBlunderSentence';
import { NEXT_MOVE_ARROW, THREAT_CHECK_ARROW_DRAWN_WRONG, THREAT_CHECK_ARROW_KEY } from '@/lib/theme';
import { isCorrect, lineSans, nullMoveFen, sameSquares } from '@/lib/threatCheckDrill';
import {
  SMALLER_THREAT_ARROW_WIDTH,
  TRAIN_GAME_MOVE_ARROW_WIDTH,
  TRAIN_PLAYED_MOVE_ARROW_WIDTH,
} from '@/lib/trainArrows';
import type { TrainRevealOverlay } from '@/lib/trainArrows';
import type { ChipGroup, RoleKey } from '@/lib/trainRevealLines';
import type { ThreatGradedLine, ThreatSolutionQuestion, ThreatWindowSolution } from '@/types/threatCheck';

/**
 * One line of a question's solution, as a chip of the shared chips row (`TrainLineChips`) plus
 * the moves it steps through. The chip roles are the reveal's: `your` is the drawn arrow, `best`
 * the threat, `game` what the game continued with. A catch is one chip holding both `your` and
 * `best`, as the reveal merges roles that share a first move.
 */
export interface SolutionLine {
  chip: ChipGroup;
  /** The position the line starts in: the opponent to move again, or the question itself. */
  startFen: string;
  ucis: string[];
  /** The board arrow's width: thin for a smaller threat (D-29), as the game move's own otherwise. */
  arrowWidth: number;
}

const SQUARES_LEN = 4;
// Other accepted moves named in the explanation and drawn as translucent arrows (D-66); the rest
// are counted (a key can hold a dozen). The smaller threats (D-29) take the same cap.
const ALSO_THREATS_SHOWN = 3;
// Ranks a mate above any material swing.
const MATE_WEIGHT = 1000;

/** Chip labels by role; a catch joins the first two with " = " like the reveal's merged chips. */
const ROLE_LABEL: Record<RoleKey, string> = { your: 'Arrow', best: 'Threat', game: 'Game' };

/**
 * The game's punishing reply, for the question it punished: the anchor, the last question a
 * solution carries once it was reached. Bug fix (273 close review): passed for every question, a
 * move on the same squares in an earlier question's key was shown as that question's threat,
 * ahead of a heavier one (D-57).
 */
export function refutationFor(solution: ThreatWindowSolution, question: ThreatSolutionQuestion): string | null {
  return solution.questions.at(-1)?.question_idx === question.question_idx ? solution.refutation_uci : null;
}

/**
 * The threat a question's solution shows (D-41): the drawn move when it was a catch, else the
 * move the game punished with when it is an accepted answer (D-33), else the best accepted
 * move. Null when the position holds no threat.
 */
export function primaryThreatUci(question: ThreatSolutionQuestion, refutationUci: string | null): string | null {
  if (question.verdict !== 'threat') return null;
  const keys = question.key_ucis;
  const drawn = keys.find((uci) => sameSquares(uci, question.arrow_uci));
  if (drawn !== undefined) return drawn;
  const punished = keys.find((uci) => sameSquares(uci, refutationUci));
  return punished ?? rankedThreats(question)[0] ?? null;
}

/**
 * A mate outranks any material; an engine-only threat ranks as no material. D-70: a capture
 * counts what it takes on its own square when that is more than the search forces (the grader's
 * size of a threat).
 */
function threatWeight(line: ThreatGradedLine | undefined): number {
  if (line === undefined) return 0;
  return line.mate_ply !== null ? MATE_WEIGHT : Math.max(line.material ?? 0, line.pays ?? 0);
}

/**
 * The accepted moves, the heaviest threat first (mate, then the most material; ties keep the
 * grader's line order). The key holds every forced win of the top material tier (D-55, D-62),
 * which can still be a dozen moves, and it is stored alphabetically.
 */
function rankedThreats(question: ThreatSolutionQuestion): string[] {
  const order = new Map(question.lines.map((line, index) => [line.move, index]));
  const rank = (uci: string): number => order.get(uci) ?? question.lines.length;
  return [...question.key_ucis].sort(
    (a, b) =>
      threatWeight(gradedLineFor(question, b)) - threatWeight(gradedLineFor(question, a)) || rank(a) - rank(b),
  );
}

function gradedLineFor(question: ThreatSolutionQuestion, uci: string | null): ThreatGradedLine | undefined {
  if (uci === null) return undefined;
  if (question.arrow_line !== null && sameSquares(question.arrow_line.move, uci)) return question.arrow_line;
  return question.lines.find((line) => sameSquares(line.move, uci));
}

/** A line the opponent plays after the player passes: the threat, or a wrong arrow's own line. */
function nullMoveLine(
  question: ThreatSolutionQuestion,
  uci: string,
  roles: RoleKey[],
  arrowColor: string,
  arrowWidth: number = TRAIN_PLAYED_MOVE_ARROW_WIDTH,
): SolutionLine | null {
  const startFen = nullMoveFen(question.fen);
  const ucis = gradedLineFor(question, uci)?.pv ?? [uci];
  const san = lineSans(startFen, ucis)[0];
  if (san === undefined) return null;
  return {
    chip: {
      key: roles[0] ?? 'best',
      roles,
      uci,
      san,
      label: roles.map((role) => ROLE_LABEL[role]).join(' = '),
      // The server's line, not a browser search: nothing pending, and no eval so no eval pill.
      // It seeds the move list's preview until the live engine line takes over.
      line: { moves: ucis, evalCp: null, evalMate: null },
      pending: null,
      quality: null,
      arrowColor,
    },
    startFen,
    ucis,
    arrowWidth,
  };
}

/** D-42: the move played in the game and the reply that punished it, on the anchor question. */
function gameLine(solution: ThreatWindowSolution, question: ThreatSolutionQuestion): SolutionLine | null {
  if (solution.played_uci === null || solution.refutation_uci === null) return null;
  const ucis = [solution.played_uci, solution.refutation_uci];
  const san = lineSans(question.fen, ucis)[0];
  if (san === undefined) return null;
  return {
    chip: {
      key: 'game',
      roles: ['game'],
      uci: solution.played_uci,
      san,
      label: ROLE_LABEL.game,
      line: { moves: ucis, evalCp: null, evalMate: null },
      pending: null,
      // An anchor is a blunder of the game (D-33); "???" by its facepalm score, as elsewhere.
      quality: 'blunder',
      facepalm: isFacepalmBlunder(solution.game_flaw?.facepalm_score),
    },
    startFen: question.fen,
    ucis,
    arrowWidth: TRAIN_GAME_MOVE_ARROW_WIDTH,
  };
}

/**
 * The lines of one question in the reveal's chip order: a wrong arrow's own line (D-35), the
 * threat, and the game's continuation on the last reached question (the server sends it only
 * once the anchor is reached). The grader's quiet and near-threat lines are never shown (D-41).
 */
export function solutionLines(
  solution: ThreatWindowSolution,
  question: ThreatSolutionQuestion,
  isLast: boolean,
): SolutionLine[] {
  const lines: (SolutionLine | null)[] = [];
  const threat = primaryThreatUci(question, refutationFor(solution, question));
  const drawn = question.arrow_uci;
  const caught = threat !== null && sameSquares(threat, drawn);
  if (drawn !== null && !isCorrect(question.result)) {
    // D-29: the colour says what the move is, not its grade (the score chip and the move chip's
    // mark carry that): an arrow on a smaller threat is a thin red one, any other wrong arrow grey.
    lines.push(
      question.result === 'smaller_threat'
        ? nullMoveLine(question, drawn, ['your'], THREAT_CHECK_ARROW_KEY, SMALLER_THREAT_ARROW_WIDTH)
        : nullMoveLine(question, drawn, ['your'], THREAT_CHECK_ARROW_DRAWN_WRONG),
    );
  }
  if (threat !== null) {
    // A catch is red like any threat (D-29), no longer the drill's green.
    lines.push(nullMoveLine(question, threat, caught ? ['your', 'best'] : ['best'], THREAT_CHECK_ARROW_KEY));
  }
  if (isLast) lines.push(gameLine(solution, question));
  return lines.filter((line): line is SolutionLine => line !== null);
}

/** The line a question's solution opens on: the threat, else the first one. */
export function defaultLineKey(lines: readonly SolutionLine[]): RoleKey | null {
  const threat = lines.find((line) => line.chip.roles.includes('best'));
  return (threat ?? lines[0])?.chip.key ?? null;
}

function arrowOf(line: SolutionLine): BoardArrow | null {
  const { uci, key, arrowColor } = line.chip;
  if (uci.length < SQUARES_LEN) return null;
  const squares = { startSquare: uci.slice(0, 2), endSquare: uci.slice(2, SQUARES_LEN) };
  if (key === 'game') {
    // The reveal's thin white game arrow, drawn over the wider ones.
    return { ...squares, color: NEXT_MOVE_ARROW, width: line.arrowWidth, onTop: true, layerKey: key };
  }
  return { ...squares, color: arrowColor ?? THREAT_CHECK_ARROW_KEY, width: line.arrowWidth, layerKey: key };
}

/**
 * Threats without a chip as arrows in the threat's red: the other accepted moves (D-66) and the
 * smaller threats (D-29, thin). The caller's chip focus never lights the accepted ones: they stay
 * translucent beside the shown threat, as a red herring's certified alternatives do on the puzzle
 * reveal. One arrow per from-to pair (a key can hold a square pair twice, once per promotion
 * piece).
 */
function threatArrows(ucis: readonly string[], width: number, layerPrefix: string): BoardArrow[] {
  const drawn = new Set<string>();
  const arrows: BoardArrow[] = [];
  for (const uci of ucis) {
    const pair = uci.slice(0, SQUARES_LEN);
    if (pair.length < SQUARES_LEN || drawn.has(pair)) continue;
    drawn.add(pair);
    arrows.push({
      startSquare: pair.slice(0, 2),
      endSquare: pair.slice(2),
      color: THREAT_CHECK_ARROW_KEY,
      width,
      layerKey: `${layerPrefix}-${arrows.length}`,
    });
  }
  return arrows;
}

/**
 * The question board's overlay before any line move: one arrow per chip in the chip's colour
 * (D-29: every threat red, a smaller one thin, a drawn arrow that is no threat neutral, the game
 * move the thin white arrow), the blunder badge on the game move, and beneath them one arrow per
 * other accepted move (`alsoUcis`, D-66) and one thin one per smaller threat (`smallerUcis`). The
 * caller dims everything but the lit chip with the reveal's `buildChipFocusOverlay`; the smaller
 * threats light with the threat chip (`litUcis`).
 */
export function solutionOverlay(
  lines: readonly SolutionLine[],
  alsoUcis: readonly string[] = [],
  smallerUcis: readonly string[] = [],
): TrainRevealOverlay {
  // The other threats first, so they paint beneath the chips' arrows.
  const arrows: BoardArrow[] = [
    ...threatArrows(alsoUcis, TRAIN_PLAYED_MOVE_ARROW_WIDTH, 'also'),
    ...threatArrows(smallerUcis, SMALLER_THREAT_ARROW_WIDTH, 'smaller'),
  ];
  const markers: SquareMarker[] = [];
  const markerOwners: Record<string, string> = {};
  for (const line of lines) {
    const arrow = arrowOf(line);
    if (arrow === null) continue;
    arrows.push(arrow);
    if (line.chip.quality !== 'blunder') continue;
    markers.push({ square: arrow.endSquare, severity: 'blunder', facepalm: line.chip.facepalm === true });
    markerOwners[arrow.endSquare] = line.chip.uci;
  }
  return { arrows, markers, alsoFineMoves: [], markerOwners };
}

/** What the avatar says about the game blunder below the divider, on the anchor question. */
export interface GameMoveCopy {
  parts: GameBlunderPart[];
  head: GameMoveHead;
  /** Said when nothing is known about the blunder (no parts): who played what, and the reply. */
  fallback: string;
}

function sideName(fen: string): string {
  return fen.split(' ')[1] === 'w' ? 'White' : 'Black';
}

/**
 * The game-move line of the anchor question (UAT): the blunder with its tags, type line and
 * facepalm score, the line the puzzle reveal and Blunder Check show. Null before the anchor.
 * "You played" only for the trainer's own game (AC-12); a foreign game names the side.
 */
export function gameMoveCopy(solution: ThreatWindowSolution, question: ThreatSolutionQuestion): GameMoveCopy | null {
  if (solution.played_uci === null || solution.refutation_uci === null) return null;
  const [played, reply] = lineSans(question.fen, [solution.played_uci, solution.refutation_uci]);
  if (played === undefined) return null;
  const flaw = solution.game_flaw;
  const who = solution.is_own ? 'You' : sideName(question.fen);
  const punished = reply === undefined ? '' : `, punished by ${reply}`;
  return {
    parts: gameBlunderParts({
      allowedTactic: flaw?.allowed_tactic ?? null,
      missedTactic: flaw?.missed_tactic ?? null,
      typeLine: flaw?.type_line ?? null,
      facepalmScore: flaw?.facepalm_score ?? null,
    }),
    head: {
      ...NO_GAME_MOVE_HEAD,
      san: played,
      quality: 'blunder',
      facepalmScore: flaw?.facepalm_score ?? null,
      facepalmType: flaw?.facepalm_type ?? null,
      facepalmTypeLine: flaw?.type_line ?? null,
      byOther: !solution.is_own,
    },
    fallback: `${who} played ${played} in the game${punished}.`,
  };
}

/** ", winning material" for the shown threat's line, in plain words (no ES percentages, D-41). */
function threatGain(question: ThreatSolutionQuestion, shown: string | null): string {
  const line = gradedLineFor(question, shown);
  if (line === undefined) return '';
  // A mate in one already shows as "#" on the move.
  if (line.mate_ply !== null) return line.mate_ply > 1 ? ', with mate to follow' : '';
  if (line.material !== null && line.material > 0) return ', winning material';
  // D-70: a capture that pays on its own square without a forced win behind it (the player may
  // have a stronger reply). It takes something; "winning" would claim more than the grader knows.
  return (line.pays ?? 0) > 0 ? ', taking material' : '';
}

function sanOf(question: ThreatSolutionQuestion, uci: string | null): string | null {
  if (uci === null) return null;
  return lineSans(nullMoveFen(question.fen), [uci])[0] ?? null;
}

interface AlsoThreat {
  uci: string;
  san: string;
}

/** The accepted moves beside the shown one, the heaviest first. Empty when there is no threat. */
function otherThreats(question: ThreatSolutionQuestion, shown: string | null): AlsoThreat[] {
  if (question.verdict !== 'threat') return [];
  const others: AlsoThreat[] = [];
  for (const uci of rankedThreats(question)) {
    if (sameSquares(uci, shown)) continue;
    const san = sanOf(question, uci);
    if (san !== null) others.push({ uci, san });
  }
  return others;
}

/** " Also a threat: Qh5, Nf5." for the accepted moves beside the shown one, else "". */
function alsoThreats(question: ThreatSolutionQuestion, shown: string | null): string {
  const others = otherThreats(question, shown);
  if (others.length === 0) return '';
  const more = others.length - ALSO_THREATS_SHOWN;
  const listed = others
    .slice(0, ALSO_THREATS_SHOWN)
    .map((other) => other.san)
    .join(', ');
  return more > 0 ? ` Also a threat: ${listed} and ${more} more.` : ` Also a threat: ${listed}.`;
}

/**
 * The moves the explanation names after "Also a threat" (D-66), for the board's translucent
 * arrows. The same list and cap as the copy, so the board never draws a move the text does not
 * name; the moves counted as "and N more" get no arrow.
 */
export function alsoThreatUcis(question: ThreatSolutionQuestion, refutationUci: string | null): string[] {
  return otherThreats(question, primaryThreatUci(question, refutationUci))
    .slice(0, ALSO_THREATS_SHOWN)
    .map((other) => other.uci);
}

/**
 * The smaller threats (D-70) of a threat question, the heaviest first: the paying captures below
 * the key's material tier. The drawn arrow is left out when it is one, since it has its own chip
 * and sentence. One entry per square pair.
 */
function smallerThreats(question: ThreatSolutionQuestion): AlsoThreat[] {
  if (question.verdict !== 'threat') return [];
  const smaller = question.lines
    .filter((line) => line.smaller && !sameSquares(line.move, question.arrow_uci))
    .sort((a, b) => threatWeight(b) - threatWeight(a));
  const seen = new Set<string>();
  const out: AlsoThreat[] = [];
  for (const line of smaller) {
    const pair = line.move.slice(0, SQUARES_LEN);
    const san = sanOf(question, line.move);
    if (seen.has(pair) || san === null) continue;
    seen.add(pair);
    out.push({ uci: line.move, san });
  }
  return out;
}

/** " Smaller threat: Bxd4." for the smaller threats beside the shown one (D-29), else "". */
function smallerThreatsCopy(question: ThreatSolutionQuestion): string {
  const smaller = smallerThreats(question);
  if (smaller.length === 0) return '';
  const head = smaller.length === 1 ? 'Smaller threat' : 'Smaller threats';
  const listed = smaller
    .slice(0, ALSO_THREATS_SHOWN)
    .map((other) => other.san)
    .join(', ');
  const more = smaller.length - ALSO_THREATS_SHOWN;
  return more > 0 ? ` ${head}: ${listed} and ${more} more.` : ` ${head}: ${listed}.`;
}

/**
 * The smaller threats the explanation names (D-29), for the board's thin red arrows. The same
 * list and cap as the copy, as `alsoThreatUcis`.
 */
export function smallerThreatUcis(question: ThreatSolutionQuestion): string[] {
  return smallerThreats(question)
    .slice(0, ALSO_THREATS_SHOWN)
    .map((other) => other.uci);
}

/**
 * The moves the board draws lit for the lit chip: its own, and with the threat chip the smaller
 * threats too, so they keep the threat's opacity (D-29) while the accepted alternatives stay
 * translucent (D-66). Null without a lit chip.
 */
export function litUcis(
  lines: readonly SolutionLine[],
  activeChip: RoleKey | null,
  smallerUcis: readonly string[],
): string[] | null {
  const lit = lines.find((line) => line.chip.key === activeChip)?.chip;
  if (lit === undefined) return null;
  return lit.roles.includes('best') ? [lit.uci, ...smallerUcis] : [lit.uci];
}

/**
 * A false alarm's copy follows the drawn move's own line. UAT: "wins nothing: no opponent move
 * wins material here" was shown for a move whose line won a pawn, and on borderline positions
 * whose near-threat moves do win material. D-65: a parry (the attacked piece steps aside, is
 * defended or sells itself) is named as one, since it is the arrow a pending capture invites.
 */
function falseAlarmExplanation(question: ThreatSolutionQuestion, arrow: string): string {
  const line = gradedLineFor(question, question.arrow_uci);
  if (line?.parry === true) return `${arrow} only saves a piece you could have taken. That is no threat.`;
  const wins = line !== undefined && (line.mate_ply !== null || (line.material ?? 0) > 0);
  if (wins) return `${arrow} wins material, but the engine does not rate it a threat.`;
  if (question.verdict === 'unclear') {
    return `${arrow} wins nothing. The position was borderline, without a clear threat.`;
  }
  return `${arrow} wins nothing: no opponent move wins material here.`;
}

/**
 * A wrong arrow on a threat question. D-62: a drawn move that forces material, but far less than
 * the heaviest forced win, is outside the key (with a queen en prise nearly every move wins
 * something); the copy grants it the material and names the bigger threat. D-67: a drawn move
 * that wins what the threat wins, only later (a waiting move with a piece en prise), is outside
 * the key too; "bigger" would be wrong for it, so the copy names the direct threat. D-70: a
 * capture that pays on its own square, below the tier, is a smaller threat: real, and said so.
 */
function wrongArrowExplanation(question: ThreatSolutionQuestion, arrow: string, threat: string, also: string): string {
  const line = gradedLineFor(question, question.arrow_uci);
  const wins = line !== undefined && line.forced && (line.material ?? 0) > 0;
  if (wins && line.delay) return `${arrow} wins material, but later. The direct threat was ${threat}.${also}`;
  return wins
    ? `${arrow} wins material, but there was a bigger threat: ${threat}.${also}`
    : `${arrow} is not the threat. The threat was ${threat}.${also}`;
}

/** The explanation of one question's grade. Neutral wording: never "your game" (AC-12). */
export function questionExplanation(question: ThreatSolutionQuestion, refutationUci: string | null): string {
  const arrow = sanOf(question, question.arrow_uci) ?? 'That move';
  const shown = primaryThreatUci(question, refutationUci);
  const threat = `${sanOf(question, shown) ?? ''}${threatGain(question, shown)}`;
  const also = `${alsoThreats(question, shown)}${smallerThreatsCopy(question)}`;
  switch (question.result) {
    case 'caught':
      return `Threat spotted: ${threat}.${also}`;
    case 'correct_none':
      return 'Right: no opponent move wins material here.';
    case 'accepted_unclear':
      return 'A borderline position: any answer counts.';
    case 'missed':
      return `The opponent threatened ${threat}.${also}`;
    case 'wrong_arrow':
      return shown === null
        ? `${arrow} wins nothing. The position was borderline, without a clear threat.`
        : wrongArrowExplanation(question, arrow, threat, also);
    case 'false_alarm':
      return falseAlarmExplanation(question, arrow);
    case 'timeout':
      return shown === null ? 'Time ran out. There was no threat.' : `Time ran out. The threat was ${threat}.${also}`;
    case 'smaller_threat':
      return `${arrow} is a threat, but there was a bigger one: ${threat}.${also}`;
  }
}

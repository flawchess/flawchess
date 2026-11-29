/**
 * Move info for the Analysis strip (the Explain bar's row) on moves that offer no Best / Punish
 * lines. The strip renders on every game-mode node, the root included, so the height-fitted board
 * never resizes between moves: a mistake or blunder gets its usual headline (move, badge, tactics,
 * facepalm score), any other move the badge the board shows on its target square and a word for
 * it, the root a "Starting position" label. Every layout, phones included (Phase 267 D-16).
 */

import type { SquareMarker } from '@/components/board/boardMarkers';
import type { FlawMarkerEntry } from '@/components/analysis/VariationTree';
import type { FlawMarker } from '@/types/library';
import { explainHeadline, type ExplainHeadline } from '@/lib/explainBar';
import { toFacepalmPct, typeLinePartText } from '@/lib/facepalm';

/** The board badges the strip can name, in the board's precedence order. */
export type MoveInfoQuality =
  | 'blunder'
  | 'mistake'
  | 'inaccuracy'
  | 'gem'
  | 'great'
  | 'best'
  | 'good'
  | 'book';

export type MoveInfo =
  /**
   * The root (no move yet). The strip still renders there: without it the footer appeared at
   * ply 1 and the height-fitted board shrank (Phase 267 UAT).
   */
  | { kind: 'start' }
  /** A main-line mistake or blunder: the same headline the Best / Punish row shows. */
  | { kind: 'flaw'; headline: ExplainHeadline }
  /** Any other move: its SAN and board badge (null when the board shows none). */
  | {
      kind: 'quality';
      san: string;
      quality: MoveInfoQuality | null;
      facepalm: boolean;
      /** Gem / great only, when the move list has its detection data: feeds the badge popover. */
      rarity?: MoveRarity;
    };

/** A gem's or great move's detection data, as the move-list popover shows it. */
export interface MoveRarity {
  tier: 'gem' | 'great';
  /** Maia probability (0..1) at the detection rung: popover only, the strip copy stays vague. */
  maiaProbability: number | null;
  /** The ELO-slider value the move was detected at. */
  elo: number | null;
  byOpponent: boolean;
}

export interface MoveInfoInputs {
  isGameMode: boolean;
  /** SAN of the move that led to the current node; null at the root. */
  san: string | null;
  /** Main-line ply of the current node, -1 off the main line. */
  landingPly: number;
  flawMarkers: FlawMarker[] | null | undefined;
  /** The board's square marker on the last move's target square, if any. */
  lastMoveMarker: SquareMarker | undefined;
  /** The current node's move-list marker entry (gem / great detection data), if any. */
  moveListMarker?: FlawMarkerEntry;
}

/** The move-list rarity data behind a gem / great badge; undefined when the entry lacks it. */
function moveRarity(quality: MoveInfoQuality | null, entry: FlawMarkerEntry | undefined): MoveRarity | undefined {
  if (entry === undefined) return undefined;
  if (quality === 'gem' && entry.gem === true) {
    return {
      tier: 'gem',
      maiaProbability: entry.gemMaiaProbability ?? null,
      elo: entry.gemElo ?? null,
      byOpponent: entry.gemByOpponent ?? false,
    };
  }
  if (quality === 'great' && entry.great === true) {
    return {
      tier: 'great',
      maiaProbability: entry.greatMaiaProbability ?? null,
      elo: entry.greatElo ?? null,
      byOpponent: entry.greatByOpponent ?? false,
    };
  }
  return undefined;
}

/** The flaw headline of a live-scored sideline blunder, or null when the entry carries no score. */
function liveFacepalmHeadline(san: string, entry: FlawMarkerEntry | undefined): ExplainHeadline | null {
  if (entry?.severity !== 'blunder' || entry.facepalmScore == null || entry.facepalmType == null) return null;
  return {
    san,
    severity: 'blunder',
    tactics: [],
    facepalmPct: toFacepalmPct(entry.facepalmScore),
    ...(entry.facepalmTypeLine != null ? { typeText: typeLinePartText(entry.facepalmTypeLine) } : {}),
    facepalmBadge: {
      score: entry.facepalmScore,
      typeLine: entry.facepalmTypeLine ?? null,
      byOpponent: entry.facepalmByOpponent ?? false,
    },
  };
}

/** The badge a square marker draws, following boardMarkers' precedence. */
function markerQuality(marker: SquareMarker): MoveInfoQuality | null {
  if (marker.severity != null) return marker.severity;
  if (marker.gem) return 'gem';
  if (marker.great) return 'great';
  if (marker.best) return 'best';
  if (marker.good) return 'good';
  if (marker.book) return 'book';
  return null;
}

/** What the strip says about the current move, or null when it has nothing to say. */
export function resolveMoveInfo(inputs: MoveInfoInputs): MoveInfo | null {
  const { isGameMode, san, landingPly, flawMarkers, lastMoveMarker, moveListMarker } = inputs;
  // Game mode only. Unlike the Best / Punish row it stays on during a Jump run: the strip
  // vanishing mid-run resized the height-fitted board (Phase 267 UAT).
  if (!isGameMode) return null;
  if (san === null) return { kind: 'start' };
  const headline = landingPly >= 0 ? explainHeadline(flawMarkers, landingPly) : null;
  // A flaw headline with tactics or a facepalm score says more than the badge's word; a bare
  // one ("Nxd6 ?") reads better as the worded badge, like every other move.
  if (headline !== null && (headline.tactics.length > 0 || headline.facepalmPct != null)) {
    return { kind: 'flaw', headline };
  }
  // Phase 266: a sideline blunder scored live reads like a stored one ("Qf6 ??: Facepalm score
  // 76%"). Off the main line only: there the stored headline above is the source.
  const live = landingPly < 0 ? liveFacepalmHeadline(san, moveListMarker) : null;
  if (live !== null) return { kind: 'flaw', headline: live };
  const quality = lastMoveMarker !== undefined ? markerQuality(lastMoveMarker) : null;
  const rarity = moveRarity(quality, moveListMarker);
  return {
    kind: 'quality',
    san,
    quality,
    facepalm: lastMoveMarker?.facepalm === true,
    ...(rarity !== undefined ? { rarity } : {}),
  };
}

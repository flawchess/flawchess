import type { ReactElement } from 'react';
import { Card, CardBody } from '@/components/ui/card';
import { EngineLines, EngineLinesSkeleton, engineLinesMinHeightPx } from '@/components/analysis/EngineLines';
import { PasteModal } from '@/components/analysis/PasteModal';
import type { PasteParseResult } from '@/lib/pastedGame';
import type { PvLine } from '@/hooks/uciParser';

/**
 * AnalysisDesktopCards — the Stockfish card (the two-column layout's pinned strip above the
 * tabs, Phase 267 D-02/D-09) and the paste modal. The 3-column layout's moves card and
 * desktop Maia panel went with that layout.
 */

/** Shown in place of the lines while Stockfish is switched off in Settings. */
const STOCKFISH_OFF_TEXT = 'Stockfish is off. Turn it on in Settings.';
/** Card-body chrome (px) on top of the engine-lines region (the body's p-2 and a 2px margin). */
const STOCKFISH_CARD_BODY_CHROME_PX = 18;

// ─── StockfishCard ──────────────────────────────────────────────────────────────

export type StockfishCardProps = {
  /** Stockfish lines setting (1-5): rows and skeleton rows. */
  sfLines: number;
  engineEnabled: boolean;
  engineLoading: boolean;
  reconciledPvLines: PvLine[];
  isAnalyzing: boolean;
  currentPly: number;
  position: string;
  boardFlipped: boolean;
  onMoveClick: (uciMoves: string[]) => void;
};

// Stockfish lines card (reconciled top-N over the grading union). No header: the on/off switch
// lives in Settings and the "Stockfish 18, depth N" label was dropped (Phase 267 UAT, the D-09
// follow-up), so the strip is just the lines. Its body
// keeps the lines' height (engineLinesMinHeightPx) while the engine starts, is off or
// searches, and the lines are compact, pinned rows (one row each, clipped instead of wrapping
// or scrolling), so the strip keeps one height on every move and the panel under it never
// jumps (Phase 267 AC-3: wrapping rows made it 19px taller in the 360px panel).
export function StockfishCard({
  sfLines,
  engineEnabled,
  engineLoading,
  reconciledPvLines,
  isAnalyzing,
  currentPly,
  position,
  boardFlipped,
  onMoveClick,
}: StockfishCardProps): ReactElement {
  return (
    <Card data-testid="analysis-engine-card">
      <CardBody
        className="p-2"
        style={{ minHeight: engineLinesMinHeightPx(sfLines, true) + STOCKFISH_CARD_BODY_CHROME_PX }}
      >
        {engineLoading ? (
          <EngineLinesSkeleton testId="analysis-engine-loading" rows={sfLines} compact />
        ) : !engineEnabled ? (
          <div data-testid="analysis-engine-off" className="flex h-full items-center px-2 text-sm text-muted-foreground">
            {STOCKFISH_OFF_TEXT}
          </div>
        ) : (
          <EngineLines
            pvLines={reconciledPvLines}
            maxLines={sfLines}
            isAnalyzing={isAnalyzing}
            startPly={currentPly}
            baseFen={position}
            flipped={boardFlipped}
            onMoveClick={onMoveClick}
            compact
            pinned
          />
        )}
      </CardBody>
    </Card>
  );
}

// ─── PasteModalNode ─────────────────────────────────────────────────────────────

export type PasteModalNodeProps = {
  pasteModalOpen: boolean;
  setPasteModalOpen: (open: boolean) => void;
  onLoad: (result: PasteParseResult, userColor: 'white' | 'black') => void;
  onSaved: (savedGameId: number) => void;
};

// The paste modal — rendered into both layout
// branches (two-column/mobile return at different points), mirroring the
// "analysis-page" testid pattern already used the same way. Only one branch
// mounts per render, and Dialog itself portals its content, so duplicating the
// render site across branches is safe and matches the existing per-branch
// pattern in this file rather than introducing a new one.
export function PasteModalNode({
  pasteModalOpen,
  setPasteModalOpen,
  onLoad,
  onSaved,
}: PasteModalNodeProps): ReactElement {
  return (
    <PasteModal open={pasteModalOpen} onOpenChange={setPasteModalOpen} onLoad={onLoad} onSaved={onSaved} />
  );
}

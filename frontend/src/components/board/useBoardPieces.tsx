import type { ReactElement } from 'react';
import type { PieceRenderObject } from 'react-chessboard';
import { useTheme, type ThemeId } from '@/lib/appTheme';

/**
 * Piece pictures of a theme by path (`…/wK.svg`), from scripts/gen_<theme>_theme_art.py.
 * `no-inline`: small enough to become data URIs in the bundle, which every theme would download.
 */
const EXILE_PIECE_URLS = import.meta.glob('../../assets/themes/exile/pieces/*.svg', {
  eager: true,
  query: '?url&no-inline',
  import: 'default',
}) as Record<string, string>;
const CHESS_CLOCK_PIECE_URLS = import.meta.glob('../../assets/themes/chess-clock/pieces/*.svg', {
  eager: true,
  query: '?url&no-inline',
  import: 'default',
}) as Record<string, string>;
const OLD_LIBRARY_PIECE_URLS = import.meta.glob('../../assets/themes/old-library/pieces/*.svg', {
  eager: true,
  query: '?url&no-inline',
  import: 'default',
}) as Record<string, string>;
const FROZEN_LAKE_PIECE_URLS = import.meta.glob('../../assets/themes/frozen-lake/pieces/*.svg', {
  eager: true,
  query: '?url&no-inline',
  import: 'default',
}) as Record<string, string>;
const ZEN_GARDEN_PIECE_URLS = import.meta.glob('../../assets/themes/zen-garden/pieces/*.svg', {
  eager: true,
  query: '?url&no-inline',
  import: 'default',
}) as Record<string, string>;
const FLAWCHESS_VALLEY_PIECE_URLS = import.meta.glob('../../assets/themes/flawchess-valley/pieces/*.webp', {
  eager: true,
  query: '?url&no-inline',
  import: 'default',
}) as Record<string, string>;

// Pictures, not inline SVG: their lighting filters are rasterized once per size and then reused
// for all 32 pieces. `draggable={false}` keeps the browser's own image drag out of dnd-kit's way.
function pictureOf(src: string): () => ReactElement {
  return function PiecePicture() {
    return <img src={src} alt="" draggable={false} className="pointer-events-none size-full select-none" />;
  };
}

function pieceSet(urls: Record<string, string>): PieceRenderObject {
  return Object.fromEntries(
    Object.entries(urls).map(([path, src]) => [
      path.split('/').pop()?.replace(/\.(svg|webp)$/, '') ?? path,
      pictureOf(src),
    ]),
  );
}

type PieceOptions = { pieces?: PieceRenderObject };

const LIBRARY_PIECES: PieceOptions = {};
const PIECES_BY_THEME: Record<ThemeId, PieceOptions> = {
  classic: LIBRARY_PIECES,
  'chess-clock': { pieces: pieceSet(CHESS_CLOCK_PIECE_URLS) },
  exile: { pieces: pieceSet(EXILE_PIECE_URLS) },
  'old-library': { pieces: pieceSet(OLD_LIBRARY_PIECE_URLS) },
  'frozen-lake': { pieces: pieceSet(FROZEN_LAKE_PIECE_URLS) },
  'zen-garden': { pieces: pieceSet(ZEN_GARDEN_PIECE_URLS) },
  'flawchess-valley': { pieces: pieceSet(FLAWCHESS_VALLEY_PIECE_URLS) },
};

/**
 * The active theme's piece set as a react-chessboard options fragment; empty for the library's
 * own set. Stable per theme, so it is safe in a memoized `options` object.
 */
export function useBoardPieces(): PieceOptions {
  return PIECES_BY_THEME[useTheme()];
}

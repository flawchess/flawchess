import type { SoundEvent } from '@/lib/sounds';

/**
 * Classify a stored SAN into the move-sound taxonomy: check marker (`+`/`#`)
 * wins, then capture marker (`x`), else a plain move. No `Chess` instance is
 * needed — chess.js already writes both markers into the SAN it returns from
 * `move()`, and this reproduces that same `inCheck / captured / plain`
 * precedence from the string alone. Castling (`O-O`/`O-O-O`) has no
 * dedicated clip in `SOUND_FILES`, so it deliberately falls through to the
 * plain move event.
 *
 * Lives outside `lib/sounds.ts` so tests that mock the sounds module wholesale
 * still get the real classification.
 */
export function classifySanSound(san: string): SoundEvent {
  if (san.includes('+') || san.includes('#')) return 'check';
  if (san.includes('x')) return 'capture';
  return 'move';
}

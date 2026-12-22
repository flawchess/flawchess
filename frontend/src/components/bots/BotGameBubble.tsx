/**
 * BotGameBubble: the in-game speech bubble
 * beside the bot's avatar. Purely presentational: no data fetching, no bot-
 * game domain logic — `useBotGameVoice` (the caller's job) decides WHICH
 * line is live; this component only renders it. Shares its border token
 * with `TrainBotBubble` (`TRAIN_BUBBLE_BORDER`) so the two bubble surfaces
 * read as one system, but is otherwise a sibling, not a variant: this
 * bubble keeps the avatar BESIDE the copy on every breakpoint (the fixed
 * two-line height needs a stable, non-stacking layout), carries no name
 * anywhere (both breakpoints show it in their player rows), and has no
 * timer, transition, animation or nonce-remount key of any kind.
 *
 * While there is nothing to say (no live line, no actions)
 * the bubble box is `invisible` — hidden, but still laid out at its full
 * fixed height, so the avatar keeps its place and the board's fit-to-
 * viewport measurement still sees a constant slot. Only the box hides;
 * the avatar stays as the bot's presence beside the board.
 *
 * Also renders in a PERSONA-LESS form when
 * `persona` is `null` but `actions` is supplied — a Custom game has no
 * persona to key copy off, but its bot can still offer a draw. That form
 * omits the avatar entirely and shows `BOT_DRAW_OFFER_FALLBACK_COPY`
 * (ignoring `line`, since there is no copy table to look it up in). This is
 * the ONLY persona-less copy; no other trigger gets a generic voice.
 */

import type { ReactElement, ReactNode } from 'react';
import { cn } from '@/lib/utils';
import { placeholderAvatarFor, resolveAvatarSrc } from '@/lib/personas/personaAvatars';
import { useThemedPersona } from '@/lib/personas/themedPersona';
import type { Persona } from '@/lib/personas/personaRegistry';
import { TRAIN_BUBBLE_BORDER } from '@/lib/theme';
import { botLineCopy, type BotLineKey } from '@/lib/botGameCopy';

/**
 * Avatar size for the in-game bubble — deliberately its own size, not
 * shared with `TrainBotBubble`'s Train-specific sizes; each surface picks
 * its own.
 *
 * 72px in the phone frame, 84px on desktop (`lg`): the bot's face is the point of
 * the immersive layout. The mobile cost is accepted (every px here is a px
 * the copy box and the board width do not get), and the height is constant
 * either way, so the fixed bubble slot measures the same on every render.
 */
export const BOT_GAME_AVATAR_CLASS = 'size-18 lg:size-21';

/**
 * The copy node's fixed-height + type-size classes: the min-height
 * is exactly two `text-sm` lines, so the slot never collapses when `line` is
 * `null` and never grows when it is set — the board's fit-to-viewport
 * measurement (`useFitBoardToViewport`) sees a constant height either way.
 *
 * `index.css` lifts `.text-sm` to 1rem/1.5rem on phones and unfolded foldables (the
 * mobile typography bump), so two lines are 48px there, not Tailwind's
 * default 40px. A single `min-h-10` would let the slot grow from 60px to 68px
 * the moment a line landed and push the board down 8px. Bug fix: the switch sat at
 * `sm`, so unfolded foldables got the 48px text in a 40px slot and the board moved.
 * `lg` is the first width where no orientation gets the lifted text.
 */
export const BOT_GAME_BUBBLE_COPY_CLASS = 'flex min-h-12 items-center text-sm lg:min-h-10';

/**
 * The generic offer sentence, used ONLY by the persona-less bubble form below.
 */
export const BOT_DRAW_OFFER_FALLBACK_COPY = 'The bot offers a draw';

export interface BotGameBubbleProps {
  /** `null` renders nothing UNLESS `actions` is supplied (see the
   * persona-less form in this file's header comment) — the copy tables are
   * keyed by `PersonaId`, and a Custom game has no persona. */
  persona: Persona | null;
  line: BotLineKey | null;
  /** Optional action row (e.g. a live draw offer's Accept/Decline),
   * rendered inside the bubble, below the copy. */
  actions?: ReactNode;
}

export function BotGameBubble({ persona, line, actions }: BotGameBubbleProps): ReactElement | null {
  const themed = useThemedPersona(persona);
  if (persona === null && actions === undefined) return null;

  const avatar = persona !== null ? placeholderAvatarFor(persona) : null;
  const avatarSrc = themed !== null ? resolveAvatarSrc(themed) : undefined;
  const copy =
    persona !== null ? (line !== null ? botLineCopy(line, persona.id) : '') : BOT_DRAW_OFFER_FALLBACK_COPY;
  const silent = copy === '' && actions === undefined;

  return (
    <div className="flex w-full items-start gap-2" data-testid="bot-game-bubble">
      {avatar !== null && (
        <span
          aria-hidden="true"
          className={cn(
            'flex shrink-0 items-center justify-center overflow-hidden rounded-full text-3xl',
            BOT_GAME_AVATAR_CLASS,
          )}
          style={{ backgroundColor: avatar.tint }}
          data-testid="bot-game-avatar"
        >
          {avatarSrc !== undefined ? (
            <img src={avatarSrc} alt="" loading="lazy" className="h-full w-full object-cover" />
          ) : (
            avatar.emoji
          )}
        </span>
      )}
      <div
        className={cn(
          'relative min-w-0 flex-1 rounded-2xl border-2 bg-background px-4 py-2',
          silent && 'invisible',
        )}
        style={{ borderColor: TRAIN_BUBBLE_BORDER }}
        data-testid="bot-game-bubble-box"
      >
        {/* Tail — a rotated square clipped to two of its borders, pointing
            left at the avatar (mirrors TrainBotBubble's `sm+` tail, applied
            unconditionally here since this bubble never stacks). */}
        <div
          aria-hidden="true"
          className="absolute -left-[7px] top-3 h-3 w-3 rotate-45 border-b-2 border-l-2 bg-background"
          style={{ borderColor: TRAIN_BUBBLE_BORDER }}
        />
        <div
          className={BOT_GAME_BUBBLE_COPY_CLASS}
          aria-live="polite"
          data-testid="bot-game-bubble-copy"
        >
          {copy}
        </div>
        {actions !== undefined && (
          <div className="mt-2 flex flex-wrap justify-end gap-2">{actions}</div>
        )}
      </div>
    </div>
  );
}

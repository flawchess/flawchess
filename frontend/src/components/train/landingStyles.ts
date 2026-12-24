/**
 * Shared sizing for the Train landing's cards.
 *
 * Desktop minimum height of the streak card and the mode cards: 12.625rem (202px),
 * the height of a collapsed mode card with a three-line pitch and a two-line launcher row ("Done
 * today, N points"). A floor instead of a grid stretch, so two cards side by side are level in every
 * collapsed state, and the open settings of one do not stretch the other. The
 * streak card is taller anyway (it stretches to the schedule card). A pitch of four lines on desktop
 * would need a higher floor. Phones stack the cards, so the minimum applies from `lg` only.
 */
export const TRAIN_LANDING_CARD_MIN_H_CLASS = 'lg:min-h-[12.625rem]';

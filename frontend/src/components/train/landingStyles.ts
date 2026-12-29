/**
 * Shared sizing for the Train landing's cards.
 *
 * Desktop minimum height of the mode cards: 16.125rem (258px), the height of the collapsed Sparring card
 * with its belt, a three-line pitch and a two-line launcher row ("Done today, N points"). The bands of the
 * other three hang less low, so they need a little less. A floor instead of a grid stretch, so two
 * cards side by side are level in every collapsed state, and the open info of one does not stretch the other. A pitch of four
 * lines on desktop would need a higher floor. Phones stack the cards, so the minimum applies from `lg` only.
 */
export const TRAIN_LANDING_MODE_CARD_MIN_H_CLASS = 'lg:min-h-[16.125rem]';

/** The streak card's floor: 12.625rem (202px). It is taller anyway, it stretches to the schedule card. */
export const TRAIN_LANDING_STREAK_CARD_MIN_H_CLASS = 'lg:min-h-[12.625rem]';

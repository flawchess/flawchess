/**
 * Shared sizing for the Train landing's cards.
 *
 * Desktop minimum height of the streak card, the mode cards and the teaser: 9.5rem,
 * the streak card's height with its phone-sized flame (6rem wide, about 7.3rem tall, plus the
 * card body's 2rem padding). It is a floor only. Every card is taller on desktop today: the
 * streak card grows its flame there and stretches to the schedule card, and the mode cards and
 * teaser hold a coach bubble. Phones stack the cards, so the minimum applies from `lg` only.
 */
export const TRAIN_LANDING_CARD_MIN_H_CLASS = 'lg:min-h-[9.5rem]';

import type { ReactElement } from 'react';
import { Hourglass } from './Hourglass';

/**
 * The slow motion beside the page: snow, dust, a falling leaf, cranes. Like `BoardBackdrop`, all of it is CSS
 * (`.theme-motion` in index.css), so a theme switch needs no render, and it is `display: none` on touch
 * screens, under prefers-reduced-motion and below `lg`. One strip per side of the page, two layers each;
 * the Zen Garden's cranes fly across both, so they have a layer of their own.
 *
 * `.theme-corner` holds the moving parts of the pictures in the page's lower corners: a clock hand, a
 * flame, the hourglass. It shows wherever those pictures do; without motion, its parts stand still.
 */
export function ThemeMotion(): ReactElement {
  return (
    <>
      <div aria-hidden="true" className="theme-motion" data-testid="theme-motion">
        <div className="theme-motion-left"><i className="theme-motion-far" /><i className="theme-motion-near" /></div>
        <div className="theme-motion-right"><i className="theme-motion-far" /><i className="theme-motion-near" /></div>
        <span className="theme-cranes">
          <b><b /><b /><b /><b /></b>
          <b><b /><b /></b>
        </span>
      </div>
      <div aria-hidden="true" className="theme-corner" data-testid="theme-corner">
        <i className="theme-corner-a" /><i className="theme-corner-b" />
        <Hourglass />
      </div>
    </>
  );
}

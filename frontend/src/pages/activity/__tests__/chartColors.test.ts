// The chart scripts get their colors as `var(--…)` strings. A variable that no theme defines paints
// black without any error, so check each one against index.css, in the dark and the light block.
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

import { ACTIVITY_CHART_COLORS } from '@/lib/theme';

const css = readFileSync(new URL('../../../index.css', import.meta.url), 'utf8');
const renderSource = readFileSync(new URL('../render.js', import.meta.url), 'utf8');
const chartSource = readFileSync(new URL('../charts.js', import.meta.url), 'utf8');

const SERIES_BLOCKS = 2; // one for the dark themes, one for the light ones

describe('activity chart colors', () => {
  const variables = Object.values(ACTIVITY_CHART_COLORS).flatMap((color) => color.match(/--[\w-]+/) ?? []);

  it.each(variables)('index.css defines %s', (name) => {
    const definitions = css.match(new RegExp(`^\\s*${name}:`, 'gm')) ?? [];
    expect(definitions.length).toBeGreaterThanOrEqual(SERIES_BLOCKS);
  });

  it('every color the chart scripts use is handed over', () => {
    const used = [...`${chartSource}${renderSource}`.matchAll(/\bc\.([a-z]+\d?)\b(?!\()/g)].map((m) => m[1] as string);
    // `values` belongs to a retention curve that is also called c.
    const known = new Set([...Object.keys(ACTIVITY_CHART_COLORS), 'values']);
    expect([...new Set(used)].filter((key) => !known.has(key))).toEqual([]);
  });
});

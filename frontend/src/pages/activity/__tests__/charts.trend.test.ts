// @vitest-environment jsdom
/** The line chart options behind the "Are we getting better?" cards. */
import { beforeAll, describe, expect, it } from 'vitest';

interface TrendOptions {
  labels: string[];
  series: {
    name: string;
    values: (number | null)[];
    color: string;
    band?: ([number, number] | [null, null])[];
  }[];
  marks?: number[];
  yMax?: number;
  title?: (label: string, i: number) => string;
  extra?: (i: number) => { k: string; v: string }[];
}

let lineChart: (host: HTMLElement, opts: TrendOptions) => void;

function draw(opts: TrendOptions): HTMLElement {
  document.body.innerHTML = '<div id="tip"></div><div data-chart-card><h3>T</h3><div id="host"></div></div>';
  const host = document.getElementById('host') as HTMLElement;
  Object.defineProperty(host, 'clientWidth', { value: 600, configurable: true });
  lineChart(host, opts);
  return host;
}

const LABELS = ['2026-08-24', '2026-09-07', '2026-09-21'];

describe('lineChart trend options', () => {
  beforeAll(async () => {
    await import('../charts.js');
    lineChart = (window as unknown as { __fc: { lineChart: typeof lineChart } }).__fc.lineChart;
  });

  it('shades the band only where the line has a point', () => {
    const host = draw({
      labels: LABELS,
      yMax: 1,
      series: [
        { name: 'Share', color: '#123456', values: [0.2, null, 0.4], band: [[0.1, 0.3], [null, null], [0.2, 0.6]] },
      ],
    });
    const band = host.querySelector('path[fill="#123456"]')?.getAttribute('d') ?? '';
    // Two upper and two lower corners; the gap must not reach the path as NaN or a zero.
    expect(band.match(/[ML]/g)).toHaveLength(4);
    expect(band).not.toMatch(/NaN|null|undefined/);
  });

  it('draws one dashed line per mark, between the labels', () => {
    const host = draw({
      labels: LABELS,
      series: [{ name: 'Share', color: '#000', values: [1, 2, 3] }],
      marks: [0.5, 2],
    });
    const xs = [...host.querySelectorAll('line[stroke-dasharray]')].map((line) => Number(line.getAttribute('x1')));
    const labelXs = [0, 1, 2].map((i) => 52 + ((600 - 14 - 52) * i) / 2);
    expect(xs[0]).toBeCloseTo((labelXs[0]! + labelXs[1]!) / 2);
    expect(xs[1]).toBeCloseTo(labelXs[2]!);
  });

  it('uses the given tooltip title and extra rows', () => {
    const host = draw({
      labels: LABELS,
      series: [{ name: 'Share', color: '#000', values: [1, 2, 3] }],
      title: (label, i) => `group ${i} from ${label}`,
      extra: () => [{ k: 'New guests', v: '95' }],
    });
    const rects = host.querySelectorAll('rect');
    rects[rects.length - 1]?.dispatchEvent(new MouseEvent('pointermove', { bubbles: true, clientX: 60, clientY: 50 }));
    const tip = document.getElementById('tip')?.innerHTML ?? '';
    expect(tip).toContain('group 0 from 2026-08-24');
    expect(tip).toContain('New guests');
  });
});

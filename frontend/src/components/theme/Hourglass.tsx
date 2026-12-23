import { useEffect, useRef, type ReactElement } from 'react';
import { useTheme } from '@/lib/appTheme';
import { HourglassSand, LIGHT_LEVELS, SAND_COLS, SAND_ROWS, SHADES } from '@/lib/hourglassSand';

/** The same condition as for all theme motion (index.css). */
const MOTION_QUERY = '(pointer: fine) and (prefers-reduced-motion: no-preference)';
/** Running sand needs no more; the turning wheel is drawn at full rate. */
const SAND_FRAME_MS = 1000 / 30 - 4;
/** Lets the stream reach the heap in the picture that stands still. */
const STILL_FRAMES = 20;

/** Sand in candlelight: the darkest and the brightest grain, rgb. */
const SAND_DARK = [122, 74, 30] as const;
const SAND_BRIGHT = [255, 214, 140] as const;
/** Grains with nothing on top of them catch the light. */
const SURFACE_LIGHT = 0.22;
const STREAM_LIGHT = 0.8;

/** Color of a sand grain as canvas bytes (little-endian RGBA), brightness 0 to 1. */
function sandColor(brightness: number): number {
  const t = Math.min(1, Math.max(0, brightness));
  const [r, g, b] = SAND_DARK.map((dark, i) => Math.round(dark + (SAND_BRIGHT[i]! - dark) * t)) as [number, number, number];
  return ((255 << 24) | (b << 16) | (g << 8) | r) >>> 0;
}

function grainBrightness(light: number, shade: number, surface: number): number {
  return (light / (LIGHT_LEVELS - 1)) * 0.62 + (shade / SHADES - 0.5) * 0.3 + surface * SURFACE_LIGHT;
}

/** All colors, by surface (0 or 1), light and shade. */
const COLORS = new Uint32Array(2 * LIGHT_LEVELS * (SHADES + 1)).map((_, i) => {
  const shade = i % (SHADES + 1);
  const light = Math.floor(i / (SHADES + 1)) % LIGHT_LEVELS;
  return sandColor(grainBrightness(light, shade, Math.floor(i / (SHADES + 1) / LIGHT_LEVELS)));
});

function paint(sand: HourglassSand, image: ImageData, pixels: Uint32Array): void {
  for (let cell = 0; cell < pixels.length; cell++) {
    const shade = sand.cells[cell]!;
    if (shade === 0) {
      pixels[cell] = 0;
      continue;
    }
    const surface = cell >= SAND_COLS && sand.cells[cell - SAND_COLS] === 0 ? 1 : 0;
    pixels[cell] = COLORS[(surface * LIGHT_LEVELS + sand.light[cell]!) * (SHADES + 1) + shade]!;
  }
  for (const grain of sand.falling) {
    const color = sandColor(STREAM_LIGHT * (0.55 + (0.45 * grain.shade) / SHADES));
    const steps = Math.max(1, Math.ceil(Math.abs(grain.y - grain.fromY)));
    for (let i = 0; i <= steps; i++) {
      const x = Math.floor(grain.fromX + ((grain.x - grain.fromX) * i) / steps);
      const y = Math.floor(grain.fromY + ((grain.y - grain.fromY) * i) / steps);
      if (sand.inside[y * SAND_COLS + x] === 1) pixels[y * SAND_COLS + x] = color;
    }
    grain.fromX = grain.x;
    grain.fromY = grain.y;
  }
  image.data.set(new Uint8ClampedArray(pixels.buffer));
}

function runHourglass(box: HTMLElement, canvas: HTMLCanvasElement): (() => void) | undefined {
  const context = canvas.getContext('2d');
  if (!context) return undefined;
  const sand = new HourglassSand();
  const image = context.createImageData(SAND_COLS, SAND_ROWS);
  const pixels = new Uint32Array(SAND_COLS * SAND_ROWS);
  const motion = window.matchMedia(MOTION_QUERY);
  let frame = 0;
  let last = 0;

  const draw = (): void => {
    paint(sand, image, pixels);
    context.putImageData(image, 0, 0);
    box.style.setProperty('--turn', String(sand.angle / Math.PI));
  };
  const step = (now: number): void => {
    frame = requestAnimationFrame(step);
    if (sand.phase !== 'turn' && now - last < SAND_FRAME_MS) return;
    sand.advance(last === 0 ? 0 : (now - last) / 1000);
    last = now;
    draw();
  };
  // Runs only while the corner is on the page (it is `display: none` on narrow windows).
  const update = (): void => {
    cancelAnimationFrame(frame);
    last = 0;
    if (box.offsetWidth > 0 && motion.matches) frame = requestAnimationFrame(step);
  };

  for (let i = 0; i < STILL_FRAMES; i++) sand.advance(SAND_FRAME_MS / 1000);
  draw();
  const observer = new ResizeObserver(update);
  observer.observe(box);
  motion.addEventListener('change', update);
  return () => {
    cancelAnimationFrame(frame);
    observer.disconnect();
    motion.removeEventListener('change', update);
  };
}

function HourglassWorks(): ReactElement {
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => (box.current && canvas.current ? runHourglass(box.current, canvas.current) : undefined), []);
  // Two wheels: the second one is upside down and fades in during the turn, so that the light on the
  // brass stays where it is.
  return (
    <div ref={box} className="hourglass" data-testid="theme-hourglass">
      <canvas ref={canvas} width={SAND_COLS} height={SAND_ROWS} />
      <span className="hourglass-wheel" />
      <span className="hourglass-wheel" />
      <span className="hourglass-cog" />
      <span className="hourglass-cog" />
    </div>
  );
}

/**
 * The hourglass in the corner of the Steampunk Library theme: running sand, and gears that turn the glass when
 * it is empty. The one theme decoration that is not CSS only: sand that slides while the glass turns
 * cannot be a set of pictures. Its stand is part of `hourglass.svg`, the corner's picture.
 */
export function Hourglass(): ReactElement | null {
  return useTheme() === 'old-library' ? <HourglassWorks /> : null;
}

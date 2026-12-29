// @vitest-environment jsdom
/**
 * sounds.ts unit tests.
 *
 * Behaviors verified:
 * 1. Default (no localStorage key) is unmuted; playSound triggers Audio.play
 *    with the correct per-event asset.
 * 2. playSound is a no-op after setMuted(true); audible again after
 *    setMuted(false).
 * 3. setMuted persists to localStorage under MUTE_KEY and notifies
 *    useSyncExternalStore subscribers (useMuted re-renders).
 * 4. unlockAudio calls play then pause on each preloaded clip.
 * 5. Every event dispatches its mapped asset — including the Train
 *    mixed-result event 'score-partial' (PartialScore, the clip 'low-time'
 *    used to play) and the two events that deliberately SHARE one clip
 *    ('draw-declined' and 'game-draw' both play Notify.mp3).
 *
 * 6. Web Audio path (iOS rapid-retrigger fix): with an AudioContext present,
 *    every playSound is a fresh AudioBufferSourceNode, NO media element is
 *    ever constructed (not by playSound, not by unlockAudio — the iOS
 *    sample-rate trap, see sounds.ts), clips decode once at load, and a
 *    suspended context is resumed rather than routed around.
 *
 * Each test re-imports the module fresh via vi.resetModules() + dynamic
 * import — sounds.ts caches Audio instances and listeners at module scope,
 * which would otherwise bleed a prior test's mocked Audio constructor across
 * test cases.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { renderHook, act } from '@testing-library/react';
import type { SoundEvent } from '../sounds';

class MockAudio {
  src: string;
  currentTime = 0;
  /** Mirrors the real HTMLAudioElement default. unlockAudio skips clips whose
   * `paused` is exactly `false`, so this must be a real boolean for the
   * skip-currently-playing test to exercise anything. */
  paused = true;
  play = vi.fn(() => Promise.resolve());
  pause = vi.fn();

  constructor(src: string) {
    this.src = src;
  }
}

let instances: MockAudio[];

function stubAudio(): void {
  instances = [];
  vi.stubGlobal(
    'Audio',
    vi.fn(function (this: MockAudio, src: string) {
      const instance = new MockAudio(src);
      instances.push(instance);
      return instance;
    }),
  );
}

/** Models an environment whose Audio has no `paused` property at all, to prove
 * unlockAudio's skip guard fails toward unlocking rather than skipping. */
function stubAudioWithoutPaused(): void {
  instances = [];
  vi.stubGlobal(
    'Audio',
    vi.fn(function (this: MockAudio, src: string) {
      const instance = new MockAudio(src);
      delete (instance as Partial<MockAudio>).paused;
      instances.push(instance);
      return instance;
    }),
  );
}

async function loadSounds(): Promise<typeof import('../sounds')> {
  vi.resetModules();
  stubAudio();
  return import('../sounds');
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
});

describe('sounds', () => {
  it('defaults to unmuted when the storage key is absent, and playSound calls Audio.play with the Move asset', async () => {
    const { playSound, useMuted } = await loadSounds();
    const { result } = renderHook(() => useMuted());
    expect(result.current).toBe(false);

    playSound('move');

    expect(instances).toHaveLength(1);
    expect(instances[0]?.src).toContain('/sound/Move.mp3');
    expect(instances[0]?.play).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['capture', 'Capture.mp3'],
    ['check', 'Check.mp3'],
    ['game-end', 'Checkmate.mp3'],
    ['low-time', 'LowTime.mp3'],
    ['draw-declined', 'Notify.mp3'],
    ['game-win', 'WinChime.mp3'],
    ['game-loss', 'Defeat.mp3'],
    ['game-draw', 'Notify.mp3'],
    ['game-start', 'GameStart.mp3'],
    ['score-partial', 'PartialScore.mp3'],
    ['score-full', 'FullScore.mp3'],
    ['question', 'Question.mp3'],
    ['belt', 'Belt.mp3'],
    ['sparring-start', 'Sparring.mp3'],
  ] satisfies [SoundEvent, string][])(
    'dispatches the %s asset (%s)',
    async (event, filename) => {
      const { playSound } = await loadSounds();
      playSound(event);
      expect(instances).toHaveLength(1);
      expect(instances[0]?.src).toContain(`/sound/${filename}`);
    },
  );

  it('gives the two clip-sharing events (draw-declined, game-draw) their own Audio instances', async () => {
    // Both play Notify.mp3, but audioCache is keyed by EVENT,
    // not by filename. That is deliberate — a shared instance would make a
    // `game-draw` fired moments after a `draw-declined` restart the same
    // element (currentTime = 0) instead of sounding independently.
    const { playSound } = await loadSounds();

    playSound('draw-declined');
    playSound('game-draw');

    expect(instances).toHaveLength(2);
    expect(instances[0]?.src).toContain('/sound/Notify.mp3');
    expect(instances[1]?.src).toContain('/sound/Notify.mp3');
    expect(instances[0]).not.toBe(instances[1]);
  });

  it('is a no-op after setMuted(true), and audible again after setMuted(false)', async () => {
    const { playSound, setMuted } = await loadSounds();

    setMuted(true);
    playSound('move');
    expect(instances).toHaveLength(0);

    setMuted(false);
    playSound('move');
    expect(instances).toHaveLength(1);
    expect(instances[0]?.play).toHaveBeenCalledTimes(1);
  });

  it('persists the mute preference to localStorage under MUTE_KEY and notifies useMuted subscribers', async () => {
    const { setMuted, useMuted, MUTE_KEY } = await loadSounds();
    const { result } = renderHook(() => useMuted());
    expect(result.current).toBe(false);

    act(() => {
      setMuted(true);
    });
    expect(result.current).toBe(true);
    expect(localStorage.getItem(MUTE_KEY)).toBe('1');

    act(() => {
      setMuted(false);
    });
    expect(result.current).toBe(false);
    expect(localStorage.getItem(MUTE_KEY)).toBe('0');
  });

  it('unlockAudio calls play then pause on each preloaded clip', async () => {
    const { unlockAudio } = await loadSounds();

    unlockAudio();

    // Twelve SoundEvent members; each gets its own preloaded Audio instance.
    // Twelve, not eleven, even though draw-declined and game-draw now point at
    // the same file — the cache is keyed by event, not by filename.
    expect(instances).toHaveLength(16);
    for (const instance of instances) {
      expect(instance.play).toHaveBeenCalledTimes(1);
      expect(instance.pause).toHaveBeenCalledTimes(1);
      // play() must be invoked (and thus resolve/settle) before pause() is
      // called, i.e. "plays then immediately pauses".
      const playOrder = instance.play.mock.invocationCallOrder[0] ?? 0;
      const pauseOrder = instance.pause.mock.invocationCallOrder[0] ?? 0;
      expect(playOrder).toBeLessThan(pauseOrder);
    }
  });

  it('unlockAudio does not interrupt a clip that is already playing', async () => {
    // `game-start` is ~0.78s and fires from the Start click,
    // so a pointerdown inside the game view moments later reaches unlockAudio
    // while it is still sounding. That must not pause it mid-clip.
    const { playSound, unlockAudio } = await loadSounds();

    playSound('game-start');
    const startClip = instances[0];
    expect(startClip?.src).toContain('/sound/GameStart.mp3');
    // Real HTMLAudioElement flips this on play(); MockAudio does not.
    startClip!.paused = false;

    unlockAudio();

    expect(startClip?.pause).not.toHaveBeenCalled();
    expect(startClip?.play).toHaveBeenCalledTimes(1); // the original playSound
    // Every other clip still got unlocked.
    for (const instance of instances.filter((i) => i !== startClip)) {
      expect(instance.play).toHaveBeenCalledTimes(1);
      expect(instance.pause).toHaveBeenCalledTimes(1);
    }
  });

  it('unlockAudio still unlocks when `paused` is undefined (fails toward unlocking)', async () => {
    // The skip guard tests `=== false`, so an environment whose Audio lacks a
    // `paused` property must still be unlocked rather than silently skipped.
    // Re-stub AFTER loadSounds but BEFORE unlockAudio: sounds.ts constructs its
    // Audio instances lazily on first use, so this stub is the one it sees.
    const { unlockAudio } = await loadSounds();
    stubAudioWithoutPaused();

    unlockAudio();

    expect(instances).toHaveLength(16);
    for (const instance of instances) {
      expect(instance.paused).toBeUndefined();
      expect(instance.play).toHaveBeenCalledTimes(1);
      expect(instance.pause).toHaveBeenCalledTimes(1);
    }
  });

  describe('Web Audio path', () => {
    interface MockSource {
      buffer: unknown;
      connect: ReturnType<typeof vi.fn>;
      start: ReturnType<typeof vi.fn>;
    }

    let sources: MockSource[];
    let contextState: 'suspended' | 'running';
    let resume: ReturnType<typeof vi.fn>;

    /** Stubs AudioContext + fetch so decoding succeeds. `state` is read live
     * from `contextState`, so a test can flip it between plays. */
    function stubWebAudio(): void {
      sources = [];
      resume = vi.fn(() => {
        contextState = 'running';
        return Promise.resolve();
      });
      vi.stubGlobal(
        'AudioContext',
        vi.fn(function (this: Record<string, unknown>) {
          Object.defineProperty(this, 'state', { get: () => contextState });
          this.destination = {};
          this.sampleRate = 48000;
          this.currentTime = 0;
          this.resume = resume;
          this.decodeAudioData = vi.fn((bytes: ArrayBuffer) =>
            Promise.resolve({ decodedFrom: bytes.byteLength }),
          );
          this.createBuffer = vi.fn((_channels: number, frames: number) => {
            const samples = new Float32Array(frames);
            return { getChannelData: () => samples };
          });
          this.createBufferSource = vi.fn(() => {
            const source: MockSource = { buffer: null, connect: vi.fn(), start: vi.fn() };
            sources.push(source);
            return source;
          });
          return this;
        }),
      );
      vi.stubGlobal(
        'fetch',
        vi.fn(() => Promise.resolve({ arrayBuffer: () => Promise.resolve(new ArrayBuffer(8)) })),
      );
    }

    /** Loads the module with Web Audio stubbed BEFORE import, the way a real
     * browser sees it, so the load-time decode runs. */
    async function loadWithWebAudio(): Promise<typeof import('../sounds')> {
      vi.resetModules();
      stubAudio();
      stubWebAudio();
      return import('../sounds');
    }

    /** Lets the fetch → arrayBuffer → decode → set chain settle. */
    async function flushDecode(): Promise<void> {
      for (let i = 0; i < 6; i++) await Promise.resolve();
    }

    it('decodes every clip once at module load, without any gesture', async () => {
      contextState = 'suspended';
      await loadWithWebAudio();
      await flushDecode();

      expect(AudioContext).toHaveBeenCalledTimes(1);
      expect(fetch).toHaveBeenCalledTimes(16);
      // Decoding does not need the context to be running.
      expect(resume).not.toHaveBeenCalled();
    });

    it('plays each rapid call as its own buffer source and never constructs a media element', async () => {
      // The iPhone symptom: four fast-forward ticks, one audible sound. With
      // the element path the second call restarted the still-busy element;
      // here every call must produce a fresh, started source.
      contextState = 'running';
      const { playSound, unlockAudio } = await loadWithWebAudio();
      await flushDecode();

      unlockAudio();
      const kicks = sources.length; // the silent unlock source
      playSound('move');
      playSound('move');
      playSound('capture');
      playSound('move');

      expect(sources).toHaveLength(kicks + 4);
      for (const source of sources.slice(kicks)) {
        expect(source.buffer).not.toBeNull();
        expect(source.connect).toHaveBeenCalledTimes(1);
        expect(source.start).toHaveBeenCalledTimes(1);
      }
      // The iOS sample-rate trap: with Web Audio present, no HTMLAudioElement
      // may ever be created — not by playSound, not by unlockAudio.
      expect(instances).toHaveLength(0);
    });

    it('unlockAudio resumes a suspended context and starts an inaudible source inside the gesture', async () => {
      contextState = 'suspended';
      const { unlockAudio } = await loadWithWebAudio();

      unlockAudio();

      expect(resume).toHaveBeenCalledTimes(1);
      expect(sources).toHaveLength(1);
      expect(sources[0]?.start).toHaveBeenCalledTimes(1);
      expect(instances).toHaveLength(0);
    });

    it('unlockAudio wakes a sleeping output: a faint low tone, not digital silence', async () => {
      // Phase 282 UAT: a suspended Bluetooth link swallowed the first move after a drill's Ready.
      contextState = 'running';
      const { unlockAudio } = await loadWithWebAudio();

      unlockAudio();

      const kick = sources[0]?.buffer as { getChannelData: (channel: number) => Float32Array };
      const samples = kick.getChannelData(0);
      const MOVE_AFTER_READY_SAMPLES = 0.4 * 48000;
      expect(samples.length).toBeGreaterThan(MOVE_AFTER_READY_SAMPLES);
      const peak = samples.reduce((max, sample) => Math.max(max, Math.abs(sample)), 0);
      expect(peak).toBeGreaterThan(0);
      expect(peak).toBeLessThan(0.001);
      // It was white noise once, heard on phones as static on Next. A low tone moves by a tiny
      // fraction of its peak per sample (noise by up to twice its peak), its two ends included.
      const MAX_STEP_OF_PEAK = 0.01;
      const steps = samples.map((sample, i) => Math.abs(sample - (samples[i - 1] ?? 0)));
      expect(Math.max(...steps)).toBeLessThan(peak * MAX_STEP_OF_PEAK);
      expect(Math.abs(samples.at(-1) ?? 1)).toBeLessThan(peak * MAX_STEP_OF_PEAK);
    });

    it('a play on a suspended context asks it to resume and still starts the source', async () => {
      // A source started while suspended plays the moment the context resumes;
      // routing it through a media element instead is exactly the trap.
      contextState = 'suspended';
      resume.mockImplementation(() => Promise.resolve()); // stays suspended
      const { playSound } = await loadWithWebAudio();
      await flushDecode();
      resume.mockClear();

      playSound('move');

      expect(resume).toHaveBeenCalledTimes(1);
      expect(sources).toHaveLength(1);
      expect(instances).toHaveLength(0);
    });

    it('drops a play whose clip has not decoded yet rather than using an element', async () => {
      contextState = 'running';
      vi.resetModules();
      stubAudio();
      stubWebAudio();
      // Fetches that never settle: the buffers stay in flight for good.
      vi.stubGlobal('fetch', vi.fn(() => new Promise<never>(() => {})));
      const { playSound } = await import('../sounds');

      playSound('move');

      expect(sources).toHaveLength(0);
      expect(instances).toHaveLength(0);
    });

    it('a second unlock or init never re-fetches or re-creates the context', async () => {
      contextState = 'running';
      const { unlockAudio, initWebAudio } = await loadWithWebAudio();
      await flushDecode();

      unlockAudio();
      initWebAudio();
      unlockAudio();

      expect(fetch).toHaveBeenCalledTimes(16);
      expect(AudioContext).toHaveBeenCalledTimes(1);
    });

    it('stays on the element path when the environment has no AudioContext', async () => {
      const { playSound, unlockAudio } = await loadSounds();
      // jsdom: no AudioContext global at all.
      expect(typeof AudioContext).toBe('undefined');

      unlockAudio();
      playSound('move');

      const moveElement = instances.find((i) => i.src.includes('/sound/Move.mp3'));
      expect(moveElement?.play).toHaveBeenCalledTimes(2); // unlock + play
    });
  });

  it('a localStorage failure degrades to default-unmuted rather than throwing', async () => {
    const { playSound, useMuted } = await loadSounds();
    const getItemSpy = vi
      .spyOn(Storage.prototype, 'getItem')
      .mockImplementation(() => {
        throw new Error('quota exceeded');
      });

    const { result } = renderHook(() => useMuted());
    expect(result.current).toBe(false);
    expect(() => playSound('move')).not.toThrow();
    expect(instances).toHaveLength(1);

    getItemSpy.mockRestore();
  });
});

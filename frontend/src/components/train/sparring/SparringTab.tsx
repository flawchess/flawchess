/**
 * SparringTab: the host of Sparring on its own route (Phase 288): the game in progress on this
 * device, else the rules (once, before the first game), the setup and the game it starts.
 *
 * A visit never starts a game by itself: a game uses one of the day's slots, so only the setup's
 * Start does. That is why it needs no `startRequested` flag as the Threat Check host has.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactElement } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { SparringGame } from '@/components/train/sparring/SparringGame';
import { SparringSetup } from '@/components/train/sparring/SparringSetup';
import { TrainRulesStepper } from '@/components/train/TrainRulesStepper';
import { LoadError } from '@/components/ui/load-error';
import type { BotGameSettings } from '@/hooks/useBotGame';
import { startRefusalOf, useStartSparring } from '@/hooks/useSparring';
import type { StartRefusal } from '@/hooks/useSparring';
import { useDrainPendingStore } from '@/hooks/useStoreBotGame';
import { TRAIN_PROGRESS_QUERY_KEY, useTrainProgress } from '@/hooks/useTrainProgress';
import { useRulesGate } from '@/hooks/useTrainStartGates';
import { toBackendTcStr } from '@/lib/botGamePgn';
import { listPendingStore } from '@/lib/botPendingStore';
import { DEFAULT_TC_PRESET_LABEL, findPresetByLabel } from '@/lib/botTimeControlPresets';
import { BOT_STYLE_BUNDLES } from '@/lib/engine/botStyleBundles';
import { personaCalibratedElo } from '@/lib/personas/personaRegistry';
import type { Persona } from '@/lib/personas/personaRegistry';
import { resolvePlayerName } from '@/lib/playerName';
import { playSound, unlockAudio } from '@/lib/sounds';
import type { SparringConfig } from '@/lib/sparringRoutine';
import { writeSparringSetup } from '@/lib/sparringSetupSettings';
import type { SparringSetup as Setup } from '@/lib/sparringSetupSettings';
import { clearResumableGame, readResumableGame } from '@/lib/sparringSnapshot';
import type { ResumableSparringGame } from '@/lib/sparringSnapshot';
import { MODE_RULES } from '@/lib/trainRules';
import type { TrainProgressResponse } from '@/types/train';
import type { UserProfile } from '@/types/users';

const START_FAILED_COPY = 'Failed to start the game. Something went wrong. Please try again in a moment.';
/** Half of the games with a random colour are White. */
const RANDOM_COLOR_SHARE = 0.5;

interface Playing {
  gameUuid: string;
  settings: BotGameSettings;
  config: SparringConfig;
  resume: ResumableSparringGame | null;
}

/** The bot game's settings, as the bots page builds them for a named bot. */
function botSettings(persona: Persona, setup: Setup): BotGameSettings {
  // In bounds: the setup offers and stores only labels of the preset list.
  const preset = (findPresetByLabel(setup.tcLabel) ?? findPresetByLabel(DEFAULT_TC_PRESET_LABEL))!;
  const { colorPreference, botMayResign } = setup;
  const randomColor = Math.random() < RANDOM_COLOR_SHARE ? 'white' : 'black';
  return {
    botElo: persona.botElo,
    blend: persona.blend,
    style: BOT_STYLE_BUNDLES[persona.style],
    userColor: colorPreference === 'random' ? randomColor : colorPreference,
    baseSeconds: preset.baseSeconds,
    incrementSeconds: preset.incrementSeconds,
    personaId: persona.id,
    botMayResign,
  };
}

function resumed(ownerKey: string): Playing | null {
  const resume = readResumableGame(ownerKey);
  if (resume === null) return null;
  const { game, sparring } = resume;
  return { gameUuid: game.gameUuid, settings: game.settings, config: sparring.config, resume };
}

/** No game can be started, as far as the card's numbers tell; the server has the last word. */
function knownRefusal(progress: TrainProgressResponse | undefined): StartRefusal | null {
  const mode = progress?.modes.sparring;
  if (mode === undefined) return null;
  if (mode.size === 0) return 'mode_off';
  return mode.games_started >= mode.size ? 'daily_limit' : null;
}

/** What the host shows: the game and the rules take over the page, each in its own frame. */
export type SparringView = 'setup' | 'rules' | 'game';

export interface SparringTabProps {
  profile: UserProfile;
  onViewChange: (view: SparringView) => void;
  /** Back to the Today card. */
  onExit: () => void;
  /** A game was started or taken up again (the feature-route step). */
  onStarted: () => void;
}

export function SparringTab({ profile, onViewChange, onExit, onStarted }: SparringTabProps): ReactElement {
  const ownerKey = profile.email;
  const queryClient = useQueryClient();
  const progress = useTrainProgress();
  const rulesGate = useRulesGate('sparring');
  const start = useStartSparring();
  const [playing, setPlaying] = useState<Playing | null>(() => resumed(ownerKey));
  useSendFinishedGames(ownerKey);

  const showRules = playing === null && rulesGate.pending;
  const idleView: SparringView = showRules ? 'rules' : 'setup';
  const view = playing === null ? idleView : 'game';
  useEffect(() => {
    onViewChange(view);
    return () => onViewChange('setup');
  }, [view, onViewChange]);

  const refreshProgress = useCallback(
    (): void => void queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY }),
    [queryClient],
  );

  const startGame = (persona: Persona, setup: Setup): void => {
    // Inside the tap: the sounds of the game play from timers.
    unlockAudio();
    writeSparringSetup(ownerKey, setup);
    const settings = botSettings(persona, setup);
    const gameUuid = crypto.randomUUID();
    const { config } = setup;
    start.mutate(
      {
        game_uuid: gameUuid,
        user_color: settings.userColor,
        persona_id: persona.id,
        bot_rating: personaCalibratedElo(persona),
        tc_preset: toBackendTcStr(settings.baseSeconds, settings.incrementSeconds),
        check_threat: config.threat,
        check_critical: config.critical,
        check_blunder: config.blunder,
        live_feedback: config.liveFeedback,
      },
      {
        onSuccess: () => {
          playSound('game-start');
          setPlaying({ gameUuid, settings, config, resume: null });
          onStarted();
        },
      },
    );
  };

  const backToSetup = useCallback((): void => {
    start.reset();
    setPlaying(null);
    refreshProgress();
  }, [start, refreshProgress]);

  if (playing !== null) {
    return (
      <SparringGame
        key={playing.gameUuid}
        {...playing}
        ownerKey={ownerKey}
        playerName={resolvePlayerName(profile)}
        currentStrength={profile.current_strength ?? null}
        onLeave={onExit}
        onDiscard={() => {
          clearResumableGame(ownerKey);
          backToSetup();
        }}
        onDone={onExit}
        onPlayAgain={backToSetup}
      />
    );
  }
  if (progress.data === undefined) {
    return progress.isError ? (
      <LoadError resource="Sparring" data-testid="sparring-load-error" />
    ) : (
      <p className="py-4 text-center text-sm text-muted-foreground" data-testid="sparring-loading">
        Loading...
      </p>
    );
  }
  if (showRules) {
    return (
      <TrainRulesStepper
        rules={MODE_RULES.sparring}
        doneLabel="Choose your bot"
        onDone={rulesGate.acknowledge}
        onBack={onExit}
      />
    );
  }
  const refusal = startRefusalOf(start.error) ?? knownRefusal(progress.data);
  return (
    <SparringSetup
      ownerKey={ownerKey}
      refusal={refusal}
      isStarting={start.isPending}
      startError={start.isError && refusal === null ? START_FAILED_COPY : null}
      onStart={startGame}
      onExit={onExit}
    />
  );
}

/** Sends the finished games of an earlier visit that could not be stored then, once. */
function useSendFinishedGames(ownerKey: string): void {
  const queryClient = useQueryClient();
  const { drain } = useDrainPendingStore(ownerKey);
  const hasDrainedRef = useRef(false);
  useEffect(() => {
    if (hasDrainedRef.current) return;
    hasDrainedRef.current = true;
    if (listPendingStore(ownerKey).length === 0) return;
    // One of them may be a Sparring game, which counts to its day.
    void drain().then(() => queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY }));
  }, [ownerKey, drain, queryClient]);
}

/**
 * Test stand-in for the app shell's fixed bottom bar while a rules stepper is on screen: renders
 * its Back and Next from the published payload exactly as App.tsx `renderBoardControlsBar` does.
 * Below the side layout the stepper renders no buttons in the page (see PublishedRevealBar).
 */
import type { ReactElement } from 'react';
import { TrainRulesActionBar } from '@/components/train/TrainRulesActions';
import { useMobileBoardControls } from '@/lib/mobileBoardControls';

export function PublishedRulesBar(): ReactElement | null {
  const controls = useMobileBoardControls();
  if (controls?.rulesStep == null) return null;
  return <TrainRulesActionBar step={controls.rulesStep} onBack={controls.onBack} onNext={controls.onForward} />;
}

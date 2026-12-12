/**
 * BlunderCheckNotice: the Blunder Check launch notice (Phase 251 D-21), above the mode cards.
 *
 * It introduces blunder check to existing streak holders and tells them it now counts toward the
 * streak, with the amount set in the mode's settings (on the Blunder Check card, so the copy names
 * the settings, not a direction). The server decides when it shows (`blunder_check_notice`:
 * existing streak users, 14-day window, hidden after a blunder-check completion or amount change);
 * dismissing hides it at once and tells the server. Renders nothing while the flag is off or the
 * progress has not loaded.
 */
import type { ReactElement } from 'react';
import { TrainLaunchNotice } from '@/components/train/TrainLaunchNotice';
import { useDismissBlunderCheckNotice, useTrainProgress } from '@/hooks/useTrainProgress';
import { trackFeature } from '@/lib/analytics';

export function BlunderCheckNotice(): ReactElement | null {
  const { data } = useTrainProgress();
  if (data?.blunder_check_notice !== true) return null;
  return <NoticeBody />;
}

/** The dismiss mutation lives here, so it only exists while the notice shows. */
function NoticeBody(): ReactElement {
  const dismiss = useDismissBlunderCheckNotice();
  return (
    <TrainLaunchNotice
      slug="blunder-check"
      onDismiss={() => {
        trackFeature('action', { target: 'train-blunder-check-notice-dismiss' });
        dismiss.mutate();
      }}
    >
      New: Blunder Check. Call each move of a real game before it is played: good or blunder? It
      now counts toward your streak, and you can set the amount or turn it off in the Blunder Check settings.
    </TrainLaunchNotice>
  );
}

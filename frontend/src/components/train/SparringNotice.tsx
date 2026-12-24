/**
 * SparringNotice: the Sparring launch notice (Phase 288), above the mode cards. The server decides
 * when it shows (`sparring_notice`), by the rules of the two notices before it. Only the newest
 * notice shows at a time, so this one hides the others (`TrainModeSettings`).
 */
import type { ReactElement } from 'react';
import { TrainLaunchNotice } from '@/components/train/TrainLaunchNotice';
import { useDismissSparringNotice, useTrainProgress } from '@/hooks/useTrainProgress';
import { trackFeature } from '@/lib/analytics';

export function SparringNotice(): ReactElement | null {
  const { data } = useTrainProgress();
  if (data?.sparring_notice !== true) return null;
  return <NoticeBody />;
}

/** The dismiss mutation lives here, so it only exists while the notice shows. */
function NoticeBody(): ReactElement {
  const dismiss = useDismissSparringNotice();
  return (
    <TrainLaunchNotice
      slug="sparring"
      onDismiss={() => {
        trackFeature('action', { target: 'train-sparring-notice-dismiss' });
        dismiss.mutate();
      }}
    >
      New: Sparring. Play a game against a bot and run your checks on every move: their threat, the
      critical moment, your own safety. One game completes your day. You can set the number of games
      or turn Sparring off in its settings.
    </TrainLaunchNotice>
  );
}

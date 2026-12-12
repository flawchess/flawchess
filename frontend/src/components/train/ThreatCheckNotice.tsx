/**
 * ThreatCheckNotice: the Threat Check launch notice (Phase 282 D-02, D-19), above the mode cards.
 *
 * Threat Check starts at 3 sequences for everyone, existing users included, and counts toward
 * the streak from launch day on, so the notice names the setting that changes or switches it
 * off. The server decides when it shows (`threat_check_notice`: accounts that
 * existed at launch, 14 days, hidden after a dismissal, a size change or a finished Threat
 * Check session); dismissing hides it at once and tells the server. Renders nothing while the
 * flag is off or the progress has not loaded.
 */
import type { ReactElement } from 'react';
import { TrainLaunchNotice } from '@/components/train/TrainLaunchNotice';
import { useDismissThreatCheckNotice, useTrainProgress } from '@/hooks/useTrainProgress';
import { trackFeature } from '@/lib/analytics';

export function ThreatCheckNotice(): ReactElement | null {
  const { data } = useTrainProgress();
  if (data?.threat_check_notice !== true) return null;
  return <NoticeBody />;
}

/** The dismiss mutation lives here, so it only exists while the notice shows. */
function NoticeBody(): ReactElement {
  const dismiss = useDismissThreatCheckNotice();
  return (
    <TrainLaunchNotice
      slug="threat-check"
      onDismiss={() => {
        trackFeature('action', { target: 'train-threat-check-notice-dismiss' });
        dismiss.mutate();
      }}
    >
      New: Threat Check. After each opponent move, spot what they threaten and draw it as an
      arrow. It now counts toward your streak, and you can set the amount or turn it off in the
      Threat Check settings.
    </TrainLaunchNotice>
  );
}

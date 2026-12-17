/**
 * ThreatCheckNotice: the Threat Check launch notice (Phase 282 D-02, D-19), above the mode cards.
 *
 * Threat Check starts at 6 sequences for everyone, existing users included, so the notice names
 * the setting that changes or switches it off. It also announces the any-mode streak rule that
 * ships with it (D-30): one finished mode a day keeps the streak. The server decides when it shows (`threat_check_notice`: accounts that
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
      arrow. Your streak now needs just one finished mode a day, so pick whichever you like. You
      can set the amount or turn Threat Check off in its settings.
    </TrainLaunchNotice>
  );
}

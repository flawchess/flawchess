import { useEffect, useRef, useState } from 'react';
import { RouteDot } from '@/components/feature-route/RouteDot';
import { useRouteDot } from '@/hooks/useFeatureRoute';
import { useRecordFeatureRoute } from '@/hooks/useRecordFeatureRoute';
import { useUserProfile } from '@/hooks/useUserProfile';

/**
 * End of the `themes` route step, inside the settings panel's Theme heading. Opening the
 * settings completes the step, whichever button opened them: the Theme card is the first
 * thing in the panel, so it has been seen. The dot that led here stays on the heading until
 * the panel closes, so the eye lands on the right card.
 *
 * The parent must be `relative`.
 */
export function ThemesRouteStop() {
  // Read once, at mount: recording the step below takes the dot off the route at once.
  const [ledHere] = useState(useRouteDot('control:settings'));
  const routeLoaded = useUserProfile().data?.feature_route != null;
  const record = useRecordFeatureRoute();
  // At most one send per opened panel, whatever the server answers: `record` changes with
  // the stored state, so without this a rejected write would be resent in a loop.
  const sentRef = useRef(false);

  useEffect(() => {
    if (!routeLoaded || sentRef.current) return;
    sentRef.current = true;
    record({ action: 'done', step: 'themes' });
  }, [routeLoaded, record]);

  return ledHere ? <RouteDot testid="settings-theme-notification-dot" variant="corner" /> : null;
}

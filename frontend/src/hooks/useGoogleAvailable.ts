import { useEffect, useState } from 'react';

import { apiClient } from '@/api/client';
import { subscribeToApiRecovery } from '@/lib/apiOutage';

/** Whether to offer the Google sign-in; false until the server says so. */
export function useGoogleAvailable(): boolean {
  const [available, setAvailable] = useState(false);

  useEffect(() => {
    const check = () => {
      apiClient
        .get<{ available: boolean }>('/auth/google/available')
        .then((res) => setAvailable(res.data.available))
        .catch(() => setAvailable(false));
    };
    check();
    // Bug fix: a form opened while the API was down never showed the button, and an account that
    // only has Google could not sign in without a reload.
    return subscribeToApiRecovery(check);
  }, []);

  return available;
}

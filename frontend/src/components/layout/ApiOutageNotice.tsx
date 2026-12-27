import { useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';
import { Wrench, X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { dismissOutageNotice, isApiOutageNoticeVisible, subscribeToApiOutage } from '@/lib/apiOutage';

/** Floating card while the API is down for maintenance (`lib/apiOutage.ts`). It goes away by itself
 * when the API answers again; the close button is for boards that keep working without it.
 *
 * It has to work above an open dialog, which hides the app root from screen readers, turns pointer
 * events off on `body` and takes a press outside of it as "close": hence the portal,
 * `pointer-events-auto` and the stopped event. */
export function ApiOutageNotice() {
  const visible = useSyncExternalStore(subscribeToApiOutage, isApiOutageNoticeVisible);
  if (!visible) return null;

  return createPortal(
    <div
      role="status"
      aria-live="polite"
      data-testid="api-outage-notice"
      onPointerDown={(event) => event.stopPropagation()}
      className="pointer-events-auto fixed inset-x-3 top-[calc(env(safe-area-inset-top)+0.75rem)] z-[60] mx-auto flex max-w-md items-start gap-3 rounded-lg border border-border bg-popover p-4 text-popover-foreground shadow-lg"
    >
      <Wrench className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="text-base font-semibold">Down for maintenance</p>
        <p className="mt-1 text-sm">
          FlawChess is being updated and will be back in a few minutes. No need to reload the page.
        </p>
      </div>
      <Button
        variant="ghost"
        size="icon"
        className="-mt-2 -mr-2 size-11 shrink-0 lg:size-8"
        aria-label="Close"
        data-testid="btn-api-outage-dismiss"
        onClick={dismissOutageNotice}
      >
        <X className="size-4" aria-hidden="true" />
      </Button>
    </div>,
    document.body,
  );
}

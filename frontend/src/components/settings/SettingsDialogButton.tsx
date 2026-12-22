import { Settings } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { RouteDot } from '@/components/feature-route/RouteDot';
import { SettingsPanel } from '@/components/settings/SettingsPanel';
import { cn } from '@/lib/utils';
import { trackFeature } from '@/lib/analytics';
import { useTrackedOpen } from '@/hooks/useTrackedOpen';
import { Tooltip } from '@/components/ui/tooltip';

interface SettingsDialogButtonProps {
  testId: string;
  className?: string;
  /** The feature-route dot is on the settings (the themes step). */
  showRouteDot?: boolean;
}

/**
 * Desktop header cogwheel plus a modal holding the FULL SettingsPanel. A modal
 * rather than a /settings page: navigating to a page unmounted whatever was open,
 * e.g. the Train solution screen started the next puzzle on return. The modal never
 * navigates and changes apply live underneath.
 */
export function SettingsDialogButton({ testId, className, showRouteDot = false }: SettingsDialogButtonProps) {
  // Every open of settings is a deliberate click, so no once option.
  const [open, setOpen] = useTrackedOpen(() => trackFeature('panel-open', { target: 'settings' }));

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {/* DialogTrigger, not a plain onClick button: Radix returns focus on close only
          to the trigger it registered, so a bare button left focus on <body> after
          Escape/Close. */}
      <Tooltip content="Settings">
        <DialogTrigger asChild>
          <Button
            variant="ghost"
            size="icon"
            className={cn('relative', open ? 'bg-white/10 text-foreground' : 'text-muted-foreground hover:text-foreground', className)}
            aria-label="Settings"
            data-testid={testId}
          >
            <Settings className="h-4 w-4" aria-hidden="true" />
            {showRouteDot && <RouteDot testid="settings-notification-dot" variant="corner" />}
          </Button>
        </DialogTrigger>
      </Tooltip>
      {/* aria-modal: Radix never sets it, and useBoardNavigationInput only suppresses
          arrow-key board stepping behind '[role="dialog"][aria-modal="true"]'
          (same fix as the mobile sheet). */}
      <DialogContent
        data-testid="settings-dialog"
        aria-modal="true"
        aria-describedby={undefined}
        className="max-h-[85vh] overflow-y-auto thin-scrollbar sm:max-w-xl"
      >
        <DialogTitle className="text-lg font-medium">Settings</DialogTitle>
        <SettingsPanel />
      </DialogContent>
    </Dialog>
  );
}

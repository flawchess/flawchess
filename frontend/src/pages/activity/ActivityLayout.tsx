/**
 * Layout parts of the Activity Pulse page, built on the app's own card, so the page follows the
 * selected theme. The `*Host` parts are empty elements that render.js fills by id.
 */
import type { ReactElement, ReactNode } from 'react';

import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { cn } from '@/lib/utils';

/** Dims a card while the page (`group/activity`) loads a range, because it still shows the old one. */
const DIM_WHILE_LOADING_CLASS =
  'transition-opacity group-data-[loading=true]/activity:opacity-50 motion-reduce:transition-none';

export function Note({ className, ...props }: React.ComponentProps<'p'>): ReactElement {
  return <p className={cn('text-sm text-muted-foreground', className)} {...props} />;
}

interface ActivitySectionProps {
  title: string;
  intro: ReactNode;
  children: ReactNode;
}

export function ActivitySection({ title, intro, children }: ActivitySectionProps): ReactElement {
  return (
    <section className="space-y-4">
      <div className="space-y-1">
        <h2 className="font-brand text-xl font-semibold">{title}</h2>
        <Note className="max-w-prose">{intro}</Note>
      </div>
      {children}
    </section>
  );
}

interface ActivityCardProps {
  title: ReactNode;
  children: ReactNode;
  'data-testid'?: string;
}

/** `data-chart-card`: charts.js names each chart after the heading of the card around it. */
export function ActivityCard({ title, children, 'data-testid': testId }: ActivityCardProps): ReactElement {
  return (
    <Card data-chart-card="" data-testid={testId} className={cn('min-w-0', DIM_WHILE_LOADING_CLASS)}>
      <CardHeader>{title}</CardHeader>
      <CardBody className="space-y-3">{children}</CardBody>
    </Card>
  );
}

/** One summary number; render.js fills the `data-tile` elements in page order. */
export function TileHost(): ReactElement {
  return (
    <Card className={cn('min-w-0', DIM_WHILE_LOADING_CLASS)}>
      <CardBody data-tile="" className="flex flex-col gap-1" />
    </Card>
  );
}

export function LegendHost({ id }: { id: string }): ReactElement {
  return <div id={id} className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground" />;
}

export function ChartHost({ id }: { id: string }): ReactElement {
  return <div id={id} className="w-full overflow-x-auto" />;
}

/** A native <details>, not an Accordion: render.js writes the table while it is still closed. */
export function NumbersDetails({ id, testId }: { id: string; testId: string }): ReactElement {
  return (
    <CardDetails summary="Show the numbers" testId={testId}>
      <div id={id} className="overflow-x-auto" />
    </CardDetails>
  );
}

interface CardDetailsProps {
  summary: string;
  testId: string;
  children: ReactNode;
}

export function CardDetails({ summary, testId, children }: CardDetailsProps): ReactElement {
  return (
    <details className="border-t border-card-edge pt-2">
      <summary
        data-testid={testId}
        className="cursor-pointer rounded-sm py-2 text-sm font-medium outline-none hover:text-brand-brown-highlight focus-visible:ring-3 focus-visible:ring-ring/50 lg:py-1"
      >
        {summary}
      </summary>
      <div className="pt-2">{children}</div>
    </details>
  );
}

/** A large percentage with its label and the counts behind it, all three filled by render.js. */
export function BigNumber({ label, children }: { label: string; children: ReactNode }): ReactElement {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-sm font-medium">{label}</span>
      {children}
    </div>
  );
}

export const BIG_NUMBER_VALUE_CLASS = 'text-5xl font-bold tabular-nums text-brand-brown-light';
export const BIG_NUMBER_DETAIL_CLASS = 'text-sm text-muted-foreground [&_b]:text-foreground';

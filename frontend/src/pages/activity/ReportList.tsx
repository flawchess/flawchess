import type { ReactElement } from 'react';

import { CardDetails } from './ActivityLayout';

/** Entries shown before the rest goes behind "More". */
const VISIBLE_ENTRIES = 3;

interface ReportListProps<T> {
  /** Newest first. */
  entries: T[];
  /** One `<li>` with a key. */
  renderEntry: (entry: T) => ReactElement;
  moreTestId: string;
}

/** A list of user texts: the newest entries, and the rest in a "More" collapsible. */
export function ReportList<T>({ entries, renderEntry, moreTestId }: ReportListProps<T>): ReactElement {
  const rest = entries.slice(VISIBLE_ENTRIES);
  return (
    <>
      <ul>{entries.slice(0, VISIBLE_ENTRIES).map(renderEntry)}</ul>
      {rest.length > 0 && (
        <CardDetails summary={`More (${rest.length})`} testId={moreTestId}>
          <ul>{rest.map(renderEntry)}</ul>
        </CardDetails>
      )}
    </>
  );
}

import type { ReactElement } from 'react';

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
      <ul className="reports">{entries.slice(0, VISIBLE_ENTRIES).map(renderEntry)}</ul>
      {rest.length > 0 && (
        <details className="data">
          <summary data-testid={moreTestId}>More ({rest.length})</summary>
          <ul className="reports">{rest.map(renderEntry)}</ul>
        </details>
      )}
    </>
  );
}

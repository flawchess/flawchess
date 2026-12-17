/**
 * The user feedback on the Activity Pulse page, each with a link to the page it was left on.
 *
 * React renders this card, not render.js: the text is free text from users, and render.js writes
 * its tables through innerHTML. JSX escapes it.
 */
import type { ReactElement } from 'react';
import { Link } from 'react-router';

import type { FeedbackRow } from '@/types/activity';
import { MAX_RATING, type FeedbackSource } from '@/types/feedback';

import { ReportAuthor } from './ReportAuthor';
import { ReportList } from './ReportList';

const SOURCE_LABEL: Record<FeedbackSource, string> = {
  floating_button: 'Feedback button',
  milestone_ask: 'Feedback prompt',
};

/** Path of the page on this site, or null: the client names the page itself, so anything else stays
 * plain text. Parsed, not prefix-matched: browsers read `/\host` and a tab between slashes as `//`. */
function appPath(pageUrl: string): string | null {
  if (!URL.canParse(pageUrl, window.location.origin)) return null;
  const url = new URL(pageUrl, window.location.origin);
  if (url.origin !== window.location.origin) return null;
  return url.pathname + url.search + url.hash;
}

function FeedbackItem({ feedback }: { feedback: FeedbackRow }): ReactElement {
  const pagePath = appPath(feedback.page_url);
  return (
    <li data-testid={`activity-feedback-${feedback.id}`}>
      <div className="report-head">
        <b>{feedback.rating === null ? 'No rating' : `${feedback.rating} of ${MAX_RATING} stars`}</b>
        <span className="mono">{feedback.day}</span>
      </div>
      <ReportAuthor author={feedback} />
      <p className="report-comment">{feedback.text}</p>
      <p className="report-facts">{SOURCE_LABEL[feedback.source]}</p>
      <div className="report-links">
        {pagePath === null ? (
          <span>{feedback.page_url}</span>
        ) : (
          <Link to={pagePath} target="_blank" data-testid={`activity-feedback-${feedback.id}-page`}>
            {feedback.page_url}
          </Link>
        )}
      </div>
    </li>
  );
}

export function FeedbackList({ feedback }: { feedback: FeedbackRow[] }): ReactElement {
  if (feedback.length === 0) return <p className="note">No feedback in the selected range.</p>;
  return (
    <ReportList
      entries={feedback}
      renderEntry={(entry) => <FeedbackItem key={entry.id} feedback={entry} />}
      moreTestId="activity-feedback-more"
    />
  );
}

import type { ReactElement } from 'react';

import type { ActivityAuthor } from '@/types/activity';

/** Who left a feedback or a report: username and user ID. */
export function ReportAuthor({ author }: { author: ActivityAuthor }): ReactElement {
  return (
    <p className="report-facts">
      By <b>{author.username}</b> · User ID <b>{author.user_id}</b>
    </p>
  );
}

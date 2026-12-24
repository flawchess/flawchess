import type { ReactElement } from 'react';

import type { ActivityAuthor } from '@/types/activity';

import { Note } from './ActivityLayout';
import { REPORT_FACTS_CLASS } from './reportStyles';

/** Who left a feedback or a report: username and user ID. */
export function ReportAuthor({ author }: { author: ActivityAuthor }): ReactElement {
  return (
    <Note className={REPORT_FACTS_CLASS}>
      By <b>{author.username}</b> · User ID <b>{author.user_id}</b>
    </Note>
  );
}

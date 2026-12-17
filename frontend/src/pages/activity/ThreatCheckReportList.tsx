/**
 * The Threat Check "Disagree?" reports on the Activity Pulse page, each with links that open the
 * reported position on the analysis board.
 *
 * React renders this card, not render.js: the comments are free text from users, and render.js
 * writes its tables through innerHTML. JSX escapes them.
 */
import type { ReactElement } from 'react';
import { Link } from 'react-router';

import { buildAnalysisFenUrl, buildTrainPuzzleAnalysisUrl } from '@/lib/analysisUrl';
import { THREAT_REPORT_REASONS } from '@/lib/threatReportReasons';
import type { ThreatCheckReportRow } from '@/types/activity';

import { ReportAuthor } from './ReportAuthor';
import { ReportList } from './ReportList';

const RESULT_LABEL: Record<NonNullable<ThreatCheckReportRow['result']>, string> = {
  caught: 'caught',
  correct_none: 'correct',
  accepted_unclear: 'accepted',
  missed: 'missed',
  wrong_arrow: 'wrong arrow',
  false_alarm: 'false alarm',
  timeout: 'timeout',
  smaller_threat: 'smaller threat',
};

function keyText(report: ThreatCheckReportRow): string {
  if (report.verdict === 'none') return 'No threat';
  const moves = report.key.join(', ') || '-';
  return report.verdict === 'unclear' ? `Unclear (${moves})` : moves;
}

function answerText({ arrow, result }: ThreatCheckReportRow): string {
  if (result === null) return '-';
  if (result === 'timeout') return 'Timeout';
  return `${arrow ?? 'No threat'} (${RESULT_LABEL[result]})`;
}

/** The whole game at the question, or the bare position once the game is deleted. */
function positionUrl(report: ThreatCheckReportRow): string {
  return report.game_id === null
    ? buildAnalysisFenUrl(report.fen, report.player)
    : buildTrainPuzzleAnalysisUrl(report.game_id, report.ply);
}

function ReportItem({ report }: { report: ThreatCheckReportRow }): ReactElement {
  const reason = THREAT_REPORT_REASONS.find((entry) => entry.value === report.reason)?.label;
  return (
    <li data-testid={`activity-tc-report-${report.id}`}>
      <div className="report-head">
        <b>{reason ?? report.reason}</b>
        <span className="mono">{report.day}</span>
      </div>
      <ReportAuthor author={report} />
      {report.comment && <p className="report-comment">{report.comment}</p>}
      <p className="report-facts">
        Solver: {report.player} · Key: <b>{keyText(report)}</b> · Answer: <b>{answerText(report)}</b>{' '}
        · Rules v{report.rules_version}
        {report.rules_current ? '' : ' (older)'}
      </p>
      <div className="report-links">
        <Link to={positionUrl(report)} target="_blank" data-testid={`activity-tc-report-${report.id}-position`}>
          {report.game_id === null ? 'Open position' : 'Open position in game'}
        </Link>
        <Link
          to={buildAnalysisFenUrl(report.pass_fen, report.player)}
          target="_blank"
          data-testid={`activity-tc-report-${report.id}-pass`}
        >
          Open after a pass
        </Link>
      </div>
    </li>
  );
}

export function ThreatCheckReportList({ reports }: { reports: ThreatCheckReportRow[] }): ReactElement {
  if (reports.length === 0) return <p className="note">No reports in the selected range.</p>;
  return (
    <ReportList
      entries={reports}
      renderEntry={(report) => <ReportItem key={report.id} report={report} />}
      moreTestId="activity-tc-reports-more"
    />
  );
}

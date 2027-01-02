/**
 * The "Disagree?" reports of Threat Check and Sparring on the Activity Pulse page, each with links that open the
 * reported position on the analysis board.
 *
 * React renders this card, not render.js: the comments are free text from users, and render.js
 * writes its tables through innerHTML. JSX escapes them.
 */
import type { ReactElement } from 'react';
import { Link } from 'react-router';

import { buildAnalysisFenUrl, buildTrainPuzzleAnalysisUrl } from '@/lib/analysisUrl';
import { DISAGREE_REASON_LABEL } from '@/lib/disagreeReasons';
import type { DisagreeReportRow, SparringTurnFacts } from '@/types/activity';

import { Note } from './ActivityLayout';
import { ReportAuthor } from './ReportAuthor';
import { ReportList } from './ReportList';
import { REPORT_FACTS_CLASS, REPORT_ITEM_CLASS, REPORT_LINK_CLASS } from './reportStyles';

const SOURCE_LABEL: Record<DisagreeReportRow['source'], string> = {
  threat_check: 'Threat Check',
  sparring: 'Sparring',
};

const RESULT_LABEL: Record<NonNullable<DisagreeReportRow['result']>, string> = {
  caught: 'caught',
  correct_none: 'correct',
  accepted_unclear: 'accepted',
  missed: 'missed',
  wrong_arrow: 'wrong arrow',
  false_alarm: 'false alarm',
  timeout: 'timeout',
  smaller_threat: 'smaller threat',
};

function keyText(report: DisagreeReportRow): string {
  if (report.verdict === 'none') return 'No threat';
  const moves = report.key.join(', ') || '-';
  return report.verdict === 'unclear' ? `Unclear (${moves})` : moves;
}

function answerText({ arrow, result }: DisagreeReportRow): string {
  if (result === null) return '-';
  if (result === 'timeout') return 'Timeout';
  return `${arrow ?? 'No threat'} (${RESULT_LABEL[result]})`;
}

/** "One critical" or "several", the two answers to the guess. */
function guessName(isOne: boolean): string {
  return isOne ? 'one critical' : 'several good';
}

/** The guess and the move of a Sparring turn, and its points: no other page shows them to an admin. */
function TurnFacts({ turn }: { turn: SparringTurnFacts }): ReactElement {
  const { points_scored, points_possible, guessed_one, is_critical, move, best_move, move_drop } = turn;
  return (
    <Note className={REPORT_FACTS_CLASS}>
      Points: <b>{points_scored} of {points_possible}</b>
      {guessed_one !== null && is_critical !== null && (
        <>
          {' '}
          · Guess: <b>{guessName(guessed_one)}</b> (key: <b>{guessName(is_critical)}</b>)
        </>
      )}
      {move !== null && (
        <>
          {' '}
          · Move: <b>{move}</b>
          {move_drop !== null && ` (cost ${(move_drop * 100).toFixed(1)}% expected score)`}
        </>
      )}
      {best_move !== null && (
        <>
          {' '}
          · Best: <b>{best_move}</b>
        </>
      )}
    </Note>
  );
}

/** The whole game at the question, or the bare position once the game is deleted. */
function positionUrl(report: DisagreeReportRow): string {
  return report.game_id === null
    ? buildAnalysisFenUrl(report.fen, report.player)
    : buildTrainPuzzleAnalysisUrl(report.game_id, report.ply);
}

function ReportItem({ report }: { report: DisagreeReportRow }): ReactElement {
  return (
    <li className={REPORT_ITEM_CLASS} data-testid={`activity-disagree-report-${report.id}`}>
      <div className="flex justify-between gap-3 text-sm">
        <b>
          #{report.id} · {SOURCE_LABEL[report.source]} · {DISAGREE_REASON_LABEL[report.reason]}
        </b>
        <span className="whitespace-nowrap text-muted-foreground tabular-nums">{report.day}</span>
      </div>
      <ReportAuthor author={report} />
      {report.comment && <p className="mt-1.5 text-sm whitespace-pre-line wrap-anywhere">{report.comment}</p>}
      <Note className={REPORT_FACTS_CLASS}>
        Player: {report.player}
        {report.verdict !== null && (
          <>
            {' '}
            · Key: <b>{keyText(report)}</b> · Answer: <b>{answerText(report)}</b> · Rules v{report.rules_version}
            {report.rules_current ? '' : ' (older)'}
          </>
        )}
      </Note>
      {report.turn !== null && <TurnFacts turn={report.turn} />}
      <div className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-sm wrap-anywhere">
        <Link className={REPORT_LINK_CLASS} to={positionUrl(report)} target="_blank" data-testid={`activity-disagree-report-${report.id}-position`}>
          {report.game_id === null ? 'Open position' : 'Open position in game'}
        </Link>
        {report.pass_fen !== null && (
          <Link
            className={REPORT_LINK_CLASS}
            to={buildAnalysisFenUrl(report.pass_fen, report.player)}
            target="_blank"
            data-testid={`activity-disagree-report-${report.id}-pass`}
          >
            Open after a pass
          </Link>
        )}
      </div>
    </li>
  );
}

export function DisagreeReportList({ reports }: { reports: DisagreeReportRow[] }): ReactElement {
  if (reports.length === 0) return <Note>No reports in the selected range.</Note>;
  return (
    <ReportList
      entries={reports}
      renderEntry={(report) => <ReportItem key={report.id} report={report} />}
      moreTestId="activity-disagree-reports-more"
    />
  );
}

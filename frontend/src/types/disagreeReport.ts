/** "Disagree?" reports of Threat Check questions and Sparring turns. Mirrors `app/schemas/disagree_report.py`. */

/** The reasons on a Threat Check question. */
export type ThreatReportReason = 'not_a_threat' | 'threat_missed' | 'answer_should_count' | 'other';

/** A Sparring turn can also lose points on the guess and the move. */
export type DisagreeReason = ThreatReportReason | 'critical_guess_wrong' | 'move_good_enough';

/** The player's disagreement with one grade. */
export interface DisagreeReportData<R extends DisagreeReason = DisagreeReason> {
  reason: R;
  comment: string | null;
}

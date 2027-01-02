import type { DisagreeReason, ThreatReportReason } from '@/types/disagreeReport';

/** The reasons of a "Disagree?" report, as the form and the Activity page name them. */
export const DISAGREE_REASON_LABEL: Record<DisagreeReason, string> = {
  not_a_threat: 'Not a real threat',
  // Names the solution: "A threat was missed" is the headline for a threat the trainer missed.
  threat_missed: 'The solution missed a threat',
  answer_should_count: 'My answer should count',
  critical_guess_wrong: 'The critical move answer is wrong',
  move_good_enough: 'My move was good enough',
  other: 'Other',
};

/** What a Threat Check question offers, in the order of the form. A Sparring turn's come from the server. */
export const THREAT_CHECK_REASONS: readonly ThreatReportReason[] = [
  'not_a_threat',
  'threat_missed',
  'answer_should_count',
  'other',
];

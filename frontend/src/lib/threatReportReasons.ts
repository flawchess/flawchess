import type { ThreatReportReason } from '@/types/threatCheck';

/** The reasons of a "Disagree?" report on a Threat Check question, in the order of the form. */
export const THREAT_REPORT_REASONS: readonly { value: ThreatReportReason; label: string }[] = [
  { value: 'not_a_threat', label: 'Not a real threat' },
  // Names the solution: "A threat was missed" is the headline for a threat the trainer missed.
  { value: 'threat_missed', label: 'The solution missed a threat' },
  { value: 'answer_should_count', label: 'My answer should count' },
];

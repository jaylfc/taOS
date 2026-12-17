/** Who gave a Decision's answer, as one line for every face that shows it.
 * A mirrored chat answer carries the owner as `answered_by` (audit), but it was
 * reported by the asking agent, so it must not read as a verified owner answer. */
export interface AnswerProvenanceInput {
  answered_by?: string;
  source?: string;
  reported_by?: string;
}

export function answerProvenance(answer: AnswerProvenanceInput | null | undefined): string {
  if (!answer) return "answered";
  if (answer.source === "mirrored_from_chat") {
    return answer.reported_by ? `reported by ${answer.reported_by} from chat` : "reported from chat";
  }
  return answer.answered_by ? `answered by ${answer.answered_by}` : "answered";
}

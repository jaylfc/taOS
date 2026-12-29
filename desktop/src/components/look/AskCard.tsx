import { useId, type CSSProperties } from "react";
import { cn } from "@/lib/utils";
import { Check, X } from "lucide-react";
import { PillButton } from "./PillButton";
import { RoundButton } from "./RoundButton";
import { ASK_LINES, DETAIL_LINE, QUESTION_LINE, useFitsLines } from "./use-fits-lines";

export interface AskCardProps {
  question: string;
  detail?: string;
  /** Without it there is no Reply button. */
  onReply?: () => void;
  onApprove: () => void;
  onReject: () => void;
  /** Shows the whole request: offered instead of the tick when the text does not fit. */
  onOpen: () => void;
  approveLabel?: string;
  rejectLabel?: string;
  className?: string;
}

const Q = "text-[15px] font-semibold leading-[21px] text-shell-text [overflow-wrap:anywhere]";
const D = "text-[13px] leading-[19px] text-shell-text/70 [overflow-wrap:anywhere]";

/** A question an agent asks. Nobody may approve words they cannot read: the
 *  tick is there only once the question and its detail are measured to fit in
 *  four lines. The buttons go under the words when the card is narrow. */
export function AskCard({
  question, detail = "", onReply, onApprove, onReject, onOpen,
  approveLabel = "Approve", rejectLabel = "Reject", className,
}: AskCardProps) {
  const detailId = useId();
  const { ref, fits, lines } = useFitsLines(question, detail);
  // words that may be approved are all shown, however the four lines split. A long card cuts the question
  // to 2 lines (4 without a detail) and gives the detail the rest
  const limit = fits || !detail ? ASK_LINES : 2;
  const shownQ = Math.max(1, Math.min(lines.question || ASK_LINES, limit));
  const shownD = ASK_LINES - shownQ;

  return (
    <div
      role="group"
      aria-label={`Question: ${question}`}
      aria-describedby={detail ? detailId : undefined}
      className={cn("@container w-full min-w-0 shrink-0 rounded-[22px] bg-shell-surface", className)}
    >
      <div data-ask-body="" className="flex flex-col gap-3.5 p-4 @[520px]:flex-row @[520px]:items-center @[520px]:gap-4 @[520px]:pl-5">
        <div className="relative min-w-0 overflow-hidden @[520px]:flex-1">
          <p className={cn(Q, "m-0 line-clamp-[var(--shown)]")} style={{ "--shown": shownQ } as CSSProperties}>
            {question}
          </p>
          {detail && (
            <p id={detailId} className={cn(D, "m-0 mt-0.5 line-clamp-[var(--shown)]")} style={{ "--shown": shownD } as CSSProperties}>
              {detail}
            </p>
          )}
          {/* the unclipped words, only to count their lines */}
          <div ref={ref} aria-hidden="true" className="pointer-events-none invisible absolute inset-x-0 top-0">
            <p className={cn(Q, "m-0")} data-line-height={QUESTION_LINE}>{question}</p>
            <p className={cn(D, "m-0")} data-line-height={DETAIL_LINE}>{detail}</p>
          </div>
        </div>
        <div className="flex shrink-0 justify-end gap-2">
          {onReply && (
            <PillButton accessibleName={`Reply: ${question}`} onClick={onReply}>Reply</PillButton>
          )}
          <RoundButton icon={X} label={rejectLabel} onClick={onReject} />
          {fits === false ? (
            <PillButton variant="primary" accessibleName={`Open: ${question}`} onClick={onOpen}>Open</PillButton>
          ) : (
            // until measured the tick only holds its place: unseen and unreachable
            <RoundButton icon={Check} label={approveLabel} primary onClick={onApprove} className={cn(!fits && "invisible")} />
          )}
        </div>
      </div>
    </div>
  );
}

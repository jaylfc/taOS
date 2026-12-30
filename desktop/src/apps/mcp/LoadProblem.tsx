import { PillButton } from "@/components/look";

/** Something could not be loaded: say so and offer to try again. */
export function LoadProblem({ words, onRetry }: { words: string; onRetry: () => void }) {
  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-col items-start gap-3">
      <p role="alert" className="m-0 text-sm text-shell-danger">{words}</p>
      <PillButton onClick={onRetry}>Try again</PillButton>
    </div>
  );
}

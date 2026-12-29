/** A radio group of drawn choices: one tab stop, arrow keys, Home and End. */
import type { KeyboardEvent, ReactNode } from "react";

interface Props<T extends { id: string; label: string }> {
  label: string;
  testId: string;
  options: T[];
  value: string | null;
  onPick: (id: T["id"]) => void;
  render: (option: T, chosen: boolean) => ReactNode;
  className: string;
  optionClass: string;
}

export function RadioRow<T extends { id: string; label: string }>({
  label, testId, options, value, onPick, render, className, optionClass,
}: Props<T>) {
  const stop = Math.max(0, options.findIndex((o) => o.id === value));

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>, at: number) => {
    const step: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    let next: number;
    if (e.key in step) next = (at + step[e.key]! + options.length) % options.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = options.length - 1;
    else return;
    e.preventDefault();
    (e.currentTarget.parentElement?.children[next] as HTMLElement | undefined)?.focus();
    onPick(options[next]!.id);
  };

  return (
    <div role="radiogroup" aria-label={label} data-testid={testId} className={className}>
      {options.map((option, at) => (
        <button
          key={option.id}
          type="button"
          role="radio"
          aria-checked={option.id === value}
          tabIndex={at === stop ? 0 : -1}
          data-testid={`${testId}-${option.id}`}
          onClick={() => onPick(option.id)}
          onKeyDown={(e) => onKeyDown(e, at)}
          className={`${optionClass} outline-none focus-visible:ring-2 focus-visible:ring-accent`}
        >
          {render(option, option.id === value)}
        </button>
      ))}
    </div>
  );
}

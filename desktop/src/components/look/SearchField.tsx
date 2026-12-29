import { forwardRef, useImperativeHandle, useRef, type InputHTMLAttributes } from "react";
import { Search, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { FOCUS_INSET } from "./styles";

export interface SearchFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> {
  value: string;
  onChange: (value: string) => void;
  /** The accessible name. */
  label?: string;
  onEscape?: () => void;
}

/** A fully round search box: 38 px, 44 on a phone. Escape or the cross empties it. */
export const SearchField = forwardRef<HTMLInputElement, SearchFieldProps>(function SearchField(
  { value, onChange, label = "Search", onEscape, placeholder = "Search", className, onKeyDown, ...rest }, ref,
) {
  const input = useRef<HTMLInputElement>(null);
  useImperativeHandle(ref, () => input.current!);
  return (
    <label
      className={cn(
        "flex h-[38px] min-w-0 shrink-0 items-center gap-2 rounded-full bg-shell-surface-active pl-3 pr-1 max-md:h-11",
        "focus-within:ring-2 focus-within:ring-accent", className,
      )}
    >
      <Search aria-hidden="true" size={16} className="shrink-0 text-shell-text-secondary" />
      <input
        {...rest}
        ref={input}
        type="search"
        aria-label={label}
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          onKeyDown?.(e);
          if (e.key !== "Escape") return;
          if (value !== "") {
            e.preventDefault();
            e.stopPropagation();
            onChange("");
          }
          onEscape?.();
        }}
        className="h-full w-full min-w-0 bg-transparent pr-2 text-sm text-shell-text outline-none placeholder:text-shell-text-secondary [&::-webkit-search-cancel-button]:hidden"
      />
      {value !== "" && (
        <button
          type="button"
          aria-label="Clear search"
          title="Clear search"
          onClick={() => {
            onChange("");
            input.current?.focus();
          }}
          className={cn(
            "flex size-7 shrink-0 items-center justify-center rounded-full text-shell-text-secondary hover:bg-shell-surface-hover max-md:size-10",
            FOCUS_INSET,
          )}
        >
          <X aria-hidden="true" size={15} />
        </button>
      )}
    </label>
  );
});

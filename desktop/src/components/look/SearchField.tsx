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
  /** Extra classes for the clear button. */
  clearButtonClassName?: string;
}

/** A fully round search box: 38 px, 44 on a phone. Escape or the cross empties it. */
export const SearchField = forwardRef<HTMLInputElement, SearchFieldProps>(function SearchField(
  { value, onChange, label = "Search", onEscape, placeholder = "Search", clearButtonClassName, className, onKeyDown, ...rest }, ref,
) {
  const input = useRef<HTMLInputElement>(null);
  useImperativeHandle(ref, () => input.current!);
  const editable = !rest.disabled && !rest.readOnly;
  return (
    <label
      className={cn(
        "flex h-[38px] min-w-0 shrink-0 items-center gap-2 rounded-full bg-shell-surface-active pl-3 pr-1 max-md:h-11",
        "focus-within:ring-2 focus-within:ring-accent", className,
      )}
    >
      <Search aria-hidden="true" size={16} className="shrink-0 text-shell-text/70" />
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
          // while a word is being composed, Escape belongs to the input method
          if (e.key !== "Escape" || e.nativeEvent.isComposing) return;
          if (value !== "" && editable) {
            e.preventDefault();
            e.stopPropagation();
            onChange("");
          }
          onEscape?.();
        }}
        className="h-full w-full min-w-0 bg-transparent pr-2 text-sm text-shell-text outline-none placeholder:text-shell-text/70 [&::-webkit-search-cancel-button]:hidden"
      />
      {value !== "" && editable && (
        <button
          type="button"
          aria-label="Clear search"
          title="Clear search"
          onClick={() => {
            onChange("");
            input.current?.focus();
          }}
          className={cn(
            "flex size-7 shrink-0 items-center justify-center rounded-full text-shell-text/70 hover:bg-shell-surface-hover max-md:size-10",
            FOCUS_INSET,
            clearButtonClassName,
          )}
        >
          <X aria-hidden="true" size={15} />
        </button>
      )}
    </label>
  );
});

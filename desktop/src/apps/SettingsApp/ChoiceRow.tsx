/** One of a few choices in a group, with a line about it: a native radio, so
 *  the arrow keys and forms work as everywhere. The whole row is the target. */
export function ChoiceRow({ id, name, value, label, hint, checked, disabled, onPick }: {
  id: string;
  name: string;
  value: string;
  label: string;
  hint: string;
  checked: boolean;
  disabled?: boolean;
  onPick: () => void;
}) {
  return (
    <label htmlFor={id} className="-mx-2 flex min-h-11 min-w-0 flex-1 cursor-pointer items-center gap-3.5 rounded-xl px-2 has-[:disabled]:cursor-default has-[:disabled]:opacity-60 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent">
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold">{label}</span>
        <span id={`${id}-hint`} className="mt-0.5 block text-[13px] leading-[18px] text-shell-text/70">{hint}</span>
      </span>
      <input type="radio" id={id} name={name} value={value} checked={checked} disabled={disabled} onChange={onPick}
        aria-label={label} aria-describedby={`${id}-hint`}
        className="m-0 size-5 shrink-0 appearance-none rounded-full border-2 border-solid border-shell-text/50 bg-transparent outline-none checked:border-[6px] checked:border-accent" />
    </label>
  );
}

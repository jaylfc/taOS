export function InviteResult({ link, pin, instruction, copy, onDone }: {
  link: string;
  pin: string;
  instruction: string;
  copy: (text: string) => void;
  onDone: () => void;
}) {
  return (
          <section className="space-y-3" aria-label="Invite result">
            <div className="space-y-1">
              <div className="text-xs text-shell-text/70">Invite URL</div>
              <div className="flex items-center gap-2">
                <code className="text-sm break-all bg-shell-surface-active rounded-xl px-3 py-2 flex-1">
                  {link}
                </code>
                <button
                  type="button"
                  onClick={() => copy(link)}
                  className="min-h-8 rounded-full bg-shell-surface-active px-3 text-xs font-semibold hover:bg-shell-border-strong max-md:min-h-11"
                  aria-label="Copy invite URL"
                >
                  Copy
                </button>
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-xs text-shell-text/70">PIN (shown once)</div>
              <div className="flex items-center gap-2">
                <div className="text-4xl font-bold tracking-widest tabular-nums">{pin}</div>
                <button
                  type="button"
                  onClick={() => copy(pin)}
                  className="min-h-8 rounded-full bg-shell-surface-active px-3 text-xs font-semibold hover:bg-shell-border-strong max-md:min-h-11"
                  aria-label="Copy PIN"
                >
                  Copy
                </button>
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-xs text-shell-text/70">Agent instruction</div>
              <div className="flex items-start gap-2">
                <code className="text-xs break-all bg-shell-surface-active rounded-xl px-3 py-2 flex-1">{instruction}</code>
                <button
                  type="button"
                  onClick={() => copy(instruction)}
                  className="min-h-8 rounded-full bg-shell-surface-active px-3 text-xs font-semibold hover:bg-shell-border-strong max-md:min-h-11 whitespace-nowrap"
                  aria-label="Copy instruction"
                >
                  Copy
                </button>
              </div>
            </div>
            <button
              type="button"
              onClick={onDone}
              className="min-h-9 self-start rounded-full bg-accent px-5 text-[13px] font-semibold text-on-accent max-md:min-h-11"
            >
              Done
            </button>
          </section>
  );
}

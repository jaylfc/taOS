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
              <div className="text-xs text-zinc-400">Invite URL</div>
              <div className="flex items-center gap-2">
                <code className="text-sm break-all bg-zinc-800 rounded px-2 py-1 flex-1">
                  {link}
                </code>
                <button
                  type="button"
                  onClick={() => copy(link)}
                  className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700"
                  aria-label="Copy invite URL"
                >
                  Copy
                </button>
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-xs text-zinc-400">PIN (shown once)</div>
              <div className="flex items-center gap-2">
                <div className="text-4xl font-bold tracking-widest tabular-nums">{pin}</div>
                <button
                  type="button"
                  onClick={() => copy(pin)}
                  className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700"
                  aria-label="Copy PIN"
                >
                  Copy
                </button>
              </div>
            </div>
            <div className="space-y-1">
              <div className="text-xs text-zinc-400">Agent instruction</div>
              <div className="flex items-start gap-2">
                <code className="text-xs break-all bg-zinc-800 rounded px-2 py-1 flex-1">{instruction}</code>
                <button
                  type="button"
                  onClick={() => copy(instruction)}
                  className="text-xs px-2 py-1 bg-zinc-800 rounded hover:bg-zinc-700 whitespace-nowrap"
                  aria-label="Copy instruction"
                >
                  Copy
                </button>
              </div>
            </div>
            <button
              type="button"
              onClick={onDone}
              className="px-3 py-1 text-sm bg-zinc-800 rounded hover:bg-zinc-700"
            >
              Done
            </button>
          </section>
  );
}

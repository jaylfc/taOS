import { useShortcuts } from "@/hooks/use-shortcut-registry";

export function KeyboardShortcutsSection() {
  const { getAll, keyboardLockActive } = useShortcuts();
  const shortcuts = getAll();

  return (
    <section aria-label="Keyboard shortcuts">
      <h2 className="text-lg font-semibold mb-1">Keyboard Shortcuts</h2>
      <p className="text-sm text-shell-text-tertiary mb-5">View and manage keyboard shortcuts</p>

      <div className="rounded-2xl bg-white/[0.04] border border-white/[0.06] overflow-x-auto backdrop-blur-sm">
        <table className="w-full text-sm min-w-[360px]">
          <thead>
            <tr className="border-b border-white/[0.08]">
              <th className="px-5 py-3 text-left text-xs font-semibold text-shell-text-secondary uppercase tracking-wider">Shortcut</th>
              <th className="px-5 py-3 text-left text-xs font-semibold text-shell-text-secondary uppercase tracking-wider">Action</th>
              <th className="px-5 py-3 text-left text-xs font-semibold text-shell-text-secondary uppercase tracking-wider">Scope</th>
            </tr>
          </thead>
          <tbody>
            {shortcuts.length === 0 ? (
              <tr>
                <td colSpan={3} className="px-5 py-4 text-sm text-shell-text-tertiary">No shortcuts registered.</td>
              </tr>
            ) : (
              shortcuts.map((s, i) => (
                <tr key={i} className="border-b border-white/5 last:border-0">
                  <td className="px-5 py-3 font-mono text-xs text-sky-300">{s.combo}</td>
                  <td className="px-5 py-3">{s.label}</td>
                  <td className="px-5 py-3 text-shell-text-tertiary capitalize">{s.scope}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <p className={`mt-4 text-sm font-medium ${keyboardLockActive ? "text-emerald-400" : "text-shell-text-tertiary"}`}>
        Keyboard lock: {keyboardLockActive ? "Active" : "Inactive"}
      </p>
      <p className="mt-1 text-xs text-shell-text-tertiary">
        Full keyboard capture requires fullscreen mode in Chrome or Edge
      </p>
    </section>
  );
}

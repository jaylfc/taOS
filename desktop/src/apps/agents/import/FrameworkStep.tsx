export function FrameworkStep() {
  return (
            <div className="space-y-2">
              <span className="block text-xs text-shell-text-secondary mb-2">Source Framework</span>
              <div className="w-full text-left px-4 py-3 rounded-lg border border-accent bg-accent/10">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">Hermes</span>
                  <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-[var(--color-shell-hue-orange)]/20 text-[var(--color-shell-hue-orange)] leading-none">
                    Beta
                  </span>
                </div>
                <div className="text-xs mt-0.5 text-shell-text-secondary">
                  Import a profile bundle exported with <code>hermes profile export</code>.
                </div>
              </div>
              <p className="text-xs text-shell-text-tertiary mt-3">
                More frameworks are coming. For now, only Hermes bundles can be imported.
              </p>
            </div>
  );
}

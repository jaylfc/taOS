import { formatBundleSize, type SecretRow } from "../importBundle";

export function ReviewStep({
  bundle, name, customSlug, model, secrets,
}: {
  bundle: File | null;
  name: string;
  customSlug: string | null;
  model: string;
  secrets: SecretRow[];
}) {
  return (
            <div className="space-y-3">
              <span className="block text-xs text-shell-text-secondary mb-2">Review Import</span>
              <div className="rounded-lg bg-shell-bg-deep border border-shell-border divide-y divide-shell-border">
                {[
                  ["Framework", "Hermes"],
                  ["Bundle", bundle ? `${bundle.name} (${formatBundleSize(bundle.size)})` : "unknown"],
                  ["Name", customSlug || name.trim() || "unknown"],
                  ["Model", model.trim() || "From bundle"],
                  ["Secrets", `${secrets.filter((r) => r.key.trim()).length} provided`],
                ].map(([label, value]) => (
                  <div key={label} className="flex items-center justify-between px-4 py-2.5 gap-3">
                    <span className="text-xs text-shell-text-secondary shrink-0">{label}</span>
                    <span className="text-sm font-medium truncate text-right">{value}</span>
                  </div>
                ))}
              </div>
            </div>
  );
}

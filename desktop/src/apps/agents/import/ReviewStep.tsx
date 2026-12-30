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
            <div role="group" aria-label="Review Import" className="space-y-3">
              <div className="rounded-lg bg-shell-bg-deep border border-shell-border divide-y divide-shell-border">
                {[
                  ["Framework", "Hermes"],
                  ["Bundle", bundle ? `${bundle.name} (${formatBundleSize(bundle.size)})` : "No file chosen"],
                  ["Name", customSlug || name.trim() || "Not set"],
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

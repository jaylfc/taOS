import { Card } from "@/components/ui";

export function AdvancedSection() {
  return (
    <section aria-label="Advanced configuration">
      <h2 className="text-lg font-semibold mb-5">Advanced Configuration</h2>
      <Card className="p-4 space-y-4 text-sm">
        <div>
          <h3 className="font-medium mb-1">Providers (LLMs, embeddings, NPU backends)</h3>
          <p className="text-muted-foreground">
            Configure model providers in the <span className="font-medium">Providers</span> app
            (Launchpad → Providers). That's where API keys, base URLs, and per-provider
            settings live.
          </p>
        </div>
        <div>
          <h3 className="font-medium mb-1">Raw server config</h3>
          <p className="text-muted-foreground">
            Advanced settings are stored in <code className="font-mono text-xs px-1 py-0.5 rounded bg-muted">data/config.yaml</code> on
            the server. Edit the file directly and restart taOS to apply changes — there is
            no in-app YAML editor.
          </p>
        </div>
      </Card>
    </section>
  );
}

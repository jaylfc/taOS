import { ExternalLink } from "lucide-react";
import { Button, Card, CardContent } from "@/components/ui";
import { getApp } from "@/registry/app-registry";
import { useProcessStore } from "@/stores/process-store";
import type { Provider } from "./types";

export function ProviderKeyAndPriority({
  provider,
  isCloud,
  editable,
  onEdit,
}: {
  provider: Provider;
  isCloud: boolean;
  editable: boolean;
  onEdit: (mode: "key" | "priority") => void;
}) {
  const openWindow = useProcessStore((s) => s.openWindow);
  return (
    <>
    <Card className="p-3">
      <CardContent className="p-0 space-y-1">
        <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">API Key</span>
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <span className="text-xs text-shell-text-secondary">
            {provider.api_key_secret
              ? "Saved on the controller, never shown"
              : provider.has_inline_key
                ? "Key saved in the settings file"
                : !isCloud
                  ? "Not required"
                  : "No key"}
          </span>
          <div className="flex items-center gap-1.5">
            {editable && (
              <Button size="sm" variant="outline" onClick={() => onEdit("key")}>
                Replace key
              </Button>
            )}
            {provider.api_key_secret && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  const app = getApp("secrets");
                  if (app) openWindow("secrets", app.defaultSize);
                }}
              >
                <ExternalLink size={11} />
                Secrets
              </Button>
            )}
          </div>
        </div>
      </CardContent>
    </Card>

    <Card className="p-3">
      <CardContent className="p-0 space-y-1">
        <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">Priority</span>
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div>
            <span className="text-xs font-medium">{provider.priority ?? 99}</span>
            <p className="text-[11px] text-shell-text-tertiary">
              Order when several services can answer, lower goes first.
            </p>
          </div>
          {editable && (
            <Button size="sm" variant="outline" onClick={() => onEdit("priority")}>
              Change
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
    </>
  );
}

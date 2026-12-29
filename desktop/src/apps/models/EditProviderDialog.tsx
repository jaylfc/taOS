import { useState } from "react";
import { X } from "lucide-react";
import { Button, Card, CardContent, Input, Label } from "@/components/ui";
import { patchProvider, replaceProviderKey } from "./providerApi";
import type { Provider } from "./types";

export function EditProviderDialog({
  provider,
  mode,
  onSaved,
  onClose,
}: {
  provider: Provider;
  mode: "address" | "key" | "priority";
  onSaved: () => void;
  onClose: () => void;
}) {
  const [value, setValue] = useState(
    mode === "address"
      ? provider.url
      : mode === "priority"
        ? String(provider.priority ?? 99)
        : "",
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSave() {
    setSaving(true);
    setError(null);
    try {
      if (mode === "address") {
        await patchProvider(provider.name, { url: value.trim() });
      } else if (mode === "priority") {
        const n = Number.parseInt(value.trim(), 10);
        if (!Number.isFinite(n) || n < 1 || n > 999) {
          setError("Enter a number between 1 and 999.");
          setSaving(false);
          return;
        }
        await patchProvider(provider.name, { priority: n });
      } else {
        await replaceProviderKey(provider, value);
      }
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save change.");
      setSaving(false);
    }
  }

  const label =
    mode === "address" ? "Address" : mode === "priority" ? "Priority" : "New API key";
  const heading =
    mode === "address"
      ? `Change address for ${provider.name}`
      : mode === "priority"
        ? `Change priority for ${provider.name}`
        : `Replace key for ${provider.name}`;

  return (
    <div
      className="absolute inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={heading}
    >
      <Card className="w-full max-w-md bg-shell-surface shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <CardContent className="p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">{heading}</h2>
            <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close">
              <X size={16} />
            </Button>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="edit-prov-val">{label}</Label>
            <Input
              id="edit-prov-val"
              type={mode === "address" ? "url" : mode === "priority" ? "number" : "password"}
              min={mode === "priority" ? 1 : undefined}
              max={mode === "priority" ? 999 : undefined}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder={mode === "address" ? "https://..." : mode === "priority" ? "99" : "sk-..."}
              className="font-mono"
              autoFocus
            />
            {mode === "priority" && (
              <p className="text-[11px] text-shell-text-tertiary">
                Order when several services can answer, lower goes first.
              </p>
            )}
          </div>

          {error && (
            <p role="alert" className="text-xs text-red-400">
              {error}
            </p>
          )}

          <div className="flex justify-end gap-2">
            <Button size="sm" variant="secondary" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button size="sm" onClick={handleSave} disabled={saving || !value.trim()}>
              {saving ? "Saving..." : "Save"}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

import { useState } from "react";
import { Button, Card, CardContent } from "@/components/ui";
import { DialogShell } from "./DialogShell";
import type { KeyLeft } from "./KeyLeftNotice";
import { deleteSecret, removeProvider } from "./providerApi";
import type { Provider } from "./types";

export function RemoveProviderDialog({
  provider,
  agentNames,
  sharedKeyWith,
  onRemoved,
  onKeyLeft,
  onClose,
}: {
  provider: Provider;
  agentNames: string[];
  sharedKeyWith: string[];
  onRemoved: () => void;
  onKeyLeft: (left: KeyLeft) => void;
  onClose: () => void;
}) {
  const canDeleteKey = Boolean(provider.api_key_secret) && sharedKeyWith.length === 0;
  const [alsoDeleteKey, setAlsoDeleteKey] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleRemove() {
    setRemoving(true);
    setError(null);
    try {
      await removeProvider(provider.name);
      if (alsoDeleteKey && canDeleteKey && provider.api_key_secret) {
        const secret = provider.api_key_secret;
        await deleteSecret(secret).catch((e: unknown) =>
          onKeyLeft({ provider: provider.name, secret, reason: e instanceof Error ? e.message : "no reason given" }),
        );
      }
      onRemoved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not remove provider.");
      setRemoving(false);
    }
  }

  return (
    <DialogShell
      label={`Remove ${provider.name}`}
      className="absolute inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      onClose={removing ? () => {} : onClose}
    >
      <Card className="w-full max-w-md bg-shell-surface shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <CardContent className="p-5 space-y-4">
          <h2 className="text-sm font-semibold">Remove {provider.name}?</h2>
          <p className="text-xs text-shell-text-secondary">
            {agentNames.length > 0
              ? `Used by: ${agentNames.join(", ")}. Its models will leave the list you choose from.`
              : "No agent uses it. Its models will leave the list you choose from."}
          </p>

          {canDeleteKey && (
            <label className="flex items-center gap-2 text-xs text-shell-text-secondary cursor-pointer">
              <input
                type="checkbox"
                checked={alsoDeleteKey}
                onChange={(e) => setAlsoDeleteKey(e.target.checked)}
              />
              Also delete the saved API key ({provider.api_key_secret})
            </label>
          )}
          {provider.api_key_secret && sharedKeyWith.length > 0 && (
            <p className="text-xs text-shell-text-tertiary">
              The saved key is kept because {sharedKeyWith.join(", ")} also uses it.
            </p>
          )}

          {error && (
            <p role="alert" className="text-xs text-red-400">
              {error}
            </p>
          )}

          <div className="flex justify-end gap-2">
            <Button size="sm" variant="secondary" onClick={onClose} disabled={removing}>
              Cancel
            </Button>
            <Button size="sm" variant="destructive" onClick={handleRemove} disabled={removing}>
              {removing ? "Removing..." : "Remove"}
            </Button>
          </div>
        </CardContent>
      </Card>
    </DialogShell>
  );
}

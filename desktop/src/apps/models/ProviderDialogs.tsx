import { useState } from "react";
import { Cloud, RefreshCw, X } from "lucide-react";
import { Button, Card, CardContent, Input, Label } from "@/components/ui";
import { CLOUD_PROVIDER_META } from "@/lib/cloud-providers";
import { useIsMobile } from "@/hooks/use-is-mobile";
import {
  addProviderWithKey,
  deleteSecret,
  patchProvider,
  replaceProviderKey,
  testProvider,
} from "./providerApi";
import { DEFAULT_PROVIDER_URLS, type Provider, type TestResult } from "./types";

export function AddProviderDialog({
  initialKind,
  cloudTypes,
  localTypes,
  onSaved,
  onClose,
}: {
  initialKind: "cloud" | "local";
  cloudTypes: string[];
  localTypes: string[];
  onSaved: () => void;
  onClose: () => void;
}) {
  const isMobile = useIsMobile();
  const [kind, setKind] = useState<"cloud" | "local">(initialKind);
  const [type, setType] = useState<string>(
    initialKind === "cloud" ? (cloudTypes[0] ?? "openai") : (localTypes[0] ?? "ollama"),
  );
  const [name, setName] = useState("");
  const [url, setUrl] = useState(
    DEFAULT_PROVIDER_URLS[initialKind === "cloud" ? (cloudTypes[0] ?? "openai") : (localTypes[0] ?? "ollama")] ?? "",
  );
  const [priority, setPriority] = useState("99");
  const [apiKey, setApiKey] = useState("");
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<TestResult>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isCloud = kind === "cloud";
  const typeOptions = isCloud ? cloudTypes : localTypes;
  const cloudMeta = CLOUD_PROVIDER_META[type];

  function selectType(next: string) {
    setType(next);
    setUrl(CLOUD_PROVIDER_META[next]?.url ?? DEFAULT_PROVIDER_URLS[next] ?? "");
    if (!name.trim()) setName(CLOUD_PROVIDER_META[next]?.label ?? next);
    setTestResult(null);
  }

  async function handleTest() {
    setTesting(true);
    setTestResult(null);
    setError(null);
    try {
      setTestResult(await testProvider(type, url));
    } catch (e) {
      setTestResult({ reachable: false, error: e instanceof Error ? e.message : "Network error" });
    } finally {
      setTesting(false);
    }
  }

  async function handleSave() {
    if (!name.trim()) {
      setError("Name is required.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const parsedPriority = Number.parseInt(priority.trim(), 10);
      await addProviderWithKey(
        {
          name: name.trim(),
          type,
          url: url.trim(),
          priority: Number.isFinite(parsedPriority) && parsedPriority >= 1 ? parsedPriority : undefined,
        },
        apiKey,
      );
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not add provider.");
      setSaving(false);
    }
  }

  return (
    <div
      className={
        isMobile
          ? "absolute inset-0 z-50 flex items-end bg-black/50 backdrop-blur-sm"
          : "absolute inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      }
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={isCloud ? "Add cloud service" : "Add local engine"}
    >
      <Card
        className={
          isMobile
            ? "w-full max-h-[92%] overflow-y-auto bg-shell-surface shadow-2xl rounded-t-2xl"
            : "w-full max-w-md max-h-full overflow-y-auto bg-shell-surface shadow-2xl"
        }
        onClick={(e) => e.stopPropagation()}
      >
        <CardContent className="p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Cloud size={16} className="text-accent" />
              <h2 className="text-sm font-semibold">
                {isCloud ? "Add cloud service" : "Add local engine"}
              </h2>
            </div>
            <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close">
              <X size={16} />
            </Button>
          </div>

          <div className="flex gap-2">
            <Button
              size="sm"
              variant={isCloud ? "default" : "outline"}
              onClick={() => {
                setKind("cloud");
                const t = cloudTypes[0] ?? "openai";
                setType(t);
                setUrl(DEFAULT_PROVIDER_URLS[t] ?? "");
              }}
            >
              Cloud service
            </Button>
            <Button
              size="sm"
              variant={!isCloud ? "default" : "outline"}
              onClick={() => {
                setKind("local");
                const t = localTypes[0] ?? "ollama";
                setType(t);
                setUrl(DEFAULT_PROVIDER_URLS[t] ?? "");
              }}
            >
              Local engine
            </Button>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="add-prov-type">Type</Label>
            <select
              id="add-prov-type"
              value={type}
              onChange={(e) => selectType(e.target.value)}
              className="flex h-9 w-full rounded-lg border border-white/10 bg-shell-bg-deep px-3 py-1 text-sm text-shell-text"
            >
              {typeOptions.map((t) => (
                <option key={t} value={t}>
                  {CLOUD_PROVIDER_META[t]?.label ?? t}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="add-prov-name">Name</Label>
            <Input
              id="add-prov-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={cloudMeta?.label ?? "my-engine"}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="add-prov-url">Address</Label>
            <Input
              id="add-prov-url"
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://api.openai.com/v1"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="add-prov-priority">Priority</Label>
            <Input
              id="add-prov-priority"
              type="number"
              min={1}
              max={999}
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
            />
            <p className="text-[11px] text-shell-text-tertiary">
              Order when several services can answer, lower goes first.
            </p>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="add-prov-key">
              {isCloud ? "API Key" : "API Key (not required)"}
            </Label>
            <Input
              id="add-prov-key"
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={cloudMeta?.keyPlaceholder ?? "sk-..."}
              className="font-mono"
            />
          </div>

          {testResult && (
            <div
              role="status"
              className={`text-xs rounded-lg px-3 py-2 border ${
                testResult.reachable
                  ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-300"
                  : "bg-red-500/10 border-red-500/20 text-red-300"
              }`}
            >
              {testResult.reachable
                ? `Answered in ${testResult.response_ms ?? 0} ms (probe carries no key).`
                : `Not answering: ${testResult.error ?? "could not reach address"}`}
            </div>
          )}

          {error && (
            <div role="alert" className="text-xs text-red-300 bg-red-500/10 border border-red-500/20 rounded px-2.5 py-1.5">
              {error}
            </div>
          )}

          <div className="flex items-center gap-2 pt-1 flex-wrap">
            <Button variant="outline" size="sm" onClick={handleTest} disabled={testing || !url.trim()}>
              <RefreshCw size={13} className={testing ? "animate-spin" : ""} />
              {testing ? "Checking..." : "Check now"}
            </Button>
            <Button size="sm" onClick={handleSave} disabled={saving || !name.trim()}>
              {saving ? "Saving..." : "Save"}
            </Button>
            <Button size="sm" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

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

export function RemoveProviderDialog({
  provider,
  agentNames,
  sharedKeyWith,
  onRemoved,
  onClose,
}: {
  provider: Provider;
  agentNames: string[];
  sharedKeyWith: string[];
  onRemoved: () => void;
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
      const res = await fetch(`/api/providers/${encodeURIComponent(provider.name)}`, {
        method: "DELETE",
        credentials: "include",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error((err as { error?: string }).error || `Could not remove (${res.status})`);
      }
      if (alsoDeleteKey && canDeleteKey && provider.api_key_secret) {
        await deleteSecret(provider.api_key_secret).catch(() => {});
      }
      onRemoved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not remove provider.");
      setRemoving(false);
    }
  }

  return (
    <div
      className="absolute inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={`Remove ${provider.name}`}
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
    </div>
  );
}

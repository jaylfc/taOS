import { useState } from "react";
import { KeyRound, X } from "lucide-react";
import {
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Input,
  Label,
} from "@/components/ui";
import type { Secret } from "../SecretsApp";

export const MASKED = "\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022";

/* ------------------------------------------------------------------ */
/*  AddEditDialog                                                      */
/* ------------------------------------------------------------------ */

export function AddEditDialog({
  initial,
  saving = false,
  error = null,
  onSave,
  onClose,
}: {
  initial: Partial<Secret> | null;
  saving?: boolean;
  error?: string | null;
  onSave: (secret: Secret) => void | Promise<void>;
  onClose: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  // An edit always starts with an EMPTY replacement field: the row value is
  // the mask or a failed-reveal placeholder, never something to resend. The
  // PUT body carries `value` only when a replacement was typed here.
  const [value, setValue] = useState("");
  const [category, setCategory] = useState(initial?.category ?? "api-key");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [agentsStr, setAgentsStr] = useState(initial?.agents?.join(", ") ?? "");

  const isEdit = !!initial?.name;

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (saving || !name.trim()) return;
    void onSave({
      id: initial?.id ?? 0,
      name: name.trim(),
      category,
      value,
      description: description.trim(),
      agents: agentsStr
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    });
  };

  return (
    <div
      className="absolute inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={isEdit ? "Edit secret" : "Add secret"}
    >
      <Card
        className="w-full max-w-md max-h-full flex flex-col shadow-2xl overflow-hidden bg-shell-surface"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <CardHeader className="flex flex-row items-center justify-between border-b border-white/5 px-5 py-4 shrink-0">
          <div className="flex items-center gap-2">
            <KeyRound size={16} className="text-accent" />
            <CardTitle className="text-sm font-semibold">{isEdit ? "Edit Secret" : "Add Secret"}</CardTitle>
          </div>
          <Button
            variant="ghost"
            size="icon"
            onClick={onClose}
            aria-label="Close dialog"
            className="h-7 w-7"
          >
            <X size={16} />
          </Button>
        </CardHeader>

        <form onSubmit={handleSubmit}>
          <CardContent className="px-5 py-4 space-y-3.5 flex-1 overflow-y-auto">
            <fieldset disabled={saving} className="space-y-3.5 m-0 p-0 border-0 min-w-0">
            <div className="space-y-1.5">
              <Label htmlFor="secret-name">Name</Label>
              <Input
                id="secret-name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="OPENAI_API_KEY"
                disabled={isEdit}
                autoFocus={!isEdit}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="secret-value">Value</Label>
              {category === "ssh-keys" ? (
                <textarea
                  id="secret-value"
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                  placeholder={isEdit ? "Leave blank to keep existing" : "-----BEGIN OPENSSH PRIVATE KEY-----\n..."}
                  className="flex w-full rounded-lg border border-white/10 bg-shell-bg-deep px-3 py-2 text-sm text-shell-text font-mono focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20 resize-y min-h-[120px]"
                  autoFocus={isEdit}
                  aria-label="SSH private key value"
                  spellCheck={false}
                />
              ) : (
                <Input
                  id="secret-value"
                  type="password"
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                  placeholder={isEdit ? "Leave blank to keep existing" : "sk-..."}
                  className="font-mono"
                  autoFocus={isEdit}
                />
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="secret-category">Category</Label>
              <select
                id="secret-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="flex h-9 w-full rounded-lg border border-white/10 bg-shell-bg-deep px-3 py-1 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20"
              >
                <option value="api-key">API Key</option>
                <option value="credential">Credential</option>
                <option value="token">Token</option>
                <option value="config">Config</option>
                <option value="ssh-keys">SSH Key</option>
                <option value="github-installation">GitHub Installation</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="secret-description">Description</Label>
              <Input
                id="secret-description"
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="What is this secret used for?"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="secret-agents">Agent Access (comma-separated)</Label>
              <Input
                id="secret-agents"
                type="text"
                value={agentsStr}
                onChange={(e) => setAgentsStr(e.target.value)}
                placeholder="research-agent, code-reviewer"
              />
            </div>
            </fieldset>

            {error && (
              <p className="text-xs text-red-400" role="alert">
                {error}
              </p>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="secondary"
                onClick={onClose}
                disabled={saving}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={saving}>
                {saving ? (isEdit ? "Updating..." : "Adding...") : isEdit ? "Update" : "Add"}
              </Button>
            </div>
          </CardContent>
        </form>
      </Card>
    </div>
  );
}

import { PillButton } from "@/components/look";
import { FIELD, HEADING } from "../look";
import { Plus, X } from "lucide-react";
import { Card } from "@/components/ui";
import { slugifyClient, isValidSlug, SLUG_REGEX } from "@/lib/slug";
import { type SecretRow } from "../importBundle";

export function DetailsStep({
  name, setName, customSlug, setCustomSlug, editingSlug, setEditingSlug, model, setModel, secrets, setSecrets,
}: {
  name: string;
  setName: (v: string) => void;
  customSlug: string | null;
  setCustomSlug: (v: string | null) => void;
  editingSlug: boolean;
  setEditingSlug: (v: boolean) => void;
  model: string;
  setModel: (v: string) => void;
  secrets: SecretRow[];
  setSecrets: React.Dispatch<React.SetStateAction<SecretRow[]>>;
}) {
  function updateSecret(i: number, patch: Partial<SecretRow>) {
    setSecrets((prev) => prev.map((row, j) => (j === i ? { ...row, ...patch } : row)));
  }

  return (
            <Card className="p-0 border-0 bg-transparent shadow-none space-y-4">
              <div>
                <label htmlFor="import-agent-name" className={`${HEADING} mb-1.5 block`}>
                  Agent Name
                </label>
                <input className={FIELD}
                  id="import-agent-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="my-agent"
                  autoFocus
                />
                {(() => {
                  const derivedSlug = slugifyClient(name);
                  const slug = customSlug ?? derivedSlug;
                  const slugInvalid = customSlug !== null && !isValidSlug(customSlug);
                  return (
                    <>
                      <div className="text-xs opacity-60 mt-1">
                        Slug: <code>{slug || "none yet"}</code>{" "}
                        {!slug && name.trim() && (
                          <span>
                            (this name has no Latin letters: click "edit" to
                            set a slug yourself, or the agent name will be
                            rejected){" "}
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            setCustomSlug(customSlug ?? derivedSlug);
                            setEditingSlug(true);
                          }}
                          className="inline-flex min-h-9 items-center rounded-full px-2 text-[13px] font-semibold text-accent-strong outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
                        >
                          edit
                        </button>
                      </div>
                      {editingSlug && (
                        <input
                          value={customSlug ?? derivedSlug}
                          onChange={(e) => setCustomSlug(e.target.value)}
                          onBlur={() => setEditingSlug(false)}
                          className={`${FIELD} mt-1`}
                          aria-label="Edit slug"
                          pattern={SLUG_REGEX.source}
                        />
                      )}
                      {slugInvalid && (
                        <p className="mt-1 text-xs text-[var(--color-shell-hue-red)]">
                          Slug must match <code>[a-z0-9][a-z0-9-]&#123;0,62&#125;</code>
                        </p>
                      )}
                    </>
                  );
                })()}
              </div>

              <div>
                <label htmlFor="import-agent-model" className={`${HEADING} mb-1.5 block`}>
                  Model
                  <span className="ml-1.5 font-normal text-shell-text-tertiary">(optional)</span>
                </label>
                <input className={FIELD}
                  id="import-agent-model"
                  type="text"
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  placeholder="Leave empty to keep the bundle's model"
                  aria-describedby="import-agent-model-desc"
                />
                <p id="import-agent-model-desc" className="mt-1 text-xs text-shell-text-tertiary">
                  Override the chat model, or leave blank to use the one recorded in the bundle.
                </p>
              </div>

              <div>
                <label className={`${HEADING} mb-1.5 block`}>
                  Secrets
                  <span className="ml-1.5 font-normal text-shell-text-tertiary">
                    (env vars required by the bundle)
                  </span>
                </label>
                <div className="space-y-1.5">
                  {secrets.map((row, i) => (
                    <div key={i} className="flex items-center gap-2">
                      <input
                        value={row.key}
                        onChange={(e) => updateSecret(i, { key: e.target.value })}
                        placeholder="ENV_VAR_NAME"
                        className={`${FIELD} flex-1 font-mono`}
                        aria-label={`Secret name ${i + 1}`}
                      />
                      <input
                        value={row.value}
                        onChange={(e) => updateSecret(i, { value: e.target.value })}
                        placeholder="value"
                        type="password"
                        className={`${FIELD} flex-1`}
                        aria-label={`Secret value ${i + 1}`}
                      />
                      <button
                        type="button"
                        onClick={() => setSecrets((prev) => prev.filter((_, j) => j !== i))}
                        className="flex size-9 shrink-0 items-center justify-center rounded-full text-shell-text/70 outline-none hover:text-shell-danger focus-visible:ring-2 focus-visible:ring-accent max-md:size-11"
                        aria-label={`Remove secret ${i + 1}`}
                      >
                        <X size={14} />
                      </button>
                    </div>
                  ))}
                  <PillButton
                    onClick={() => setSecrets((prev) => [...prev, { key: "", value: "" }])}
                    className="w-full"
                  >
                    <Plus size={13} />
                    Add secret
                  </PillButton>
                </div>
              </div>
            </Card>
  );
}

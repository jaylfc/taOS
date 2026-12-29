import { FIELD, HEADING } from "../look";
import { EmojiPickerField } from "@/components/EmojiPicker";
import { Card } from "@/components/ui";
import { slugifyClient, isValidSlug, SLUG_REGEX } from "@/lib/slug";
import { COLORS } from "../constants";
import type { DeployWizardState } from "./use-deploy-wizard";

export function NameStep({ w }: { w: DeployWizardState }) {
  const { name, setName, customSlug, setCustomSlug, editingSlug, setEditingSlug, color, setColor, emoji, setEmoji } = w;
  return (
            <Card className="p-0 border-0 bg-transparent shadow-none space-y-4">
              <div>
                <label htmlFor="agent-name" className={`${HEADING} mb-1.5 block`}>
                  Agent Name
                </label>
                <input className={FIELD}
                  id="agent-name"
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
                <label className={`${HEADING} mb-1.5 block`}>Color</label>
                <div className="flex gap-2" role="radiogroup" aria-label="Agent color">
                  {COLORS.map((c) => (
                    <button
                      key={c}
                      onClick={() => setColor(c)}
                      className={`w-7 h-7 rounded-full border-2 transition-all ${
                        color === c ? "border-white scale-110" : "border-transparent"
                      }`}
                      style={{ backgroundColor: c }}
                      role="radio"
                      aria-checked={color === c}
                      aria-label={c}
                    />
                  ))}
                </div>
              </div>
              <div>
                <label htmlFor="agent-emoji" className={`${HEADING} mb-1.5 block`}>
                  Emoji
                  <span className="ml-1.5 font-normal text-shell-text-tertiary">
                    (defaults to the framework icon)
                  </span>
                </label>
                <input
                  id="agent-emoji"
                  type="text"
                  value={emoji}
                  onChange={(e) => {
                    setEmoji(e.target.value);
                  }}
                  placeholder={"\u{1F916}"}
                  aria-describedby="agent-emoji-desc"
                  className={`${FIELD} !w-32`}
                />
                <p
                  id="agent-emoji-desc"
                  className="mt-1 text-xs text-shell-text-tertiary"
                >
                  Paste any unicode emoji, or use the picker. Leave empty to
                  show no emoji.
                </p>
                <div className="mt-2">
                  <EmojiPickerField value={emoji} onChange={setEmoji} />
                </div>
              </div>
            </Card>
  );
}

import { useEffect, useRef, useState } from "react";
import { useFocusTrap } from "@/hooks/use-focus-trap";
import { createPortal } from "react-dom";
import { projectsApi, type ElementType } from "@/lib/projects";
import { ELEMENT_TYPES, ELEMENT_TYPE_ORDER } from "./elements/types";
import { useVisualViewport } from "@/hooks/use-visual-viewport";
import { FIELD, LABEL } from "./shell/form";

const slugify = (s: string) =>
  s.toLowerCase().trim().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

interface ElementDraft {
  name: string;
  type: string;
}

export function CreateProjectDialog({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: () => void;
}) {
  const [step, setStep] = useState<1 | 2>(1);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [description, setDescription] = useState("");
  const [elements, setElements] = useState<ElementDraft[]>([{ name: "", type: "generic" }]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // On the mobile shell the on-screen keyboard shrinks the visible area, so a
  // centred dialog gets pushed behind it. Anchor the card to the top of what
  // is actually visible (accounting for visualViewport.offsetTop) and cap its
  // height at the visual viewport, scrolling inside so the focused field and
  // the Create button stay in view.
  const viewport = useVisualViewport();
  const viewportHeight = viewport.height || (typeof window !== "undefined" ? window.innerHeight : 0);
  const viewportOffsetTop = viewport.offsetTop || 0;

  const box = useRef<HTMLDivElement>(null);
  useFocusTrap(box, true);
  // While the project is being made the dialog stays: its error would be lost.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.isComposing && !submitting) onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, submitting]);

  const createProject = async () => {
    const trimmedName = name.trim();
    if (!trimmedName) {
      setError("Name is required.");
      return null;
    }
    return projectsApi.create({
      name: trimmedName,
      slug: slug.trim() || slugify(trimmedName),
      description: description.trim(),
    });
  };

  // Step 1 submit: create the project only (skip elements). Enter-to-submit and
  // the primary "Create" button both take this path, so a project with no
  // elements is byte-for-byte today's behaviour.
  const onSubmitStep1 = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await createProject();
      onCreated();
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  // Step 2 submit: create the project, then each named element in parallel.
  const onSubmitStep2 = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    const named = elements.filter((el) => el.name.trim());
    setSubmitting(true);
    setError(null);
    try {
      const project = await createProject();
      if (!project) return;
      await Promise.all(
        named.map((el) =>
          projectsApi.elements.create(project.id, {
            name: el.name.trim(),
            slug: slugify(el.name.trim()),
            type: (el.type || "generic") as ElementType,
          }),
        ),
      );
      onCreated();
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return createPortal(
    <div
      ref={box}
      role="dialog"
      aria-modal="true"
      aria-label="Create project"
      className="fixed inset-0 z-[10001] bg-shell-bg-deep/70 flex flex-col items-center p-4"
      style={{}}
    >
      <div style={{ paddingTop: viewportOffsetTop + 4 }} className="w-full flex flex-col items-center">
      <form
        onSubmit={step === 1 ? onSubmitStep1 : onSubmitStep2}
        className="flex w-full max-w-md flex-col gap-3 overflow-y-auto rounded-3xl bg-shell-bg p-5 text-shell-text shadow-2xl ring-1 ring-shell-border-strong"
        style={{ maxHeight: viewportHeight ? `min(${viewportHeight - 32}px, 92vh)` : undefined }}
      >
        <h3 className="m-0 text-[17px] font-bold">
          {step === 1 ? "New Project" : "Add elements"}
        </h3>

        {step === 1 && (
          <>
            <label className={LABEL}>
              Name
              <input
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  if (!slugTouched) setSlug(slugify(e.target.value));
                }}
                required
                autoFocus
                className={FIELD}
              />
            </label>
            <label className={LABEL}>
              Slug
              <input
                value={slug}
                onChange={(e) => {
                  setSlug(e.target.value);
                  setSlugTouched(true);
                }}
                pattern="[a-z0-9-]+"
                required
                className={FIELD}
              />
            </label>
            <label className={LABEL}>
              Description
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                rows={3}
                className={FIELD}
              />
            </label>
          </>
        )}

        {step === 2 && (
          <div className="space-y-2">
            <p className="text-[13px] text-shell-text/70">
              Optional. Give the project a few nested elements. Leave blank to skip.
            </p>
            {elements.map((el, i) => (
              <div key={i} className="flex gap-2 items-center">
                <input
                  value={el.name}
                  onChange={(e) => {
                    const next = [...elements];
                    next[i] = { ...next[i]!, name: e.target.value };
                    setElements(next);
                  }}
                  placeholder="Element name"
                  aria-label={`Element ${i + 1} name`}
                  className="h-9 min-w-0 flex-1 rounded-full bg-shell-surface-active px-3.5 text-sm outline-none focus:ring-2 focus:ring-accent max-md:h-11"
                />
                <select
                  value={el.type}
                  onChange={(e) => {
                    const next = [...elements];
                    next[i] = { ...next[i]!, type: e.target.value };
                    setElements(next);
                  }}
                  aria-label={`Element ${i + 1} type`}
                  className="h-9 rounded-full bg-shell-surface-active px-2 text-sm outline-none focus:ring-2 focus:ring-accent max-md:h-11"
                >
                  {ELEMENT_TYPE_ORDER.map((t) => (
                    <option key={t} value={t}>
                      {ELEMENT_TYPES[t]!.label}
                      {t === "generic" ? " (default)" : ""}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  aria-label={`Remove element ${i + 1}`}
                  onClick={() => setElements(elements.filter((_, j) => j !== i))}
                  className="size-9 shrink-0 rounded-full text-shell-text/70 hover:bg-shell-surface-hover max-md:size-11"
                >
                  ✕
                </button>
              </div>
            ))}
            <button
              type="button"
              onClick={() => setElements([...elements, { name: "", type: "generic" }])}
              className="min-h-9 self-start text-sm font-semibold max-md:min-h-11"
            >
              + Add another element
            </button>
          </div>
        )}

        {error && <div role="alert" className="mt-2 text-sm text-shell-danger">{error}</div>}

        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onClose} disabled={submitting} className="min-h-9 rounded-full bg-shell-surface-active px-4 text-[13px] font-semibold disabled:opacity-45 max-md:min-h-11">
            Cancel
          </button>
          {step === 1 ? (
            <>
              <button
                type="button"
                onClick={() => setStep(2)}
                className="min-h-9 rounded-full bg-shell-surface-active px-4 text-[13px] font-semibold max-md:min-h-11"
              >
                Add elements
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="min-h-9 rounded-full bg-accent px-5 text-[13px] font-semibold text-on-accent disabled:opacity-45 max-md:min-h-11"
              >
                {submitting ? "Creating…" : "Create"}
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={() => setStep(1)}
                disabled={submitting}
                className="min-h-9 rounded-full bg-shell-surface-active px-4 text-[13px] font-semibold disabled:opacity-45 max-md:min-h-11"
              >
                Back
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="min-h-9 rounded-full bg-accent px-5 text-[13px] font-semibold text-on-accent disabled:opacity-45 max-md:min-h-11"
              >
                {submitting ? "Creating…" : "Create project & elements"}
              </button>
            </>
          )}
        </div>
      </form>
      </div>
    </div>,
    document.body,
  );
}

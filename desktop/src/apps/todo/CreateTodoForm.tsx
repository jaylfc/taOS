import { useState, useRef, useEffect } from "react";
import { PillButton } from "@/components/look";
import { withCsrf } from "@/lib/csrf";
import type { TodoList } from "../TodoApp";

export function CreateTodoForm({
  onCreated,
  onCancel,
}: {
  onCreated: (list: TodoList) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  async function create() {
    if (!title.trim() || creating) return;
    setCreating(true);
    setError(null);
    try {
      const r = await fetch(
        "/api/todo",
        withCsrf({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: title.trim() }),
        }),
      );
      if (!r.ok) throw new Error("Could not create list.");
      const doc: TodoList = await r.json();
      setCreating(false);
      onCreated(doc);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create list.");
      setCreating(false);
    }
  }

  return (
    <div className="flex flex-col gap-2 rounded-[20px] bg-shell-surface p-3">
      <input
        ref={inputRef}
        type="text"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        placeholder="List title..."
        aria-label="New list title"
        maxLength={255}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return;
          if (e.key === "Enter") {
            e.preventDefault();
            void create();
          }
          if (e.key === "Escape") onCancel();
        }}
        className="w-full rounded-xl bg-shell-surface-active px-3 py-2 text-sm text-shell-text placeholder:text-shell-text/70 outline-none focus-visible:ring-2 focus-visible:ring-accent"
      />
      {error && (
        <p className="text-xs text-shell-danger" role="alert">
          {error}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <PillButton
          type="button"
          onClick={onCancel}
          disabled={creating}
          aria-label="Cancel"
        >
          Cancel
        </PillButton>
        <PillButton
          type="button"
          variant="primary"
          onClick={create}
          disabled={creating || !title.trim()}
          aria-label="Create list"
        >
          {creating ? "Creating..." : "Create"}
        </PillButton>
      </div>
    </div>
  );
}

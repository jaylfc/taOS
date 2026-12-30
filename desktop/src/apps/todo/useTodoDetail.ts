import { useState, useEffect, useCallback, useRef } from "react";
import { withCsrf } from "@/lib/csrf";
import { localInputToIsoOffset } from "./dateUtils";
import type { TodoItem, TodoItemPatch } from "./TodoItemRow";

interface TodoDetail {
  id: string;
  owner_user_id: string;
  title: string;
  created_at: number;
  updated_at: number;
  archived_at: number | null;
  items: TodoItem[];
}

export function useTodoDetail(listId: string) {
  const [doc, setDoc] = useState<TodoDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [newText, setNewText] = useState("");
  const [newDueAt, setNewDueAt] = useState("");
  const [newRemindAt, setNewRemindAt] = useState("");
  const [adding, setAdding] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);
  const pendingToggles = useRef<Set<string>>(new Set());

  const loadReqRef = useRef(0);
  const loadDoc = useCallback(async () => {
    const myReq = ++loadReqRef.current;
    try {
      const r = await fetch(`/api/todo/${listId}`);
      if (!r.ok) throw new Error("Could not load list.");
      const raw = await r.json();
      const data: TodoDetail = {
        ...raw,
        items: Array.isArray(raw.items) ? raw.items : [],
      };
      if (loadReqRef.current === myReq) {
        setDoc(data);
        setError(null);
      }
    } catch {
      if (loadReqRef.current === myReq) setError("Could not load list.");
    } finally {
      if (loadReqRef.current === myReq) setLoading(false);
    }
  }, [listId]);

  useEffect(() => {
    setLoading(true);
    setError(null);
    setDoc(null);
    loadDoc();
  }, [loadDoc]);

  async function addItem() {
    const submittedText = newText;
    const submittedDue = newDueAt;
    const submittedRemind = newRemindAt;
    if (!submittedText.trim() || !doc || adding) return;
    const payload: Record<string, string> = { text: submittedText.trim() };
    if (submittedDue.trim()) {
      const dueIso = localInputToIsoOffset(submittedDue);
      if (!dueIso) {
        setError("Invalid due date (that clock time does not exist on that day).");
        return;
      }
      payload.due_at = dueIso;
    }
    if (submittedRemind.trim()) {
      const remindIso = localInputToIsoOffset(submittedRemind);
      if (!remindIso) {
        setError("Invalid reminder time (that clock time does not exist on that day).");
        return;
      }
      payload.remind_at = remindIso;
    }
    setAdding(true);
    try {
      const r = await fetch(
        `/api/todo/${doc.id}/items`,
        withCsrf({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }),
      );
      if (!r.ok) throw new Error("Could not add task.");
      setNewText((cur) => (cur === submittedText ? "" : cur));
      setNewDueAt((cur) => (cur === submittedDue ? "" : cur));
      setNewRemindAt((cur) => (cur === submittedRemind ? "" : cur));
      setError(null);
      await loadDoc();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not add task.");
    } finally {
      setAdding(false);
    }
  }

  async function deleteItem(itemId: string) {
    if (!doc) return;
    try {
      const r = await fetch(
        `/api/todo/${doc.id}/items/${itemId}`,
        withCsrf({ method: "DELETE" }),
      );
      if (!r.ok) throw new Error("Could not delete task.");
      setError(null);
      setDoc((prev) =>
        prev
          ? { ...prev, items: prev.items.filter((i) => i.id !== itemId) }
          : prev,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete task.");
    }
  }

  async function editItem(itemId: string, patch: TodoItemPatch) {
    if (!doc) return;
    const r = await fetch(
      `/api/todo/${doc.id}/items/${itemId}`,
      withCsrf({
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      }),
    );
    if (!r.ok) throw new Error("Could not edit task.");
    const updated: TodoItem = await r.json();
    setDoc((prev) =>
      prev
        ? {
            ...prev,
            items: prev.items.map((i) => {
              if (i.id !== itemId) return i;
              const merged: TodoItem = { ...i, updated_at: updated.updated_at };
              if (patch.text !== undefined) merged.text = updated.text;
              if (patch.due_at !== undefined) merged.due_at = updated.due_at;
              if (patch.remind_at !== undefined) merged.remind_at = updated.remind_at;
              return merged;
            }),
          }
        : prev,
    );
  }

  async function toggleDone(itemId: string, done: boolean) {
    if (!doc || pendingToggles.current.has(itemId)) return;
    pendingToggles.current.add(itemId);
    setDoc((prev) =>
      prev
        ? {
            ...prev,
            items: prev.items.map((i) =>
              i.id === itemId ? { ...i, done } : i,
            ),
          }
        : prev,
    );
    try {
      const r = await fetch(
        `/api/todo/${doc.id}/items/${itemId}`,
        withCsrf({
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ done }),
        }),
      );
      if (!r.ok) throw new Error("Could not update task.");
      setError(null);
    } catch (e) {
      setDoc((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((i) =>
                i.id === itemId ? { ...i, done: !done } : i,
              ),
            }
          : prev,
      );
      setError(e instanceof Error ? e.message : "Could not update task.");
    } finally {
      pendingToggles.current.delete(itemId);
    }
  }

  async function moveItem(itemId: string, direction: -1 | 1, sectionItems: TodoItem[]) {
    if (!doc) return;
    const docItems: TodoItem[] = Array.isArray(doc.items) ? doc.items : [];
    const sectionIdx = sectionItems.findIndex((i) => i.id === itemId);
    if (sectionIdx < 0) return;
    const newSectionIdx = sectionIdx + direction;
    if (newSectionIdx < 0 || newSectionIdx >= sectionItems.length) return;

    const itemA = sectionItems[sectionIdx]!;
    const itemB = sectionItems[newSectionIdx]!;
    const fullIdxA = docItems.findIndex((i) => i.id === itemA.id);
    const fullIdxB = docItems.findIndex((i) => i.id === itemB.id);
    if (fullIdxA < 0 || fullIdxB < 0) return;

    const newItems = [...docItems];
    [newItems[fullIdxA], newItems[fullIdxB]] = [newItems[fullIdxB]!, newItems[fullIdxA]!];
    const reordered = newItems.map((item, i) => ({
      ...item,
      position: i,
    }));

    setDoc((prev) => (prev ? { ...prev, items: reordered } : prev));

    try {
      const r = await fetch(
        `/api/todo/${doc.id}/items/reorder`,
        withCsrf({
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            items: reordered.map((i) => ({ id: i.id, position: i.position })),
          }),
        }),
      );
      if (!r.ok) throw new Error("Could not reorder tasks.");
      setError(null);
    } catch (e) {
      await loadDoc();
      setError(e instanceof Error ? e.message : "Could not reorder tasks.");
    }
  }

  return {
    doc, loading, error, setError, newText, setNewText, newDueAt, setNewDueAt,
    newRemindAt, setNewRemindAt, adding, pendingDelete, setPendingDelete,
    addItem, deleteItem, editItem, toggleDone, moveItem, loadDoc,
  };
}

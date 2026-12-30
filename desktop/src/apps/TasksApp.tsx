import { useState, useRef } from "react";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { useCompact, PillButton, Dialog } from "@/components/look";
import { RoutineDetail } from "./TasksApp.detail";
import { RoutineDialog } from "./TasksApp.dialog";
import { TasksAppList } from "./TasksApp.list";
import { useTasksData } from "./TasksApp.data";
import { presetResult } from "./TasksApp.preset";
import { localZone } from "./TasksApp.schedule";
import type { Task, Preset } from "./TasksApp.types";

export function TasksApp({ windowId: _windowId }: { windowId: string }) {
  const { tasks, presets, agents, loading, error, setLoading, fetchTasks, fetchAgents, agentsFailed } = useTasksData();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [query, setQuery] = useState("");

  const [showDialog, setShowDialog] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [formName, setFormName] = useState("");
  const [formAgent, setFormAgent] = useState("");
  const [formSchedule, setFormSchedule] = useState("");
  const [formCommand, setFormCommand] = useState("");
  const [formDesc, setFormDesc] = useState("");

  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const isMobile = useIsMobile();

  function resetForm() {
    setFormName("");
    setFormAgent("");
    setFormSchedule("");
    setFormCommand("");
    setFormDesc("");
    setEditingId(null);
    setFormError(null);
    setSubmitting(false);
    setShowDialog(false);
    setActionError(null);
  }

  function openEdit(task: Task) {
    setFormName(task.name);
    setFormAgent(task.agent_name ?? "");
    setFormSchedule(task.schedule);
    setFormCommand(task.command);
    setFormDesc(task.description);
    setEditingId(task.id);
    setFormError(null);
    void fetchAgents();
    setShowDialog(true);
    setActionError(null);
  }

  /** Adds the routines of a preset for one agent; returns why it could not. */
  async function applyPreset(preset: Preset, agentName: string): Promise<string | null> {
    try {
      const res = await fetch(`/api/tasks/presets/${preset.id}/apply`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ agent_name: agentName, timezone: localZone() }),
      });
      const answer = await res.json().catch(() => null);
      if (!res.ok) return answer?.error ? String(answer.error) : `Apply failed (${res.status})`;
      setActionNotice(presetResult(preset, answer));
    } catch (e) {
      return e instanceof Error ? e.message : "Network error";
    }
    resetForm();
    fetchTasks();
    return null;
  }

  async function handleSave() {
    if (!formName.trim() || !formSchedule.trim() || !formCommand.trim()) return;
    setSubmitting(true);
    setFormError(null);
    const body = {
      name: formName.trim(),
      schedule: formSchedule.trim(),
      command: formCommand.trim(),
      description: formDesc.trim(),
      agent_name: formAgent || null,
    };
    try {
      const res = editingId != null
        ? await fetch(`/api/tasks/${editingId}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify(body),
          })
        : await fetch("/api/tasks", {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            // the time typed is the one on this person's clock
            body: JSON.stringify({ ...body, timezone: localZone() }),
          });
      if (!res.ok) {
        let msg = `Save failed (${res.status})`;
        try {
          const err = await res.json();
          if (err?.error) msg = String(err.error);
        } catch { /* ignore */ }
        setFormError(msg);
        setSubmitting(false);
        return;
      }
      resetForm();
      fetchTasks();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : "Network error");
      setSubmitting(false);
    }
  }

  async function toggleEnabled(id: number) {
    try {
      const res = await fetch(`/api/tasks/${id}/toggle`, {
        method: "POST",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) {
        let msg = `Toggle failed (${res.status})`;
        try {
          const err = await res.json();
          if (err?.error) msg = String(err.error);
        } catch { /* ignore */ }
        setActionError(msg);
        return;
      }
      setActionError(null);
      fetchTasks();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Network error");
    }
  }

  async function handleDelete(id: number) {
    setDeleteBusy(true);
    try {
      const res = await fetch(`/api/tasks/${id}`, {
        method: "DELETE",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) {
        let msg = `Delete failed (${res.status})`;
        try {
          const err = await res.json();
          if (err?.error) msg = String(err.error);
        } catch { /* ignore */ }
        setActionError(msg);
        setDeleteBusy(false);
        return;
      }
      setDeleteId(null);
      setDeleteBusy(false);
      setSelectedId((open) => (open === id ? null : open));
      setActionError(null);
      fetchTasks();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Network error");
      setDeleteBusy(false);
    }
  }

  const q = query.trim().toLowerCase();
  const shown = q
    ? tasks.filter((t) => `${t.name} ${t.description} ${t.command} ${t.agent_name ?? ""}`.toLowerCase().includes(q))
    : tasks;

  const selected = tasks.find((t) => t.id === selectedId) ?? null;

  const listPane = (
    <TasksAppList
      tasks={tasks}
      shown={shown}
      query={query}
      onQueryChange={setQuery}
      loading={loading}
      error={error}
      actionError={actionError}
      actionNotice={actionNotice}
      setLoading={setLoading}
      fetchTasks={fetchTasks}
      compact={compact}
      isMobile={isMobile}
      selectedId={selectedId}
      onSelect={(id) => { setActionError(null); setActionNotice(null); setSelectedId(id); }}
      onToggle={toggleEnabled}
      onEdit={openEdit}
      onDelete={(id) => { setActionError(null); setDeleteId(id); }}
      onAdd={() => { setActionNotice(null); resetForm(); void fetchAgents(); setShowDialog(true); }}
    />
  );

  const detailPane = selected ? (
    <RoutineDetail
      task={selected}
      loading={loading}
      idle={!submitting && !deleteBusy}
      showName={!isMobile}
      actionError={actionError}
      onToggle={(id) => toggleEnabled(id)}
      onEdit={openEdit}
      onDelete={(id) => { setActionError(null); setDeleteId(id); }}
    />
  ) : (
    <div className="flex h-full flex-col items-center justify-center p-6 text-center">
      {loading ? <p className="text-sm text-shell-text/70">Loading routines...</p> : <p className="text-sm text-shell-text/70">Choose a routine.</p>}
    </div>
  );

  const deletingTask = tasks.find((t) => t.id === deleteId) ?? null;

  return (
    <div ref={root} className="relative flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {isMobile ? (
        <MobileSplitView
          list={listPane}
          detail={selected ? detailPane : null}
          selectedId={selected ? String(selected.id) : null}
          onBack={() => setSelectedId(null)}
          listTitle="Routines"
          detailTitle={selected?.name}
        />
      ) : (
        <div className="flex h-full w-full">
          <div className="shrink-0">{listPane}</div>
          <main className="flex min-h-0 min-w-0 flex-1 flex-col">{detailPane}</main>
        </div>
      )}

      <RoutineDialog
        open={showDialog}
        editingId={editingId}
        formName={formName}
        formAgent={formAgent}
        formSchedule={formSchedule}
        timezone={editingId != null ? tasks.find((t) => t.id === editingId)?.timezone ?? "" : localZone()}
        formCommand={formCommand}
        formDesc={formDesc}
        agents={agents}
        agentsFailed={agentsFailed}
        presets={presets}
        formError={formError}
        submitting={submitting}
        onChange={(field, value) => {
          if (field === "name") setFormName(value);
          else if (field === "agent") setFormAgent(value);
          else if (field === "schedule") setFormSchedule(value);
          else if (field === "command") setFormCommand(value);
          else if (field === "desc") setFormDesc(value);
        }}
        onSave={handleSave}
        onClose={resetForm}
        onApplyPreset={applyPreset}
      />

      {deleteId != null && deletingTask && (
        <Dialog
          title={`Delete "${deletingTask.name}"?`}
          onClose={() => { if (!deleteBusy) setDeleteId(null); }}
          busy={deleteBusy}
          label={`Delete "${deletingTask.name}"?`}
        >
          <p className="text-sm">It will not come due again. This cannot be undone.</p>
          {actionError && <div role="alert" className="text-xs text-shell-danger">{actionError}</div>}
          <div className="flex items-center justify-end gap-2">
            <PillButton onClick={() => setDeleteId(null)} disabled={deleteBusy}>Cancel</PillButton>
            <PillButton danger variant="primary" onClick={() => handleDelete(deleteId)} disabled={deleteBusy}>
              {deleteBusy ? "Deleting..." : "Delete"}
            </PillButton>
          </div>
        </Dialog>
      )}
    </div>
  );
}

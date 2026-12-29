import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import { RoundButton } from "@/components/look";
import { useFocusTrap } from "@/hooks/use-focus-trap";
import { createPortal } from "react-dom";
import styles from "./TaskModal.module.css";
import { Hero } from "./modal/Hero";
import { MetadataPane } from "./modal/MetadataPane";
import { SubTasks } from "./modal/SubTasks";
import { Relationships } from "./modal/Relationships";
import { Activity } from "./modal/Activity";
import { CheckBar } from "./CheckBar";
import { projectsApi } from "../../../lib/projects";
import type { Task } from "./types";
import { useIsMobile } from "../../../hooks/use-is-mobile";
import { MobileTaskModal } from "../mobile/MobileTaskModal";

export interface TaskModalProps {
  projectId: string;
  taskId: string | null;
  currentUserId: string;
  /** Goes up with every live task change, so that open details are read again. */
  liveRev?: number;
  onClose: () => void;
  onPrev?: () => void;
  onNext?: () => void;
}

export function TaskModal({ projectId, taskId, currentUserId, liveRev = 0, onClose, onPrev, onNext }: TaskModalProps) {
  const [allTasks, setAllTasks] = useState<Task[]>([]);
  const [task, setTask] = useState<Task | null>(null);
  const [commentsRev, setCommentsRev] = useState(0);
  const statusChangeInFlightRef = useRef(false);
  const readRef = useRef(0);

  // Only the newest read may change what is shown: one for another card, or an older one, comes too late.
  const read = async () => {
    const mine = ++readRef.current;
    const all = (await projectsApi.tasks.list(projectId)) as unknown as Task[];
    if (mine !== readRef.current) return;
    setAllTasks(all);
    setTask(all.find((t) => t.id === taskId) ?? null);
  };

  useEffect(() => {
    if (!taskId) { setTask(null); return; }
    void read();
    return () => { readRef.current += 1; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, taskId, liveRev]);

  useEffect(() => {
    if (!taskId) return;
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      const tag = el?.tagName;
      const editable = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el?.isContentEditable === true;
      if (e.key === "Escape") onClose();
      else if (!editable && e.key === "ArrowDown") onNext?.();
      else if (!editable && e.key === "ArrowUp") onPrev?.();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [taskId, onClose, onNext, onPrev]);

  const isMobile = useIsMobile();
  const frame = useRef<HTMLDivElement>(null);
  // holds the focus while open and gives it back to the card on close
  useFocusTrap(frame, !!taskId && !isMobile);

  const reload = async () => {
    setCommentsRev((n) => n + 1);   // a card that is sent back can bring a comment
    await read();
  };
  const checkKey = task ? `${projectId}/${task.id}/${task.to_check_at ?? ""}` : "";

  const onChangeStatus = async (newStatus: string) => {
    if (!task) return;
    if (statusChangeInFlightRef.current) return;
    statusChangeInFlightRef.current = true;
    try {
      if (newStatus === "claimed") await projectsApi.tasks.claim(projectId, task.id, currentUserId);
      else if (newStatus === "closed") await projectsApi.tasks.close(projectId, task.id, currentUserId);
      else if (newStatus === "open") await projectsApi.tasks.release(projectId, task.id, currentUserId);
      else return;
      await read();
    } catch (err) {
      console.error("Mobile status change failed", err);
      window.alert("Could not change the status. Please try again.");
    } finally {
      statusChangeInFlightRef.current = false;
    }
  };

  if (!taskId) return null;

  if (isMobile) {
    if (!task) {
      return createPortal(
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Loading task"
          className="fixed inset-0 z-50 flex flex-col bg-shell-bg text-shell-text"
        >
          <div className="flex justify-end p-3" style={{ paddingTop: "calc(env(safe-area-inset-top, 0px) + 0.5rem)" }}>
            <button
              type="button"
              aria-label="Close"
              onClick={onClose}
              className="size-11 rounded-full bg-shell-surface-active"
            >
              ✕
            </button>
          </div>
          <div className="flex flex-1 items-center justify-center">Loading…</div>
        </div>,
        document.body,
      );
    }
    return (
      <MobileTaskModal
        task={task}
        onClose={onClose}
        onPrev={() => onPrev?.()}
        onNext={() => onNext?.()}
        hasPrev={!!onPrev}
        hasNext={!!onNext}
        onChangeStatus={onChangeStatus}
        checkSlot={<CheckBar key={checkKey} projectId={projectId} task={task} onDone={reload} />}
        heroSlot={<Hero task={task} />}
        metadataSlot={
          <MetadataPane
            key={task.id}
            projectId={projectId}
            task={task}
            onUpdated={(t) => {
              setTask(t);
              setAllTasks(prev => prev.map(x => x.id === t.id ? t : x));
            }}
          />
        }
        subtasksSlot={<SubTasks all={allTasks} parentId={task.id} />}
        relationshipsSlot={<Relationships projectId={projectId} taskId={task.id} />}
        activitySlot={<Activity projectId={projectId} taskId={task.id} currentUserId={currentUserId} rev={commentsRev} />}
      />
    );
  }

  return createPortal(
    <div className={styles.scrim} role="dialog" aria-modal="true" aria-label={task?.title ?? "Task"}>
      <div className={styles.frame} ref={frame}>
        <header className={styles.bar}>
          <span className={styles.crumb}><b>{task?.id ?? taskId}</b></span>
          <span className={styles.grow} />
          {onPrev && <RoundButton icon={ChevronUp} label="Previous task" onClick={onPrev} />}
          {onNext && <RoundButton icon={ChevronDown} label="Next task" onClick={onNext} />}
          <RoundButton icon={X} label="Close" onClick={onClose} />
        </header>
        {task && <Hero task={task} />}
        <div className={styles.body}>
          {task ? (
            <div className={styles.layout}>
              <main className={styles.main}>
                <h1 className={styles.title}>{task.title}</h1>
                {task.status_note && <p className={styles.statusLine} data-testid="status-line">{task.status_note}</p>}
                <CheckBar key={checkKey} projectId={projectId} task={task} onDone={reload} />
                {task.body && <p className={styles.bodyText}>{task.body}</p>}
                <SubTasks all={allTasks} parentId={task.id} />
                <Relationships projectId={projectId} taskId={task.id} />
                <Activity projectId={projectId} taskId={task.id} currentUserId={currentUserId} rev={commentsRev} />
              </main>
              <MetadataPane
                key={task.id}
                projectId={projectId}
                task={task}
                onUpdated={(t) => {
                  setTask(t);
                  setAllTasks(prev => prev.map(x => x.id === t.id ? t : x));
                }}
              />
            </div>
          ) : <p className={styles.loading}>Loading…</p>}
        </div>
      </div>
    </div>,
    document.body,
  );
}

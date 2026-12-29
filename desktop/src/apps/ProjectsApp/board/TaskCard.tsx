import type { DragEvent, KeyboardEvent } from "react";
import { Avatar, useMenu } from "@/components/look";
import { avatarColor, hueVar } from "@/components/look/tone";
import styles from "./TaskCard.module.css";
import { TaskCardCover, inferCoverKind } from "./TaskCardCover";
import type { Task } from "./types";

export interface CardMove { label: string; run: () => void }

export interface TaskCardProps {
  task: Task;
  onOpen: (id: string) => void;
  moves?: CardMove[];
  holderName?: string | null;
  person?: boolean;
  selected?: boolean;
  justClaimed?: boolean;
  draggable?: boolean;
  elementName?: string | null;
  onDragStart?: (e: DragEvent<HTMLDivElement>, t: Task) => void;
  isLead?: boolean;
  onUnquarantine?: (id: string) => void;
}

const PRIORITY = ["Urgent", "High"];

export function TaskCard({ task, onOpen, moves = [], holderName, person, selected, justClaimed, draggable, elementName, onDragStart, isLead, onUnquarantine }: TaskCardProps) {
  const cover = inferCoverKind(task);
  const menu = useMenu(() => [
    { label: "Open", action: () => onOpen(task.id) },
    ...moves.map((m) => ({ label: m.label, action: m.run })),
    ...(isLead && onUnquarantine ? [{ label: "Release from quarantine", action: () => onUnquarantine(task.id) }] : []),
    ...(navigator.clipboard ? [{ label: "Copy card number", action: () => void navigator.clipboard.writeText(task.id) }] : []),
  ]);
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onOpen(task.id);
    } else if ((e.key === "m" || e.key === "M") && moves.length > 0) {
      e.preventDefault();
      const box = e.currentTarget.getBoundingClientRect();
      e.currentTarget.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: box.left + 16, clientY: box.top + 16 }));
    }
  };
  const quarantined = task.status === "quarantined";
  const labels = task.labels.filter((l) => !l.startsWith("cover:"));
  return (
    <>
      <div
        {...menu.bind}
        data-testid="task-card"
        data-task-id={task.id}
        role="button"
        tabIndex={0}
        aria-current={selected ? "true" : undefined}
        className={`${styles.card} ${selected ? styles.selected : ""} ${justClaimed ? styles.justClaimed : ""}`}
        onClick={(e) => { menu.bind.onClickCapture(e); if (!e.defaultPrevented) onOpen(task.id); }}
        onKeyDown={onKeyDown}
        draggable={draggable}
        onDragStart={(e) => onDragStart?.(e, task)}
        aria-label={task.title}
        aria-describedby={task.status_note ? `${task.id}-status-line` : undefined}
      >
        <TaskCardCover kind={cover} />
        <div className={styles.title}>{task.title}</div>
        {task.status_note && <div id={`${task.id}-status-line`} className={styles.note} data-testid="status-line">{task.status_note}</div>}
        {quarantined && (
          <div className={styles.quarantine} role="status" aria-label={`Quarantined: ${task.strike_count ?? 0} strikes`}>
            <span>{task.strike_count ?? 0} strikes{task.latest_strike?.step && `, ${task.latest_strike.step}`}</span>
            {isLead && onUnquarantine && (
              <button
                type="button"
                className={styles.release}
                onClick={(e) => { e.stopPropagation(); onUnquarantine(task.id); }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") { e.stopPropagation(); e.preventDefault(); onUnquarantine(task.id); }
                }}
                aria-label={`Unquarantine task ${task.id}`}
              >
                Unquarantine
              </button>
            )}
          </div>
        )}
        <div className={styles.foot}>
          {PRIORITY[task.priority] && <span className={styles.priority}>{PRIORITY[task.priority]}</span>}
          {elementName && <span className={styles.tag}>{elementName}</span>}
          {labels.map((l) => (
            <span key={l} className={styles.tag}>
              <span aria-hidden="true" className={styles.dot} style={{ backgroundColor: hueVar(avatarColor(l)) }} />
              {l}
            </span>
          ))}
          <span className={styles.grow} />
          {task.claimed_by && (
            <span title={holderName ?? task.claimed_by}>
              <Avatar id={task.claimed_by} person={person} size={32} className={styles.holder} />
              <span className="sr-only">Held by {holderName ?? task.claimed_by}</span>
            </span>
          )}
        </div>
      </div>
      {menu.node}
    </>
  );
}

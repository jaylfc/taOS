import type { ReactNode } from "react";
import styles from "./BoardColumn.module.css";
import { COLUMN_NAME, type ColStatus } from "./columns";

export interface BoardColumnProps {
  status: ColStatus;
  count: number;
  showAllClosed?: boolean;
  onShowAllClosed?: () => void;
  onDropTask?: (taskId: string) => void;
  children: ReactNode;
}

export function BoardColumn(p: BoardColumnProps) {
  const onDropTask = p.onDropTask;
  return (
    <section
      role="region"
      aria-label={COLUMN_NAME[p.status]}
      className={styles.col}
      onDragOver={onDropTask ? (e) => { e.preventDefault(); } : undefined}
      onDrop={onDropTask ? (e) => {
        e.preventDefault();
        const id = e.dataTransfer.getData("text/plain");
        if (id) onDropTask(id);
      } : undefined}
    >
      <header className={styles.head}>
        <span className={styles.name}>{COLUMN_NAME[p.status]}</span>
        <span className={styles.count}>{p.count}</span>
      </header>
      <div className={styles.body}>{p.children}</div>
      {p.status === "closed" && p.onShowAllClosed && (
        <button type="button" className={styles.showMore} onClick={p.onShowAllClosed}>
          {p.showAllClosed ? "Show recent only" : "Show all closed"}
        </button>
      )}
    </section>
  );
}

import type { DragEvent, ReactNode } from "react";
import { Avatar } from "@/components/look";
import styles from "./BoardLane.module.css";
import type { LaneHeader } from "./types";
import type { ColStatus } from "./columns";

export interface BoardLaneProps {
  header: LaneHeader;
  cells: Record<ColStatus, ReactNode>;
  columns?: ColStatus[];
  onDropTask: (taskId: string, status: ColStatus, laneKey: string) => void;
}

const ALL: ColStatus[] = ["ready", "claimed", "check", "closed", "quarantined", "parked"];

export function BoardLane({ header, cells, columns = ALL, onDropTask }: BoardLaneProps) {
  const onCellDrop = (status: ColStatus) => (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    const id = e.dataTransfer.getData("text/plain");
    if (id) onDropTask(id, status, header.key);
  };
  const dragOver = (e: DragEvent<HTMLDivElement>) => e.preventDefault();
  return (
    <div className={styles.row} style={{ gridTemplateColumns: `180px repeat(${columns.length}, minmax(200px, 1fr))` }}>
      <div className={styles.head}>
        {header.kind === "assignee" && header.key !== "__unassigned__" && <Avatar id={header.key} size={32} />}
        <div>
          <div className={styles.name}>{header.title}</div>
          {header.subtitle && <div className={styles.sub}>{header.subtitle}</div>}
        </div>
      </div>
      {columns.map((col) => {
        const drop = col !== "quarantined" && col !== "parked";
        return (
          <div key={col} data-testid={`lane-cell-${col}`} className={styles.cell}
            onDragOver={drop ? dragOver : undefined} onDrop={drop ? onCellDrop(col) : undefined}>
            {cells[col]}
          </div>
        );
      })}
    </div>
  );
}

import { dndAction } from "./boardDnd";
import { checkApi } from "./checkApi";
import { COLUMN_NAME, type ColStatus } from "./columns";
import type { GroupBy, Task, ViewMode } from "./types";
import { projectsApi } from "../../../lib/projects";
import type { ProjectTask } from "../../../lib/projects";

export function useBoardMoves({ projectId, currentUserId, tasks, refresh, viewMode, groupBy, announce, fail }: {
  projectId: string;
  currentUserId: string;
  tasks: Task[];
  refresh: () => void;
  viewMode: ViewMode;
  groupBy: GroupBy;
  announce: (text: string) => void;
  fail: (text: string) => void;
}) {
  const dispatchDnd = async (taskId: string, columnStatus: ColStatus, laneKey?: string) => {
    if (columnStatus === "quarantined" || columnStatus === "parked") return;
    const task = tasks.find(t => t.id === taskId);
    if (!task) return;
    const result = dndAction({
      task,
      target: { columnStatus, laneKey, groupBy: viewMode === "lanes" ? groupBy : undefined },
      viewMode,
      currentUserId,
    });
    if ("blocked" in result) {
      fail(result.blocked);
      return;
    }
    fail("");
    for (const c of result.calls) {
      try {
        switch (c.kind) {
          case "claim": await projectsApi.tasks.claim(projectId, c.taskId, c.claimerId); break;
          case "release": await projectsApi.tasks.release(projectId, c.taskId, c.releaserId); break;
          case "close": await projectsApi.tasks.close(projectId, c.taskId, c.closedBy); break;
          case "to_check": await checkApi.mark(projectId, c.taskId); break;
          case "send_back": await checkApi.sendBack(projectId, c.taskId); break;
          case "update": await projectsApi.tasks.update(projectId, c.taskId, c.patch as Partial<ProjectTask>); break;
        }
      } catch (err) {
        console.error("DnD call failed", err);
        // part of a move may have been saved: only the server knows the true state,
        // and the reload asked for here may fail too
        fail(`Could not move "${task.title}". Part of the move may have been saved.`);
        refresh();
        return;
      }
    }
    // the live stream may be down: do not wait for its event
    refresh();
    announce(`Moved ${task.title} to ${COLUMN_NAME[columnStatus]}`);
  };

  return dispatchDnd;
}

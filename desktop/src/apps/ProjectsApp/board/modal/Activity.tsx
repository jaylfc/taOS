import { useEffect, useState } from "react";
import { projectsApi } from "../../../../lib/projects";
import type { ProjectComment } from "../../../../lib/projects";

export interface ActivityProps {
  projectId: string;
  taskId: string;
  currentUserId: string;
  /** Goes up when a comment may have come from elsewhere in the card. */
  rev?: number;
}

export function Activity({ projectId, taskId, currentUserId, rev = 0 }: ActivityProps) {
  const [comments, setComments] = useState<ProjectComment[]>([]);
  const [draft, setDraft] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const items = await projectsApi.tasks.listComments(projectId, taskId);
        if (!cancelled) setComments(items);
      } catch (err) {
        console.error("loading comments failed", err);
      }
    })();
    return () => { cancelled = true; };
  }, [projectId, taskId, rev]);

  const submit = async () => {
    const body = draft.trim();
    if (!body || !currentUserId) return;
    setFailed(false);
    try {
      const c = await projectsApi.tasks.addComment(projectId, taskId, { body, author_id: currentUserId });
      setComments(prev => [...prev, c]);
      setDraft("");
    } catch (err) {
      console.error("comment failed", err);
      setFailed(true);
    }
  };

  return (
    <section className="board-section">
      <h3>Activity</h3>
      <ul>
        {comments.map(c => (
          <li key={c.id}><b>{c.author_id}</b>: {c.body}</li>
        ))}
      </ul>
      {failed && <p role="alert">Could not send. Your text is still here.</p>}
      <form onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Comment…"
          aria-label="Comment composer"
        />
        <button type="submit" disabled={!currentUserId || !draft.trim()}>Send</button>
      </form>
    </section>
  );
}

import { useEffect, useState } from "react";
import { type Agent } from "./types";
import { agentState, neverSetUp } from "./agent-state";
import { DANGER_TEXT, QUIET_TEXT } from "./look";

/** What is wrong with an agent that is in error, or what one being set up is waiting for. */
export function AgentTrouble({ agent }: { agent: Agent }) {
  const state = agentState(agent);
  // null until asked; "" when the controller has no reason to give.
  const [reason, setReason] = useState<string | null>(null);
  useEffect(() => {
    if (state !== "error") return;
    let current = true;
    setReason(null);
    fetch(`/api/agents/${encodeURIComponent(agent.name)}/deploy-status`, { headers: { Accept: "application/json" } })
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => current && setReason(typeof body?.error === "string" ? body.error : ""))
      .catch(() => current && setReason(""));
    return () => {
      current = false;
    };
  }, [agent.name, state]);

  if (state === "deploying") {
    return (
      <p className={`m-0 text-sm ${QUIET_TEXT}`}>
        This agent is still being set up. Start and Restart come once that is done.
      </p>
    );
  }
  if (state !== "error" || reason === null) return null;
  return (
    <p className="m-0 text-sm" role="status">
      <span className={`font-semibold ${DANGER_TEXT}`}>
        {reason ? `What went wrong: ${reason}` : "The controller gave no reason for the error."}
      </span>{" "}
      <span className={QUIET_TEXT}>
        {neverSetUp(agent)
          ? "The set-up did not finish, so there is nothing to start. Archive the agent and deploy it again."
          : "Start or Restart tries again."}
      </span>
    </p>
  );
}

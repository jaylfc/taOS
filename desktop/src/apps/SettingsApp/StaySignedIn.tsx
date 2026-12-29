import { useState } from "react";
import { Toggle } from "@/components/look";
import { Group, Loading, Problem, Row } from "./parts";
import { isObject, send, useRead } from "./use-read";

const URL = "/api/preferences/auto-login";

export function StaySignedIn() {
  // an empty answer means it was never set: it is then on
  const { data, failed, busy, reload, set } = useRead(URL, (b) =>
    isObject(b) ? { on: typeof b.value === "boolean" ? b.value : true } : null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const change = async (on: boolean) => {
    setSaving(true);
    setError(null);
    const problem = await send(URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ value: on }) });
    if (problem) setError(problem);
    else set({ on });
    setSaving(false);
  };

  return (
    <>
      {failed && <Problem role="status" onRetry={reload}>Could not read this setting: stay signed in.</Problem>}
      {!data && busy && <Loading />}
      {error && <Problem>{error}</Problem>}
      {data && (
        <Group label="Stay signed in">
          <Row title="Stay signed in" setting="users.stay" htmlFor="acct-autologin" hint="The sign-in page starts with “Stay signed in” ticked.">
            <Toggle id="acct-autologin" label="Stay signed in by default" checked={data.on} disabled={saving} onChange={(on) => void change(on)} />
          </Row>
        </Group>
      )}
    </>
  );
}

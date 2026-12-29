import { useState } from "react";
import { Toggle } from "@/components/look";
import { Row } from "./parts";

/** Fewer animations. On Appearance, as in the native app, and on Accessibility. */
export function ReduceMotionRow({ setting }: { setting: string }) {
  const [on, setOn] = useState(() => localStorage.getItem("taos-reduce-motion") === "true");
  const change = (next: boolean) => {
    setOn(next);
    localStorage.setItem("taos-reduce-motion", String(next));
    document.documentElement.classList.toggle("reduce-motion", next);
  };
  return (
    <Row title="Reduce motion" hint="Fewer animations" setting={setting} htmlFor="reduce-motion">
      <Toggle id="reduce-motion" label="Reduce motion" checked={on} onChange={change} />
    </Row>
  );
}

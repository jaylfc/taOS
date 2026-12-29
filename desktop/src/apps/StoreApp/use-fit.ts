import { useEffect, useState } from "react";
import type { CatalogApp, InstallTarget } from "./types";
import { resolveModel, type ResolveResponse } from "./resolver-types";
import { compatVisuals } from "./compat-visuals";
import { useStore } from "./store-context";
import { fitOf } from "./words";

/** The line about how an app runs on the machine picked. For a model the
 *  resolver decides (it also weighs memory and disk); the hardware tier alone
 *  never says a model runs well. */
export function useFit(app: CatalogApp, picked: InstallTarget | undefined, variant: string): ReturnType<typeof fitOf> {
  const { compatMap } = useStore();
  const [asked, setAsked] = useState<{ key: string; answer: ResolveResponse } | null>(null);
  const model = app.type === "model";
  const machine = picked && picked.name !== "local" ? picked.name : undefined;
  // the list's own answers are for the controller and the automatic version
  const ask = model && (machine !== undefined || variant !== "auto");
  const key = `${app.id}|${machine ?? ""}|${variant}`;

  useEffect(() => {
    if (!ask) return;
    let cancelled = false;
    resolveModel(app.id, variant, { targetRemote: machine })
      .then((answer) => { if (!cancelled) setAsked({ key, answer }); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [ask, key]); // eslint-disable-line react-hooks/exhaustive-deps -- key holds the rest

  const where = machine ? picked!.friendly_name ?? picked!.label : "your controller";
  const tier = fitOf(app, picked?.tier_id, where);
  if (!model) return tier;
  const answer = ask ? (asked?.key === key ? asked.answer : undefined) : compatMap.get(app.id);
  const said = compatVisuals(answer).tooltip;
  if (!answer || !said) return tier?.tone === "no" ? tier : null;
  if (answer.compat === "red") return { tone: "no", text: said };
  if (answer.compat === "amber") return { tone: "slow", text: said };
  const later = answer.result === "ok" && answer.action === "install_chain";
  return { tone: "good", text: later ? said : `Runs well on ${where}` };
}

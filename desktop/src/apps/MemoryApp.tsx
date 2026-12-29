import { useEffect, useRef, useState } from "react";
import { useCompact } from "@/components/look";
import { PillButton } from "@/components/look";
import { cn } from "@/lib/utils";
import { AgentsPage } from "./memory/AgentsPage";
import { HowPage } from "./memory/HowPage";
import { OverviewPage } from "./memory/OverviewPage";
import { MUTED, Skeletons } from "./memory/parts";
import { SessionsPage } from "./memory/SessionsPage";
import { SettingsPage } from "./memory/SettingsPage";
import { SideNav, useSections } from "./memory/SideNav";
import { openSorting } from "./memory/sort-store";
import type { Page } from "./memory/types";
import { useAgents } from "./memory/use-agents";
import { useMemoryData } from "./memory/use-memory-data";
import { useSessions } from "./memory/use-sessions";
import { useSettings } from "./memory/use-settings";
import { useWho } from "./memory/use-who";

const PAGES: Page[] = ["overview", "sessions", "how", "agents", "settings"];

/** Everything one person sees. It is thrown away when another signs in. */
function Memory({ admin: isAdmin, compact, start }: { admin: boolean; compact: boolean; start?: Page }) {
  // a request turned away means this account may not: read only from then on
  const [refused, setRefused] = useState(false);
  const admin = isAdmin && !refused;
  const onRefused = () => setRefused(true);
  const [chosen, setChosen] = useState<Page>(start ?? "overview");
  // on a phone the list comes first, unless a page was asked for
  const [opened, setOpened] = useState(start !== undefined);
  const data = useMemoryData(admin, onRefused);
  const sections = useSections(data, admin);
  const page = sections.some((s) => s.page === chosen) ? chosen : "overview";
  const showing = !compact || opened;
  const sessions = useSessions(showing && page === "sessions");
  const agents = useAgents(showing && page === "agents", admin, onRefused);
  const settings = useSettings(showing && page === "settings", admin, data, onRefused);

  const root = useRef<HTMLDivElement>(null);
  const cameFrom = useRef<Page | null>(null);
  const go = (next: Page) => {
    setChosen(next);
    setOpened(true);
  };
  const back = () => {
    cameFrom.current = page;
    setOpened(false);
  };
  // going back puts the focus on the row that was left
  useEffect(() => {
    if (opened || !cameFrom.current) return;
    root.current?.querySelector<HTMLElement>(`[data-section="${cameFrom.current}"]`)?.focus();
    cameFrom.current = null;
  }, [opened]);

  const onBack = compact ? back : undefined;
  return (
    <div ref={root} className="flex min-h-0 flex-1" onKeyDown={(e) => {
      if (e.key !== "Escape" || e.defaultPrevented || !compact || !opened) return;
      e.preventDefault();
      back();
    }}>
      {(!compact || !opened) && (
        <SideNav sections={sections} page={compact ? null : page} onChoose={go} onRefresh={data.refresh} />
      )}
      {showing && (
        page === "overview" ? (
          <OverviewPage data={data} admin={admin} onPage={go} onBack={onBack}
            onAgent={(name) => { agents.choose(name); go("agents"); }} />
        ) : page === "sessions" ? (
          <SessionsPage sessions={sessions} agents={data.agents.data ?? []} compact={compact} onBack={onBack} />
        ) : page === "how" ? (
          <HowPage admin={admin} onBack={onBack} />
        ) : page === "agents" ? (
          <AgentsPage state={agents} agents={data.agents} admin={admin} compact={compact} onBack={onBack} />
        ) : (
          <SettingsPage state={settings} data={data} admin={admin} onBack={onBack} />
        )
      )}
    </div>
  );
}

export function MemoryApp({ windowId: _windowId, page }: { windowId: string; page?: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const { who, retry } = useWho();
  const owner = who.state === "in" ? who.id : null;
  useEffect(() => {
    if (owner !== null) openSorting(owner);
  }, [owner]);

  return (
    <div ref={root} className="flex h-full min-h-0 flex-col bg-shell-bg text-shell-text">
      {who.state === "in" ? (
        <Memory key={who.id} admin={who.admin} compact={compact} start={PAGES.find((p) => p === page)} />
      ) : who.state === "asking" ? (
        <div className="mx-auto w-full max-w-xl p-6"><Skeletons label="Opening Memory" rows={4} /></div>
      ) : (
        <div role="alert" className="flex flex-col items-center gap-3 px-4 py-16 text-center">
          <h1 className="m-0 text-lg font-semibold">
            {who.state === "out" ? "Sign in to see Memory" : "Your account could not be checked"}
          </h1>
          <p className={cn("m-0 text-sm", MUTED)}>
            {who.state === "out" ? "Memory shows only to who is signed in." : "Memory stays closed until it can be."}
          </p>
          <PillButton variant="primary" onClick={retry}>Try again</PillButton>
        </div>
      )}
    </div>
  );
}

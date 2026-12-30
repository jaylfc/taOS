import { useState } from "react";
import { ChevronRight, Folder, HardDrive, Share2, Bot, Recycle, FolderPlus } from "lucide-react";
import { SearchField, SideItem, SideList } from "@/components/look";
import { Button } from "@/components/ui";
import { resolveAgentEmoji } from "@/lib/agent-emoji";
import { AGENT_LOCATION_PREFIX, getBuiltInLocationIcon, builtinLocationKey, formatSize } from "./files-utils";
import type { BuiltInLocation, SharedFolder, AgentSummary, WorkspaceStats } from "./files-utils";

export function FilesSidebar(props: {
  isMobile: boolean;
  location: string;
  currentPath: string;
  builtInLocations: BuiltInLocation[];
  sharedFolders: SharedFolder[];
  sharedExpanded: boolean;
  setSharedExpanded: (v: boolean) => void;
  agents: AgentSummary[] | null;
  agentsExpanded: boolean;
  setAgentsExpanded: (v: boolean) => void;
  stats: WorkspaceStats | null;
  isWritable: boolean;
  onSelectLocation: (loc: string) => void;
  onOpenRecycle: () => void;
  onNewFolder: () => void;
}) {
  const { isMobile, location, builtInLocations, sharedFolders, sharedExpanded, setSharedExpanded, agents, agentsExpanded, setAgentsExpanded, stats, isWritable, onSelectLocation, onOpenRecycle, onNewFolder } = props;
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const match = (s: string) => !q || s.toLowerCase().includes(q);
  const shownBuiltIns = builtInLocations.filter((l) => match(l.label));
  const shownShared = sharedFolders.filter((s) => match(s.name) || match(s.description ?? ""));
  const shownAgents = (agents ?? []).filter((a) => match(a.display_name || a.name) || match(a.name));

  const rowClass = "w-full flex items-center justify-between px-4 min-h-11 py-3 text-sm text-shell-text active:bg-shell-surface-hover transition-colors";

  const mobileList = (
    <div className="flex h-full flex-col bg-shell-bg-deep">
      <div className="px-4 pt-4 pb-2 flex items-center gap-2">
        <h2 className="m-0 min-w-0 flex-1 truncate text-[30px] font-bold leading-[38px] tracking-tight text-shell-text">Files</h2>
        {isWritable && (
          <button type="button" onClick={onNewFolder} aria-label="New folder" className="flex size-11 shrink-0 items-center justify-center rounded-full bg-shell-surface text-shell-text hover:bg-shell-surface-hover">
            <FolderPlus size={18} aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="px-4 pb-3">
        <SearchField value={query} onChange={setQuery} label="Search files" placeholder="Search" />
      </div>
      <div className="flex-1 overflow-y-auto px-4 pb-4 space-y-3">
        <div className="bg-shell-surface rounded-2xl overflow-hidden">
          <button onClick={() => onSelectLocation("workspace")} className={rowClass} aria-label="My Files">
            <span className="flex items-center gap-3"><HardDrive size={16} className="text-accent" aria-hidden="true" /><span>My Files</span></span>
            <ChevronRight size={16} className="text-shell-text-tertiary" aria-hidden="true" />
          </button>
        </div>

        {shownBuiltIns.length > 0 && (
          <div className="bg-shell-surface rounded-2xl overflow-hidden divide-y divide-shell-border">
            {shownBuiltIns.map((loc) => {
              const locKey = builtinLocationKey(loc.id);
              const Icon = getBuiltInLocationIcon(loc.id);
              return (
                <button key={loc.id} onClick={() => onSelectLocation(locKey)} className={rowClass} aria-label={loc.label}>
                  <span className="flex items-center gap-3 min-w-0"><Icon size={16} className="text-accent shrink-0" aria-hidden="true" /><span className="truncate">{loc.label}</span></span>
                  <ChevronRight size={16} className="text-shell-text-tertiary shrink-0" aria-hidden="true" />
                </button>
              );
            })}
          </div>
        )}

        {shownShared.length > 0 && (
          <div>
            <div className="px-1 pb-1 text-xs font-semibold text-shell-text-tertiary uppercase tracking-wider">Shared Folders</div>
            <div className="bg-shell-surface rounded-2xl overflow-hidden divide-y divide-shell-border">
              {shownShared.map((sf) => (
                <button key={sf.id} onClick={() => onSelectLocation(sf.name)} className={rowClass} aria-label={`Shared folder: ${sf.name}`} title={sf.description}>
                  <span className="flex items-center gap-3 min-w-0"><Folder size={16} className="text-accent shrink-0" aria-hidden="true" /><span className="truncate">{sf.name}</span></span>
                  <ChevronRight size={16} className="text-shell-text-tertiary shrink-0" aria-hidden="true" />
                </button>
              ))}
            </div>
          </div>
        )}

        {agents === null ? (
          <div className="h-10 rounded-2xl bg-shell-surface animate-pulse" aria-hidden="true" />
        ) : shownAgents.length > 0 ? (
          <div>
            <div className="px-1 pb-1 text-xs font-semibold text-shell-text-tertiary uppercase tracking-wider">Agents</div>
            <div className="bg-shell-surface rounded-2xl overflow-hidden divide-y divide-shell-border">
              {shownAgents.map((a) => {
                const locKey = `${AGENT_LOCATION_PREFIX}${a.name}`;
                const label = a.display_name || a.name;
                return (
                  <button key={a.name} onClick={() => onSelectLocation(locKey)} className={rowClass} aria-label={`Agent workspace: ${label}`}>
                    <span className="flex items-center gap-3 min-w-0"><span className="text-base leading-none shrink-0" aria-hidden="true">{resolveAgentEmoji(a.emoji, a.framework)}</span><span className="truncate">{label}</span></span>
                    <ChevronRight size={16} className="text-shell-text-tertiary shrink-0" aria-hidden="true" />
                  </button>
                );
              })}
            </div>
          </div>
        ) : null}

        <div className="bg-shell-surface rounded-2xl overflow-hidden">
          <button onClick={onOpenRecycle} className={`${rowClass} ${location === "recycle" ? "bg-shell-surface-active" : ""}`} aria-label="Recycle Bin">
            <span className="flex items-center gap-3"><Recycle size={16} className="text-shell-text-secondary" aria-hidden="true" /><span>Recycle Bin</span></span>
            <ChevronRight size={16} className="text-shell-text-tertiary" aria-hidden="true" />
          </button>
        </div>

        {stats && isWritable && (
          <div className="px-1 pt-1 text-xs text-shell-text-tertiary space-y-1">
            <div>{stats.total_files} files</div>
            <div>{formatSize(stats.total_size)} used</div>
          </div>
        )}
      </div>
    </div>
  );

  if (isMobile) return mobileList;

  return (
    <SideList
      title="Files"
      query={query}
      onQueryChange={setQuery}
      searchLabel="Search files"
      searchPlaceholder="Search"
    >
      <SideItem icon={HardDrive} label="My Files" selected={location === "workspace"} onClick={() => onSelectLocation("workspace")} />
      {shownBuiltIns.map((loc) => {
        const locKey = builtinLocationKey(loc.id);
        return <SideItem key={loc.id} icon={getBuiltInLocationIcon(loc.id)} label={loc.label} selected={location === locKey} onClick={() => onSelectLocation(locKey)} />;
      })}

      {sharedFolders.length > 0 && (
        <>
          <Button variant="ghost" onClick={() => setSharedExpanded(!sharedExpanded)} className="mt-1 w-full justify-start px-2.5 h-9" aria-label="Toggle shared folders">
            <Share2 size={16} aria-hidden="true" />
            <span className="flex-1 truncate text-left">Shared Folders</span>
            <ChevronRight size={14} className={`transition-transform ${sharedExpanded ? "rotate-90" : ""}`} aria-hidden="true" />
          </Button>
          {sharedExpanded && (
            <div className="ml-2">
                            {shownShared.length === 0 && <div className="px-3 py-2 text-xs text-shell-text-tertiary">No shared folders</div>}
              {shownShared.map((sf) => (
                <button
                  key={sf.id}
                  type="button"
                  aria-label={`Shared folder: ${sf.name}`}
                  aria-current={location === sf.name ? "page" : undefined}
                  onClick={() => onSelectLocation(sf.name)}
                  className={`flex h-9 w-full shrink-0 items-center gap-[11px] rounded-xl px-2.5 text-left text-sm text-shell-text max-md:h-11 ${location === sf.name ? "bg-accent-soft font-semibold" : "font-medium hover:bg-shell-surface-hover"}`}
                >
                  <Folder aria-hidden="true" size={19} strokeWidth={1.8} className={`shrink-0 ${location === sf.name ? "text-accent-strong" : "text-shell-text/70"}`} />
                  <span className="min-w-0 flex-1 truncate">{sf.name}</span>
                </button>
              ))}
            </div>
          )}
        </>
      )}

      {agents === null ? (
        <div className="mx-1 mt-1 h-8 rounded-md bg-shell-surface animate-pulse" aria-hidden="true" />
      ) : agents.length > 0 ? (
        <>
          <Button variant="ghost" onClick={() => setAgentsExpanded(!agentsExpanded)} className="mt-1 w-full justify-start px-2.5 h-9" aria-label="Toggle agents">
            <Bot size={16} aria-hidden="true" />
            <span className="flex-1 truncate text-left">Agents</span>
            <ChevronRight size={14} className={`transition-transform ${agentsExpanded ? "rotate-90" : ""}`} aria-hidden="true" />
          </Button>
          {agentsExpanded && (
            <div className="ml-2">
              {shownAgents.map((a) => {
                const locKey = `${AGENT_LOCATION_PREFIX}${a.name}`;
                const label = a.display_name || a.name;
                return <SideItem key={a.name} icon={Bot} label={label} selected={location === locKey} onClick={() => onSelectLocation(locKey)} />;
              })}
            </div>
          )}
        </>
      ) : null}

      <div className="mt-auto pt-2">
        <SideItem icon={Recycle} label="Recycle Bin" selected={location === "recycle"} onClick={onOpenRecycle} />
        {stats && isWritable && (
          <div className="px-3 py-3 text-xs text-shell-text-tertiary space-y-1">
            <div>{stats.total_files} files</div>
            <div>{formatSize(stats.total_size)} used</div>
          </div>
        )}
      </div>
    </SideList>
  );
}

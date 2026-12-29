import { Copy } from "lucide-react";
import { useShortcuts } from "@/hooks/use-shortcut-registry";
import { copyText } from "@/lib/clipboard";
import { Group, Nothing, Row, Spot } from "./parts";

const SCOPES: Record<string, string> = { system: "Everywhere", app: "In an app", overlay: "In a panel over the desktop" };

export function KeyboardShortcutsSection() {
  const { getAll, keyboardLockActive } = useShortcuts();
  const shortcuts = getAll();
  return (
    <section aria-label="Keyboard shortcuts">
      <Spot id="shortcuts.list">
        <Group title="All shortcuts">
          {shortcuts.length === 0 && <Nothing>No shortcuts registered.</Nothing>}
          {shortcuts.map((s) => (
            <Row key={s.id} title={s.label} hint={SCOPES[s.scope] ?? s.scope}
              menu={() => [{ label: "Copy shortcut", icon: <Copy size={14} />, action: () => void copyText(s.combo) }]}>
              <kbd className="rounded-lg bg-shell-surface-active px-2.5 py-1 font-mono text-xs text-shell-text">{s.combo}</kbd>
            </Row>
          ))}
        </Group>
      </Spot>
      <Group label="Keyboard lock">
        <Row title="Keyboard lock" setting="shortcuts.lock" hint="taOS gets every key only in fullscreen, in Chrome or Edge.">
          <span className={`text-sm font-medium ${keyboardLockActive ? "text-shell-ok" : "text-shell-text/70"}`}>{keyboardLockActive ? "Active" : "Inactive"}</span>
        </Row>
      </Group>
    </section>
  );
}

// Harness app for the window frame (tsk-ujycpe). Mounts the REAL Window
// component (real react-rnd drag, real frame, real Glass) over a wallpaper,
// with two lightweight apps registered into the app registry so the real
// WindowContent resolves them. Driven by Playwright for the frame tests and the
// delivery pictures. Not shipped in the app bundle.
import { useEffect } from "react";
import { apps } from "@/registry/app-registry";
import { useProcessStore } from "@/stores/process-store";
import { useLookStore } from "@/stores/look-store";
import { Window } from "@/components/Window";

// Register two lightweight apps before any window opens. The real Window and
// WindowContent read these through getApp, so the frame, drag and buttons are
// the shipped ones; only the app body is a stand-in.
let registered = false;
function ensureApps() {
  if (registered) return;
  registered = true;
  const mk = (id: string, name: string, icon: string, tall: boolean, pwa = false) => ({
    id,
    name,
    icon,
    category: "platform" as const,
    pwa,
    component: async () => ({
      default: ({ windowId }: { windowId: string }) => (
        <div className="h-full w-full bg-shell-bg p-4 text-shell-text" data-testid="harness-content">
          <p className="text-sm font-medium">{name}</p>
          <div data-testid={tall ? "tall-content" : "short-content"} style={tall ? { height: 2000 } : undefined}>
            {Array.from({ length: tall ? 40 : 4 }, (_, i) => (
              <p key={i} className="text-xs py-1">
                row {i}
              </p>
            ))}
          </div>
          <span data-windowid={windowId} />
        </div>
      ),
    }),
    defaultSize: { w: 560, h: 380 },
    minSize: { w: 320, h: 220 },
    singleton: false,
    pinned: false,
    launchpadOrder: 99,
  });
  apps.push(mk("harness-a", "Files", "folder", false) as never);
  apps.push(mk("harness-b", "Mail", "mail", true, true) as never);
}

export function HarnessApp() {
  const windows = useProcessStore((s) => s.windows);
  const openWindow = useProcessStore((s) => s.openWindow);
  const frameStyle = useLookStore((s) => s.frameStyle);

  useEffect(() => {
    ensureApps();
    openWindow("harness-a", { w: 620, h: 400 }, undefined, { forceNew: true, inPage: true });
    openWindow("harness-b", { w: 560, h: 360 }, undefined, { forceNew: true, inPage: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div
      className="taos-wallpaper relative h-screen w-screen overflow-hidden"
      data-frame-style={frameStyle}
      style={{
        backgroundColor: "#1d1d1f",
        backgroundImage:
          "radial-gradient(120% 90% at 20% 10%, #3a4a5a 0%, #22303c 38%, #14181d 72%, #0c0e11 100%)",
      }}
    >
      {windows.map((win) => (
        <Window
          key={win.id}
          win={win}
          onDrag={(x, y) => useProcessStore.getState().updatePosition(win.id, x, y)}
          onDragStop={() => {
            const w = useProcessStore.getState().windows.find((v) => v.id === win.id);
            if (w) useProcessStore.getState().updateBounds(win.id, w.position.x, w.position.y, w.size.w, w.size.h);
            return null;
          }}
        />
      ))}
    </div>
  );
}
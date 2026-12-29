import { Suspense, lazy, useMemo } from "react";
import { getApp } from "@/registry/app-registry";
import { WindowSkeleton } from "./WindowSkeleton";
import { WindowOwner } from "./window/owner";

interface Props {
  appId: string;
  windowId: string;
  props?: Record<string, unknown>;
  launchNonce?: number;
}

export function WindowContent({ appId, windowId, props, launchNonce = 0 }: Props) {
  const app = getApp(appId);
  const LazyComponent = useMemo(() => {
    if (!app) return null;
    return lazy(app.component);
  }, [app]);

  if (!LazyComponent) {
    return (
      <div className="flex items-center justify-center h-full text-shell-text-secondary">
        Unknown app: {appId}
      </div>
    );
  }

  return (
    <WindowOwner.Provider value={windowId}>
      <Suspense fallback={<WindowSkeleton />}>
        <LazyComponent key={`${windowId}:${launchNonce}`} windowId={windowId} {...(props ?? {})} />
      </Suspense>
    </WindowOwner.Provider>
  );
}

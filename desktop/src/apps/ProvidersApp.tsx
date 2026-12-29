import { ModelsApp } from "./ModelsApp";

/** Backwards-compatible entry point for app id "providers": opens unified Models on Cloud services. */
export function ProvidersApp({ windowId }: { windowId: string }) {
  return <ModelsApp windowId={windowId} initialPage="cloud" />;
}

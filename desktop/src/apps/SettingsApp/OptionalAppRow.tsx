import * as LucideIcons from "lucide-react";
import { ArrowUp, Package } from "lucide-react";
import { PillButton } from "@/components/look";
import { Row } from "./parts";
import type { OptionalAppCatalogEntry } from "./updates-types";

/** A lucide icon by its kebab-case name, as the app registry writes them. */
function AppIconGlyph({ iconName }: { iconName: string }) {
  const pascal = iconName.split("-").map((s) => s.charAt(0).toUpperCase() + s.slice(1)).join("");
  const Glyph = (LucideIcons[pascal as keyof typeof LucideIcons] as LucideIcons.LucideIcon) ?? Package;
  return <Glyph size={20} strokeWidth={1.8} />;
}

/** One installed optional app. Apps that come with taOS (`source` "core") are
 *  updated with it; another source can add its own button here. */
export function OptionalAppRow({ entry, displayName, iconName, onScrollToSystem }: {
  entry: OptionalAppCatalogEntry;
  displayName: string;
  iconName: string;
  onScrollToSystem: () => void;
}) {
  const core = entry.source === "core";
  const waiting = core && entry.update_available;
  return (
    <Row
      icon={<AppIconGlyph iconName={iconName} />}
      title={displayName}
      hint={(
        <>
          <span className="tabular-nums">{entry.version}</span>
          {core && <>{", "}<span title="Comes with taOS">Core</span></>}
          <span className="block">{waiting ? "Update available, included in the next system update" : "Up to date"}</span>
        </>
      )}
      menu={waiting ? () => [{ label: "Go to the system update", icon: <ArrowUp size={14} />, action: onScrollToSystem }] : undefined}
    >
      {waiting && <PillButton accessibleName="Scroll to system update" onClick={onScrollToSystem}>Install now</PillButton>}
    </Row>
  );
}

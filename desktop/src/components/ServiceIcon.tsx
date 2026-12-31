import { useState } from "react";
import { LayoutGrid } from "lucide-react";
import type { InstalledService } from "@/hooks/use-installed-services";

/** What the controller sends for a service without a picture of its own (routes/apps.py). */
const NO_PICTURE = "/static/app-icons/generic-service.svg";

interface Props {
  service: InstalledService;
  onClick: () => void;
}

/**
 * An installed service in the Launchpad: its maker's own icon, as large as taOS's tiles and with nothing behind it.
 * Without a picture, or when it does not load, a taOS tile with a grid stands in.
 */
export function ServiceIcon({ service, onClick }: Props) {
  const [imgFailed, setImgFailed] = useState(false);
  const showImg = service.icon && service.icon !== NO_PICTURE && !imgFailed;

  return (
    <button
      onClick={onClick}
      className="flex flex-col items-center gap-2 p-3 rounded-xl hover:bg-white/5 transition-colors"
      aria-label={`Open ${service.display_name}`}
    >
      <div className={`w-14 h-14 flex items-center justify-center ${showImg ? "" : "rounded-2xl bg-shell-surface-hover"}`}>
        {showImg ? (
          <img
            src={service.icon!}
            alt={service.display_name}
            className="w-full h-full object-contain"
            onError={() => setImgFailed(true)}
          />
        ) : (
          <LayoutGrid size={28} className="text-shell-text" />
        )}
      </div>
      <span className="text-xs text-shell-text-secondary text-center max-w-[72px] truncate">
        {service.display_name}
      </span>
    </button>
  );
}

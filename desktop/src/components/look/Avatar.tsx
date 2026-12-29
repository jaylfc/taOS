import { useState } from "react";
import { Bot, User, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { avatarColor, fillVar, ownFill } from "./tone";

export interface AvatarProps {
  /** The agent's or person's id: it decides the colour when there is no own one. */
  id: string;
  name?: string;
  /** 32, 38, 40, 44 or 64 px. "row" is 38 px, 44 on a phone. */
  size?: 32 | 38 | 40 | 44 | 64 | "row";
  /** The agent's own colour: a tone name or a CSS colour. */
  color?: string;
  picture?: string;
  icon?: LucideIcon;
  person?: boolean;
  offline?: boolean;
  className?: string;
}

/** A round filled disc with a white icon or a picture. Never a letter. It is
 *  decoration: the row or heading beside it carries the name. */
export function Avatar({ id, name, size = 38, color, picture, icon, person, offline, className }: AvatarProps) {
  const [broken, setBroken] = useState<string>();
  const Icon = icon ?? (person ? User : Bot);
  const fill = offline ? fillVar("grey") : color ? ownFill(color) : fillVar(avatarColor(id || name || ""));
  return (
    <span
      aria-hidden="true"
      data-avatar=""
      className={cn(
        "flex shrink-0 items-center justify-center overflow-hidden rounded-full text-shell-fill-ink",
        size === "row" && "size-[38px] max-md:size-11",
        className,
      )}
      style={{ backgroundColor: fill, ...(size === "row" ? {} : { width: size, height: size }) }}
    >
      {picture && picture !== broken ? (
        <img
          src={picture}
          alt=""
          draggable={false}
          onError={() => setBroken(picture)}
          className={cn("size-full object-cover", offline && "grayscale")}
        />
      ) : (
        <Icon className="size-[48%]" strokeWidth={2} />
      )}
    </span>
  );
}

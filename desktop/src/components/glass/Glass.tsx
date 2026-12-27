import React, { forwardRef, useCallback, useEffect, useRef, useState } from "react";
import { useDeviceMode } from "@/hooks/use-device-mode";
import { useThemeStore } from "@/stores/theme-store";
import { cn } from "@/lib/utils";
import { computeGlassAlpha, glassMode, parseCssColorToRgb, type GlassOver, type Rgb } from "./glass-mode";
import { usePreparedWallpaper } from "./prepared-wallpaper";

export interface GlassProps extends React.HTMLAttributes<HTMLDivElement> {
  radius?: number | string;
  over?: GlassOver;
}

function mergeRefs<T>(
  a: React.Ref<T> | undefined,
  b: React.MutableRefObject<T | null>,
): React.RefCallback<T> {
  return (node) => {
    b.current = node;
    if (typeof a === "function") {
      a(node);
    } else if (a && typeof a === "object") {
      (a as React.MutableRefObject<T | null>).current = node;
    }
  };
}

export const Glass = forwardRef<HTMLDivElement, GlassProps>(function Glass(
  { radius = 16, over = "wallpaper", className, style, children, ...rest },
  forwardedRef,
) {
  const localRef = useRef<HTMLDivElement | null>(null);
  const deviceMode = useDeviceMode();
  const phone = deviceMode !== "desktop";
  const reduceEffects = Boolean(useThemeStore((s) => s.reduceEffects));
  const scheme = (useThemeStore((s) => s.scheme) ?? "dark") as "dark" | "light";

  const [wallpaperEl, setWallpaperEl] = useState<HTMLElement | null>(null);
  const [box, setBox] = useState<{ w: number; h: number; x: number; y: number }>({ w: 0, h: 0, x: 0, y: 0 });

  const measure = useCallback(() => {
    const el = localRef.current;
    if (!el) return;
    const wp = el.closest(".taos-wallpaper") as HTMLElement | null;
    setWallpaperEl((prev) => (prev === wp ? prev : wp));
    if (!wp) return;
    const elRect = el.getBoundingClientRect();
    const wpRect = wp.getBoundingClientRect();
    const next = {
      w: Math.round(wpRect.width),
      h: Math.round(wpRect.height),
      x: Math.round(elRect.left - wpRect.left),
      y: Math.round(elRect.top - wpRect.top),
    };
    setBox((prev) =>
      prev.w === next.w && prev.h === next.h && prev.x === next.x && prev.y === next.y ? prev : next,
    );
  }, []);

  useEffect(() => {
    if (!phone || over !== "wallpaper") return;
    measure();
    const el = localRef.current;
    const wp = el?.closest(".taos-wallpaper") as HTMLElement | null;
    window.addEventListener("resize", measure);
    wp?.addEventListener("transitionend", measure);
    wp?.addEventListener("animationend", measure);
    return () => {
      window.removeEventListener("resize", measure);
      wp?.removeEventListener("transitionend", measure);
      wp?.removeEventListener("animationend", measure);
    };
  }, [phone, over, measure]);

  const preparedAsset = usePreparedWallpaper(phone && over === "wallpaper" && !!wallpaperEl, wallpaperEl);
  const preparedReady = Boolean(phone && over === "wallpaper" && wallpaperEl && preparedAsset && box.w > 0 && box.h > 0);
  const mode = glassMode({ phone, reduceEffects, over, prepared: preparedReady });

  const radiusCss = typeof radius === "number" ? `${radius}px` : radius;

  // Compute contrast-safe --glass-a for prepared mode or live over app.
  let alphaOverride: number | undefined;
  if (mode === "live" && over === "app") {
    alphaOverride = 0.8;
  } else if (mode === "prepared" && preparedAsset) {
    const baseAlpha = scheme === "light" ? 0.72 : 0.55;
    let tintRgb: Rgb = scheme === "light" ? [245, 245, 247] : [29, 29, 31];
    let textRgb: Rgb = scheme === "light" ? [29, 29, 31] : [225, 225, 227];
    if (typeof window !== "undefined" && typeof getComputedStyle === "function") {
      const rootStyle = getComputedStyle(document.documentElement);
      const parsedBg = parseCssColorToRgb(rootStyle.getPropertyValue("--color-shell-bg"));
      const parsedText = parseCssColorToRgb(rootStyle.getPropertyValue("--color-shell-text"));
      if (parsedBg) tintRgb = parsedBg;
      if (parsedText) textRgb = parsedText;
    }
    const sampleRgb = scheme === "light" ? preparedAsset.minRgb : preparedAsset.maxRgb;
    alphaOverride = computeGlassAlpha({ scheme, baseAlpha, tintRgb, textRgb, sampleRgb });
  } else if (mode === "dense") {
    alphaOverride = scheme === "light" ? 0.9 : 0.86;
  }

  const glassStyle: React.CSSProperties = {
    borderRadius: radiusCss,
    boxShadow: mode === "solid" || reduceEffects ? "var(--shadow-dock)" : "var(--glass-shadow)",
    ...(alphaOverride !== undefined ? ({ ["--glass-a" as never]: String(alphaOverride) } as React.CSSProperties) : {}),
    ...style,
  };

  if (mode === "live") {
    glassStyle.backdropFilter = "blur(26px) saturate(var(--glass-sat))";
    glassStyle.WebkitBackdropFilter = "blur(26px) saturate(var(--glass-sat))";
    glassStyle.background = "linear-gradient(180deg, var(--glass-top), var(--glass-bottom))";
  } else if (mode === "prepared" && preparedAsset) {
    const wpBg = preparedAsset.isGradient ? preparedAsset.url : `url("${preparedAsset.url}")`;
    glassStyle.backgroundImage = `linear-gradient(180deg, var(--glass-top), var(--glass-bottom)), ${wpBg}`;
    glassStyle.backgroundSize = `100% 100%, ${box.w}px ${box.h}px`;
    glassStyle.backgroundPosition = `0 0, ${-box.x}px ${-box.y}px`;
    glassStyle.backgroundRepeat = "no-repeat, no-repeat";
  } else if (mode === "dense") {
    glassStyle.background = "linear-gradient(180deg, var(--glass-top), var(--glass-bottom))";
  } else {
    glassStyle.backgroundColor = "var(--color-shell-bg-glass)";
  }

  // `relative` lives here (not in the .taos-glass stylesheet rule) so a caller's
  // position utility wins the cascade: the hidden islands of tsk-ujycpe round 4
  // point 2 pass `absolute` and must actually leave the flow. cn() runs twMerge
  // so the caller's position utility deterministically replaces `relative`
  // instead of both landing in one class list and letting stylesheet order win.
  const mergedClassName = cn("taos-glass", "relative", className);

  return (
    <div
      ref={mergeRefs(forwardedRef, localRef)}
      data-glass={mode}
      className={mergedClassName}
      style={glassStyle}
      {...rest}
    >
      {children}
    </div>
  );
});

### Added

- Shared web glass surface (`desktop/src/components/glass/Glass.tsx`, `glass-mode.ts`, `prepared-wallpaper.ts`) for desktop and phone layouts (`tsk-2lbgxx`):
  - Pure `glassMode` selector: live `backdrop-filter` blur on desktop when reduce effects is off, solid fallback on desktop when reduce effects is on, prepared blurred wallpaper slice on phone over wallpaper (never live blur, immune to reduce effects), and dense fallback on phone over apps or when no prepared picture is available.
  - Pure 3-pass box blur (`boxBlurRgba`), five-fit placement (`computePlacement`), saturation, and 4.5:1 contrast tint stepping (`computeGlassAlpha`) with race-safe blob lifecycle management.
  - New theme-derived glass CSS tokens (`--glass-a`, `--glass-sat`, `--glass-top`, `--glass-bottom`, `--glass-rim`, `--glass-rim-2`, `--glass-shadow`) and 1 px rim edge in `desktop/src/theme/tokens.css`.
  - New `useLookStore` (`desktop/src/stores/look-store.ts`, persisted in `taos-look`, cross-window `storage` sync, safe against throwing storage) with a "Look" card ("Glass" / "Classic") in Settings > Desktop & Dock.
  - Applied `<Glass>` to `MacosDock`, `WindowsTaskbar`, and `MobileDock` (66 px bar, 28 px radius, 12 px side insets, 44x44 px touch targets, updated `useMobileDockMetrics`) while keeping "Classic" identical to today.
  - Shared `resolveEffectiveWallpaper` helper used by both `App.tsx` and `prepared-wallpaper.ts`.

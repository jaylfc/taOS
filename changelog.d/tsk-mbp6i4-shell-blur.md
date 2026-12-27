### Added
- Native shell compositor blur and background contrast (`org_kde_kwin_blur_manager` v1 and `org_kde_kwin_contrast_manager` v2) via `GlassRegion` in `native/shell/common`, wired into `taos-dock`, `taos-bar`, their menus, and tooltips with automatic fallback when unavailable or disabled.
- Theme blur-glass tint and fading rim tokens (`glassBlurTop`, `glassBlurBottom`, `glassRimTop`, `glassRimBottom`, `compositorBlur`) with a unit test verifying >= 4.5:1 text contrast over white and black wallpapers across all shipped themes.
- Glass that changes its shape while it is on the screen (the dock from pills to one strip, menus that grow) is blurred in its new shape. KWin only looks again when a new blur object is attached, so each change now gets one.
- The volume display without a sound output shows "No sound output" inside its panel; before, the words and the icon were cut off.

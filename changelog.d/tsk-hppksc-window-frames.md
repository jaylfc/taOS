### Added

- Native KWin window frame styles (`tsk-hppksc`):
  - New C++ QML module `org.taos.kwin.glassregion` (`native/kwin/decoration/glassregion/`) providing `GlassRegion`, which converts rounded rectangles (with 1 px row corners and scale support) into a real `QRegion` for KWin's `supportsMask` / `decorationMask` blur API, plus unit tests in `test_glassregion.cpp` and build script `build.sh`.
  - Split `native/kwin/decoration/taos/contents/ui/` into `main.qml` (live `auroraerc` config reload, `Loader`-based optional blur bridge), `IslandsFrame.qml` (style `islands`, default: 48 px top strip, 40 px button and title islands, `hideInactive` 160 ms fade with instant hover reveal and empty blur mask when hidden), `GlassFrame.qml` (style `glass`: 44 px top, 8 px sides/bottom, radius 24, 15 px ring buttons), and `GlassRegionBridge.qml`.
  - Exported `$PREFIX/lib/qml` in `QML_IMPORT_PATH` from `native/kwin/session/taos-kwin-session` when present, and updated `layout.tsv`, `manifest/deliberate-differences.tsv`, and `test_window_feel_kwin.py` for both frame styles.
  - The blur lies exactly under the glass (checked on pictures from a real KWin: the gap between the islands stays sharp), a title that fits is shown whole, and the shadow of the Islands style goes around the window body, not around the empty strip above it.

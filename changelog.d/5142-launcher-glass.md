### Added
- The launcher is real glass: KWin blurs what is behind its panel, with the same tint and fading rim as the dock. It is cleared when the launcher closes and follows a theme change while it is open. The full screen styles stay solid and ask for no blur.

### Fixed
- The menus of the bar and the dock, the dock settings and the volume display are real glass too. A solid copy of the panel, drawn only to make the shadow, lay under the glass and hid the blur. Now only the shadow around the panel is drawn. Without compositor blur the panels stay as solid as before.

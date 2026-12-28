### Added
- Native dock pill island (`PillFace.qml`, `PillClient`) connected to `taos-pilld` (`my.taos.Pilld`), displaying rest ("Nothing needs you"), volume/brightness level bars, notifications (elided to never overflow the screen), and expandable agent questions with answer buttons (`>= 60 px` high, radius `24`, `10x14` padding, `.45 s` spring animation disabled under reduced motion, keyboard navigable with one-shot screen-reader announcements).
- Automatic suppression of `taos-bar` volume/brightness OSD and `taos-toasts` popups on screens where `taos-dock` reports presence via `my.taos.DockPresence`, restoring them when the dock is absent.

### Fixed
- Dock status island Wi-Fi glyph now lights all three arcs when signal strength is unknown (`0`) on Wi-Fi and uses the `76` threshold for the outer arc to match `taos-bar`.

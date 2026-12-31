// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDateTime>
#include <QMap>
#include <QString>

// The per person appearance setting: ~/.config/taos/appearance.json
//   {"theme": "graphite", "mode": "dark" | "light" | "auto", "windowButtons": "left" | "right", "lockWallpaper": "fjord"}
//   (windowButtons and lockWallpaper optional)
struct Appearance {
    QString theme = QStringLiteral("graphite");
    QString palette;          // "" = the theme's own colours
    QString mode = QStringLiteral("dark");
    QString windowButtons;   // "" (follow the theme), "left" or "right": the person's own choice of button side
    // The person's choices inside themes that offer options: theme id -> option key -> choice id.
    QMap<QString, QMap<QString, QString>> options;
    // The person's wallpaper pick per theme: theme id -> wallpaper id.
    QMap<QString, QString> wallpaper;
    // The lock screen's own picture, a wallpaper id. "" = the same as the desktop. One for all themes.
    QString lockWallpaper;
    bool operator==(const Appearance &o) const {
        return theme == o.theme && palette == o.palette && mode == o.mode && windowButtons == o.windowButtons
            && options == o.options && wallpaper == o.wallpaper && lockWallpaper == o.lockWallpaper;
    }
    bool operator!=(const Appearance &o) const { return !(*this == o); }
};

namespace AppearanceFile {
QString userPath();        // $TAOS_APPEARANCE, else $XDG_CONFIG_HOME/taos/appearance.json, else ~/.config/taos/appearance.json
QString systemPath();      // $TAOS_SYSTEM_APPEARANCE, else /etc/taos/appearance.json
QString mirrorDir();       // $TAOS_APPEARANCE_MIRROR_DIR, else /var/lib/taos/appearance
bool validMode(const QString &m);
// Reads and sanitises: a bad theme id or mode becomes the default. False when the file is
// missing or unreadable or not a JSON object (the Appearance is then the default).
bool read(const QString &path, Appearance *out, QString *error = nullptr);
// The greeter's read of a person's public copy. Only a plain file that `owner` owns is read: never a link, a pipe or
// somebody else's file, so the sign-in screen follows nothing a person can point elsewhere.
bool readPublic(const QString &path, int owner, Appearance *out);
// Written atomically (temp file in the same directory, then rename); creates the directory.
bool write(const QString &path, const Appearance &a, QString *error = nullptr, bool worldReadable = false);

// "auto" follows a plain schedule for now: light from 07:00 to 19:00 local time, dark otherwise.
// TODO: follow sunrise and sunset (needs the location; the weather service already knows it).
constexpr int kAutoLightFromHour = 7;
constexpr int kAutoLightToHour = 19;
QString resolveVariant(const QString &mode, const QDateTime &now);
// Next local time when "auto" changes variant; invalid QDateTime for fixed "dark"/"light" modes.
QDateTime nextVariantChange(const QString &mode, const QDateTime &now);
}  // namespace AppearanceFile

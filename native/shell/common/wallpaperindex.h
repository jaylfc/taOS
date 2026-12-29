// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QMap>
#include <QSize>
#include <QString>
#include <QStringList>
#include <QVector>

struct Appearance;
struct ThemeDef;

struct WallpaperEntry {
    QString id;
    QString title;
    QString plainOf;   // set on the version without the taOS name: the id of the picture with it
    bool isDefault = false;
    QStringList variants;
    // variant ("dark"|"light") -> size ("3840x2160") -> relative file path
    QMap<QString, QMap<QString, QString>> files;
};

class WallpaperCatalog {
public:
    static QString defaultDir();  // $TAOS_WALLPAPERS_DIR, else /usr/share/taos/wallpapers

    bool load(const QString &dir = defaultDir());
    QString dir() const { return m_dir; }
    const QVector<WallpaperEntry> &entries() const { return m_entries; }
    QString defaultId() const { return m_defaultId; }
    const WallpaperEntry *find(const QString &id) const;
    const WallpaperEntry *plainFor(const QString &id) const;   // the same picture without the taOS name, or null
    bool hasId(const QString &id) const { return find(id) != nullptr; }

    // Best fitting absolute file path for (id, variant, targetSize). Empty if not found.
    QString fileFor(const QString &id, const QString &variant, const QSize &targetSize = QSize(3840, 2160)) const;
    // Landscape preview file path for chooser tiles (loaded small via QML sourceSize).
    QString previewFile(const QString &id, const QString &variant) const;

private:
    QString m_dir;
    QString m_defaultId;
    QVector<WallpaperEntry> m_entries;
};

struct ResolvedWallpaper {
    QString id;         // wallpaper index id, or "" when using a theme's own file
    QString file;       // absolute path to theme's own skin.wallpaper file, or ""
    QString warning;    // non-empty if a configured id was not installed and fell through
};

// The person's own lock screen picture when it is installed and its file can be read; "" otherwise (the lock screen
// then shows the desktop's picture).
QString ownLockWallpaper(const Appearance &a, const WallpaperCatalog &catalog);

// Resolution order:
// 1. person's pick for this theme in appearance.json ("wallpaper": {themeId: wpId})
// 2. theme's own skin.wallpaper file, or skin.wallpaperId from the wallpaper index
// 3. wallpaper index default
ResolvedWallpaper resolveWallpaper(const Appearance &a, const ThemeDef &theme, const WallpaperCatalog &catalog);

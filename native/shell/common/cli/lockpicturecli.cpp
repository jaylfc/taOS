// SPDX-License-Identifier: AGPL-3.0-or-later
#include "lockpicturecli.h"

#include "appearance.h"
#include "wallpaperindex.h"

int setLockPicture(const QString &choice, const Appearance &current, const WallpaperCatalog &catalog, QTextStream &out, QTextStream &err) {
    Appearance next = current;
    next.lockWallpaper = choice == QLatin1String("same") ? QString() : choice;
    if (!next.lockWallpaper.isEmpty() && ownLockWallpaper(next, catalog).isEmpty()) {
        err << "taos-theme: no wallpaper called '" << choice << "'. Installed:";
        for (const WallpaperEntry &e : catalog.entries()) err << " " << e.id;
        err << "\n";
        return 1;
    }
    QString e;
    if (!AppearanceFile::write(AppearanceFile::userPath(), next, &e)) {
        err << "taos-theme: " << e << "\n";
        return 1;
    }
    const WallpaperEntry *wp = catalog.find(next.lockWallpaper);
    out << "Lock screen picture: " << (wp ? wp->title : QStringLiteral("same as the desktop")) << "\n";
    return 0;
}

void addLockPicture(QJsonObject *o, const Appearance &current, const WallpaperCatalog &catalog) {
    o->insert(QStringLiteral("lockWallpaperChoice"), current.lockWallpaper.isEmpty() ? QStringLiteral("same") : current.lockWallpaper);
    o->insert(QStringLiteral("lockWallpaper"), ownLockWallpaper(current, catalog));
}

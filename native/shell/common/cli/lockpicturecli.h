// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonObject>
#include <QTextStream>

struct Appearance;
class WallpaperCatalog;

// taos-theme set-lock-wallpaper <id>|same. 0 done, 1 refused (not installed, cannot save).
int setLockPicture(const QString &choice, const Appearance &current, const WallpaperCatalog &catalog, QTextStream &out, QTextStream &err);
// get --json: "lockWallpaperChoice" ("same" or the stored id) and "lockWallpaper" (the own picture to show, or "").
void addLockPicture(QJsonObject *o, const Appearance &current, const WallpaperCatalog &catalog);

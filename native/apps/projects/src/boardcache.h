// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The read cache: the last good board payload per project, so a board opens from the disk when the home
// controller cannot be reached. It is a cache of a face, never a second store: only a successful fetch
// writes it (actions never do), files are 0600 in a 0700 directory, and it is discarded on sign-out.
#include <QJsonArray>
#include <QString>

namespace Taos::ProjectsApp::BoardCache {

/// `$TAOS_PROJECTS_CACHE` if set (tests, shots), else the user cache directory of the app.
QString directory();
bool write(const QString &key, const QJsonArray &cards, double savedAt);
bool read(const QString &key, QJsonArray *cards, double *savedAt);
/// Remove every cached board (sign-out, access removed).
void clear();

} // namespace Taos::ProjectsApp::BoardCache

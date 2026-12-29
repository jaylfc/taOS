// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The rows of a folder as the shared list shows them, and their order. Pure functions, safe on any thread: a
// folder with very many names is made ready away from the GUI thread.
#include <QJsonArray>
#include <QString>

namespace Taos::FileParts::Rows {

/// A name the app will use: one path segment, nothing that climbs.
bool plainName(const QString &name);
QString sizeText(double bytes);
/// Rows of the folder `folder` from a listing's {name, is_dir, size, modified, is_link}.
QJsonArray build(const QJsonArray &listing, const QString &folder);
/// Folders first; `key` is name | size | date.
QJsonArray sorted(const QJsonArray &rows, const QString &key, bool ascending);

} // namespace Taos::FileParts::Rows

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonObject>
#include <QString>

// Writing dock.json without dropping what a newer version put there: unknown keys, unknown items in a zone and
// unknown hidden islands of the file on disk are carried into the object about to be written.
namespace DockFile {
void keepUnknown(const QString &path, QJsonObject *next);
}

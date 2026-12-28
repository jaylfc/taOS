// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the app knows about provider types: names, default addresses, marks.
#include <QString>
#include <QVariantMap>

namespace Taos::Apps::kinds {

QString label(const QString &type);
/// The usual address of the type, empty when the person has to give one.
QString defaultUrl(const QString &type);
QString blurb(const QString &type);
/// An online service (the controller's cloud types).
bool isCloud(const QString &type);
/// {logo, letter, hue}: a logo name when there is artwork, else a letter tile.
QVariantMap mark(const QString &type);
/// The address without its scheme and last slash.
QString shortUrl(const QString &url);

} // namespace Taos::Apps::kinds

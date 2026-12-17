// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockzones.h"
namespace DockZones {
QStringList zoneIds() { return {}; }
QStringList systemItemIds() { return {}; }
QStringList customItemIds() { return {}; }
QStringList itemIdsOf(const QString &) { return {}; }
bool validZone(const QString &) { return false; }
bool validStyle(const QString &) { return false; }
QString label(const QString &) { return {}; }
QVector<DockZone> defaults() { return {}; }
QVector<DockZone> fromJson(const QJsonValue &) { return {}; }
QJsonValue toJson(const QVector<DockZone> &) { return {}; }
QString summary(const QVector<DockZone> &) { return {}; }
int indexOf(const QVector<DockZone> &, const QString &) { return -1; }
bool setShown(QVector<DockZone> *, const QString &, bool, QString *) { return false; }
bool move(QVector<DockZone> *, const QString &, int, QString *) { return false; }
bool addItem(QVector<DockZone> *, const QString &, const QString &, int, QString *) { return false; }
bool removeItem(QVector<DockZone> *, const QString &, const QString &, QString *) { return false; }
QString effectiveStyle(const QString &, const QString &, bool) { return {}; }
}

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonValue>
#include <QString>
#include <QStringList>
#include <QVector>

// The dock's four zones, in dock.json:
//   "zones": [{"id":"system","show":true,"items":["apps","search","overview","notifications"]},
//             {"id":"pinned","show":true}, {"id":"open","show":true},
//             {"id":"custom","show":true,"items":["downloads"]}]
//   "zoneStyle": "theme" | "pills" | "dividers" | "gaps"
// `zones` absent means the defaults above (nothing is written on upgrade; the first zone edit writes the list). The
// reader sanitises: an unknown zone or item id is dropped, a duplicate is dropped, a missing zone is added at the end
// with its defaults, so the result always holds the four zones exactly once.
struct DockZone {
    QString id;               // system | pinned | open | custom
    bool show = true;
    QStringList items;        // system and custom only: the item ids in order (pinned and open are derived)
    bool operator==(const DockZone &o) const { return id == o.id && show == o.show && items == o.items; }
};

namespace DockZones {
QStringList zoneIds();                    // system, pinned, open, custom (the default order)
QStringList systemItemIds();              // apps, search, overview, notifications
QStringList customItemIds();              // downloads, clock
QStringList itemIdsOf(const QString &zone);   // the items a zone may hold (empty for pinned and open)
bool validZone(const QString &id);
bool validStyle(const QString &s);        // theme | pills | dividers | gaps
QString label(const QString &zone);       // "System", "Pinned apps", "Open apps", "Custom"
QVector<DockZone> defaults();
// Sanitises a parsed "zones" value (see above). Anything that is not an array gives the defaults.
QVector<DockZone> fromJson(const QJsonValue &v);
QJsonValue toJson(const QVector<DockZone> &zones);
// "system pinned -open custom": the order, a hidden zone marked with a leading '-'.
QString summary(const QVector<DockZone> &zones);
int indexOf(const QVector<DockZone> &zones, const QString &id);

// Edits (the CLI and the dock's menus use the same ones). False with `error` when refused.
bool setShown(QVector<DockZone> *z, const QString &zone, bool show, QString *error);
bool move(QVector<DockZone> *z, const QString &zone, int index, QString *error);
bool addItem(QVector<DockZone> *z, const QString &zone, const QString &item, int index, QString *error);
bool removeItem(QVector<DockZone> *z, const QString &zone, const QString &item, QString *error);

// The look the dock draws: the person's choice, else the theme's (layout.dockZones), else pills. The cells mode of a
// theme always draws gaps (its cells already have their own shapes).
QString effectiveStyle(const QString &configured, const QString &themeStyle, bool cellsMode);
}

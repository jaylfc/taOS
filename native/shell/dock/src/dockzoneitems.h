// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QVector>

#include "dockmodel.h"

// The System and Custom zone items: apps, search, overview, notifications; downloads, clock.
namespace DockZoneItems {
// counts: -1 when unknown (never shown as 0)
DockItem make(const QString &zone, const QString &id, int notifications, int downloads, const QString &newest);
QString accessibleName(const DockItem &it);
QString actionText(const QString &id);     // the item's own menu row ("Open Downloads"); empty for the clock
QVector<DockMenuRow> menu(const DockItem &it);   // its action, then Remove from Dock; never the dock's options
}

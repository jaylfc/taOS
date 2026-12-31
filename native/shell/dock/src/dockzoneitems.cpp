// SPDX-License-Identifier: AGPL-3.0-or-later
// The dock's own items (the System and Custom zones): their names, tips, accessible names and menus. Everything a
// screen reader or an agent reads about them is made here, so every face (dock, cells, a future taskbar zone) says
// the same thing.
#include "dockzoneitems.h"

#include <QObject>

namespace DockZoneItems {

DockItem make(const QString &zone, const QString &id, int notifications, int downloads, const QString &newest) {
    DockItem it;
    it.zone = zone;
    it.itemId = id;
    it.key = zone + QLatin1Char(':') + id;
    it.kind = id == QLatin1String("apps") ? DockItem::Apps : zone == QLatin1String("custom") ? DockItem::Widget : DockItem::System;
    if (id == QLatin1String("apps")) it.name = QObject::tr("Apps");
    else if (id == QLatin1String("search")) it.name = QObject::tr("Search");
    else if (id == QLatin1String("overview")) it.name = QObject::tr("Overview");
    else if (id == QLatin1String("notifications")) {
        it.name = QObject::tr("Notifications");
        it.badge = notifications;
        if (notifications > 0) it.detail = QObject::tr("%1 unread").arg(notifications);
        else if (notifications == 0) it.detail = QObject::tr("None unread");
    } else if (id == QLatin1String("downloads")) {
        it.name = QObject::tr("Downloads");
        it.badge = downloads;
        if (downloads > 0) it.detail = newest;
        else if (downloads == 0) it.detail = QObject::tr("Empty");
    } else if (id == QLatin1String("clock")) {
        it.name = QObject::tr("Clock");
    } else if (id == QLatin1String("status")) {
        it.name = QObject::tr("Quick settings");
    } else if (id == QLatin1String("pill")) {
        it.name = QObject::tr("Pill");
    } else if (id == QLatin1String("agents")) {
        it.name = QObject::tr("Agents");
    } else if (id == QLatin1String("cpu")) {
        it.name = QObject::tr("Processor");
    } else if (id == QLatin1String("memory")) {
        it.name = QObject::tr("Memory");
    } else if (id == QLatin1String("limits")) {
        it.name = QObject::tr("AI limits");
    } else if (id == QLatin1String("disk")) {
        it.name = QObject::tr("Disk");
    }
    return it;
}

QString accessibleName(const DockItem &it) {
    const QString &id = it.itemId;
    if (id == QLatin1String("apps")) return QObject::tr("Apps, open the app menu");
    if (id == QLatin1String("search")) return QObject::tr("Search");
    if (id == QLatin1String("overview")) return QObject::tr("Overview, show all windows and desktops");
    if (id == QLatin1String("notifications")) {
        if (it.badge < 0) return QObject::tr("Notifications");            // the count is unknown: say nothing about it
        if (it.badge == 0) return QObject::tr("Notifications, none unread");
        return QObject::tr("Notifications, %1 unread").arg(it.badge);
    }
    if (id == QLatin1String("downloads")) {
        if (it.badge < 0) return QObject::tr("Downloads");
        if (it.badge == 0) return QObject::tr("Downloads, empty");
        const QString n = it.badge == 1 ? QObject::tr("1 item") : QObject::tr("%1 items").arg(it.badge);
        return it.detail.isEmpty() ? QObject::tr("Downloads, %1").arg(n) : QObject::tr("Downloads, %1, newest %2").arg(n, it.detail);
    }
    if (id == QLatin1String("status")) return QObject::tr("Status and quick settings");
    if (id == QLatin1String("pill")) return QObject::tr("Pill, live activity and notifications");
    if (id == QLatin1String("agents")) return QObject::tr("Agents, show agents");
    if (id == QLatin1String("cpu")) return QObject::tr("Processor, open Activity");
    if (id == QLatin1String("memory")) return QObject::tr("Memory, open Activity");
    if (id == QLatin1String("limits")) return QObject::tr("AI limits, open details");
    if (id == QLatin1String("disk")) return QObject::tr("Disk, open Files");
    return it.name;   // the clock: the face adds the time
}

QString actionText(const QString &id) {
    if (id == QLatin1String("apps")) return QObject::tr("Open the app menu");
    if (id == QLatin1String("search")) return QObject::tr("Search");
    if (id == QLatin1String("overview")) return QObject::tr("Show the overview");
    if (id == QLatin1String("notifications")) return QObject::tr("Open Notifications");
    if (id == QLatin1String("downloads")) return QObject::tr("Open Downloads");
    if (id == QLatin1String("status")) return QObject::tr("Open Quick settings");
    if (id == QLatin1String("agents")) return QObject::tr("Show agents");
    if (id == QLatin1String("disk")) return QObject::tr("Open Files");
    if (id == QLatin1String("cpu") || id == QLatin1String("memory") || id == QLatin1String("limits"))
        return QObject::tr("Open Activity");
    return {};   // the clock has no action of its own
}

QVector<DockMenuRow> menu(const DockItem &it) {
    QVector<DockMenuRow> rows;
    const QString text = actionText(it.itemId);
    if (!text.isEmpty()) {
        DockMenuRow open;
        open.id = QStringLiteral("item-open");
        open.text = text;
        rows << open;
        DockMenuRow sep;
        sep.kind = DockMenuRow::Separator;
        rows << sep;
    }
    if (it.itemId == QLatin1String("pill")) {
        DockMenuRow timer;
        timer.id = QStringLiteral("pill-timer");
        timer.text = QObject::tr("Start a timer");
        rows << timer;
        DockMenuRow sep;
        sep.kind = DockMenuRow::Separator;
        rows << sep;
    }
    DockMenuRow remove;
    remove.id = it.zone == QLatin1String("metrics") ? (QStringLiteral("metric-hide:") + it.itemId) : QStringLiteral("zone-remove");
    remove.text = it.zone == QLatin1String("metrics") ? QObject::tr("Hide from Dock") : QObject::tr("Remove from Dock");
    remove.accessible = QObject::tr("Remove %1 from the Dock").arg(it.name);
    rows << remove;
    return rows;
}

}  // namespace DockZoneItems

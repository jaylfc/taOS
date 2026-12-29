// SPDX-License-Identifier: AGPL-3.0-or-later
// How the model's rows are put in order: zone by zone (dockzones.h), or in the person's own order of sections
// (docksections.h), and where one island of the dock ends and the next begins.
#include "dockmodel.h"

#include <algorithm>

#include "dockzoneitems.h"

// The rows zone by zone, in the setting's order. A hidden Pinned zone sends its running apps to Open (they are still
// open); a hidden Open zone hides what only it would show.
QVector<DockItem> DockModel::byZone(QVector<DockItem> pinned, QVector<DockItem> open, QVector<DockItem> mins, const QStringList &metrics) const {
    const int p = DockZones::indexOf(m_zones, QStringLiteral("pinned"));
    const bool pinnedShown = p >= 0 && m_zones[p].show;
    // Notifications pinned as an app: that icon is the bell (it carries the badge) and the System item steps aside, so
    // the dock never shows two bells. With the Pinned zone hidden the System item is the only way in and stays.
    bool bellPinned = false;   // never while editing: each section in the dock is then on screen
    if (pinnedShown)
        for (DockItem &it : pinned)
            if (it.key == QLatin1String(kNotificationsApp)) { it.itemId = QStringLiteral("notifications"); it.badge = m_notifications; bellPinned = !m_editing; }
    // The Decisions app says how much waits, pinned or only running.
    for (QVector<DockItem> *items : {&pinned, &open})
        for (DockItem &it : *items)
            if (it.key == QLatin1String(kDecisionsApp)) { it.itemId = QStringLiteral("decisions"); it.badge = m_decisions; }
    bool appsInSystem = false;
    for (const DockZone &z : m_zones)
        if (z.id == QLatin1String("system") && z.items.contains(QLatin1String("apps"))) appsInSystem = true;
    bool launcherEmitted = appsInSystem;
    QVector<DockItem> out;
    for (const DockZone &z : m_zones) {
        if (!z.show) continue;
        if (z.id == QLatin1String("pinned")) {
            if (!launcherEmitted) {
                out << DockZoneItems::make(QStringLiteral("apps"), QStringLiteral("apps"), m_notifications, m_downloads, m_newestDownload);
                launcherEmitted = true;
            }
            for (DockItem &it : pinned) { it.zone = z.id; out << it; }
        } else if (z.id == QLatin1String("open")) {
            if (!launcherEmitted) {
                out << DockZoneItems::make(QStringLiteral("apps"), QStringLiteral("apps"), m_notifications, m_downloads, m_newestDownload);
                launcherEmitted = true;
            }
            if (!pinnedShown)
                for (DockItem &it : pinned) if (it.running) { it.zone = z.id; out << it; }
            for (DockItem &it : open) { it.zone = z.id; out << it; }
            for (DockItem &it : mins) { it.zone = z.id; out << it; }
        } else {
            // Measuring islands: agents, cpu, memory sit before status/pill; limits and disk sit after.
            if (z.id == QLatin1String("system")) {
                for (const QString &mid : {QStringLiteral("agents"), QStringLiteral("cpu"), QStringLiteral("memory")}) {
                    if (metrics.contains(mid))
                        out << DockZoneItems::make(QStringLiteral("metrics"), mid, m_notifications, m_downloads, m_newestDownload);
                }
            }
            for (const QString &id : z.items)
                if (!(bellPinned && id == QLatin1String("notifications")))
                    out << DockZoneItems::make(z.id, id, m_notifications, m_downloads, m_newestDownload);
            if (z.id == QLatin1String("system")) {
                for (const QString &mid : {QStringLiteral("limits"), QStringLiteral("disk")}) {
                    if (metrics.contains(mid))
                        out << DockZoneItems::make(QStringLiteral("metrics"), mid, m_notifications, m_downloads, m_newestDownload);
                }
            }
        }
    }
    return out;
}

static QString sectionOf(const DockItem &it) {
    if (it.kind == DockItem::Apps || it.zone == QLatin1String("pinned") || it.zone == QLatin1String("open")) return QStringLiteral("apps");
    return it.itemId;
}

QVector<DockItem> DockModel::compose(const QStringList &metrics) const {
    QVector<DockItem> out = byZone(m_pinnedRows, m_openRows, m_minRows, metrics);
    const bool own = !m_sections.isEmpty();
    for (DockItem &it : out) {
        const QString s = sectionOf(it);
        if (it.zone == QLatin1String("metrics")) it.island = QStringLiteral("metric:") + it.itemId;
        else if (own || it.itemId == QLatin1String("pill")) it.island = s;
        else if (it.zone == QLatin1String("apps") || it.zone == QLatin1String("pinned") || it.zone == QLatin1String("open"))
            it.island = QStringLiteral("apps");
        else it.island = it.zone;   // without an order of their own, a zone's neighbouring items share an island
    }
    if (!own) return out;
    // the launcher is always there, first in the apps section, whichever zone listed it
    int launcher = -1;
    for (int i = 0; i < out.size(); ++i) if (out[i].kind == DockItem::Apps) launcher = i;
    DockItem apps = launcher >= 0 ? out.takeAt(launcher)
                                  : DockZoneItems::make(QStringLiteral("apps"), QStringLiteral("apps"), m_notifications, m_downloads, m_newestDownload);
    apps.island = QStringLiteral("apps");
    out.prepend(apps);
    const auto rank = [this](const DockItem &it) { const int r = m_sections.indexOf(sectionOf(it)); return r < 0 ? m_sections.size() : r; };
    std::stable_sort(out.begin(), out.end(), [&](const DockItem &a, const DockItem &b) { return rank(a) < rank(b); });
    return out;
}

QVector<DockModel::ZoneRun> DockModel::runsOf(const QVector<DockItem> &items) {
    QVector<ZoneRun> runs;
    for (int i = 0; i < items.size(); ++i) {
        if (runs.isEmpty() || runs.last().zone != items[i].island) runs << ZoneRun{items[i].island, i, 0};
        ++runs.last().count;
    }
    return runs;
}

// Rows that only changed places are moved, not made again: the view keeps their items (and the one under a pointer).
void DockModel::apply(const QVector<DockItem> &out) {
    QStringList was, now;
    for (const DockItem &i : std::as_const(m_items)) was << i.key;
    for (const DockItem &i : out) now << i.key;
    QStringList a = was, b = now;
    std::sort(a.begin(), a.end());
    std::sort(b.begin(), b.end());
    if (a != b) {
        beginResetModel();
        m_items = out;
        endResetModel();
        return;
    }
    for (int i = 0; i < out.size(); ++i) {
        int from = i;
        while (m_items[from].key != out[i].key) ++from;
        if (from != i) {
            beginMoveRows({}, from, from, {}, i);
            m_items.move(from, i);
            endMoveRows();
        }
        if (!(m_items[i] == out[i])) {
            m_items[i] = out[i];
            emit dataChanged(index(i), index(i));
        }
    }
}

void DockModel::setLayoutPlan(const QVector<DockZone> &zones, const QStringList &sections, const QStringList &metrics) {
    if (zones == m_zones && sections == m_sections && metrics == m_visibleMetrics) return;
    m_zones = zones;
    m_sections = sections;
    m_visibleMetrics = metrics;
    rebuild();
}

// While the dock is being customised, windows that come and go wait: a rebuild would replace the items on screen.
void DockModel::setEditing(bool on) {
    if (on == m_editing) return;
    m_editing = on;
    if (!on && m_hasPending) { m_hasPending = false; setWindows(m_pending); }
    rebuild();
}

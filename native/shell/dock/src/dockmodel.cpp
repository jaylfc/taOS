// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockmodel.h"

#include <algorithm>
#include <QMap>

#include "dockzoneitems.h"
#include "location.h"

bool DockItem::operator==(const DockItem &o) const {
    return kind == o.kind && key == o.key && desktopId == o.desktopId && location == o.location && name == o.name && icon == o.icon && title == o.title
        && pinned == o.pinned && running == o.running && focused == o.focused && urgent == o.urgent && launching == o.launching
        && canNewWindow == o.canNewWindow && windows == o.windows && minimisedCount == o.minimisedCount && windowId == o.windowId
        && showLocationMark == o.showLocationMark && zone == o.zone && itemId == o.itemId && badge == o.badge && detail == o.detail;
}

DockModel::DockModel(QObject *parent) : QAbstractListModel(parent) {}

void DockModel::setIndex(const DesktopIndex *idx) { m_idx = idx; rebuild(); }
void DockModel::setPinned(const QStringList &ids) { m_pinned = ids; rebuild(); }

void DockModel::setLaunching(const QString &key, bool on) {
    if (on == m_launching.contains(key)) return;
    if (on) m_launching.insert(key); else m_launching.remove(key);
    rebuild();
}

void DockModel::setWindows(const QVector<WindowInfo> &w) {
    m_windows = w;
    // Focus order: drop vanished windows, put the focused one first, remember new ones (newest first).
    QVector<int> kept;
    for (int id : std::as_const(m_mru)) if (window(id)) kept << id;
    m_mru = kept;
    QVector<int> fresh;
    for (const WindowInfo &x : w) if (!m_mru.contains(x.id)) fresh << x.id;
    std::sort(fresh.begin(), fresh.end(), std::greater<int>());
    m_mru += fresh;
    for (const WindowInfo &x : w)
        if (x.focused) { m_mru.removeAll(x.id); m_mru.prepend(x.id); }
    rebuild();
}

const WindowInfo *DockModel::window(int id) const {
    for (const WindowInfo &w : m_windows) if (w.id == id) return &w;
    return nullptr;
}

QVector<int> DockModel::mruOf(const DockItem &it) const {
    QVector<int> r;
    for (int id : m_mru) if (it.windows.contains(id)) r << id;
    for (int id : it.windows) if (!r.contains(id)) r << id;
    return r;
}

void DockModel::rebuild() {
    // Group windows by application AND location: a host copy and an app-group copy of the same program
    // are two icons, never one folded by app id alone. The window's sandbox location (when the engine
    // reports one) picks which copy a window belongs to.
    struct Group { QVector<WindowInfo> w; QString appId; const DesktopEntry *e = nullptr; QString location; };
    QMap<QString, Group> groups;
    for (const WindowInfo &w : std::as_const(m_windows)) {
        const DesktopEntry *e = m_idx ? m_idx->matchWindowWithSandbox(w.appId, w.location) : nullptr;
        const QString location = e ? e->effectiveLocation() : w.location;
        // An unmatched window keeps its own location in the key, so two of them from different
        // locations do not fold together. An empty location keeps the plain "app:<id>" key.
        const QString key = e ? e->id
                              : (location.isEmpty() ? QStringLiteral("app:") + w.appId.toLower()
                                                    : QStringLiteral("app:") + w.appId.toLower() + QLatin1Char('|') + location);
        Group &g = groups[key];
        if (g.w.isEmpty()) { g.appId = w.appId; g.e = e; g.location = location; }
        g.w << w;
    }
    auto fill = [&](DockItem &it, const Group *g) {
        if (!g) return;
        it.running = !g->w.isEmpty();
        it.location = g->location;
        for (const WindowInfo &w : g->w) {
            it.windows << w.id;
            if (w.focused && !w.minimised) it.focused = true;
            if (w.urgent) it.urgent = true;
            if (w.minimised) ++it.minimisedCount;
        }
        std::sort(it.windows.begin(), it.windows.end());
    };

    QVector<DockItem> out;
    QSet<QString> used;
    for (const QString &id : std::as_const(m_pinned)) {
        const DesktopEntry *e = m_idx ? m_idx->byId(id) : nullptr;
        if (!e || used.contains(e->id)) continue;
        used.insert(e->id);
        DockItem it;
        it.key = it.desktopId = e->id;
        it.location = e->effectiveLocation();
        it.name = e->name;
        it.icon = e->icon;
        it.pinned = true;
        it.canNewWindow = e->newWindowAction() || !e->singleMainWindow;
        fill(it, groups.contains(e->id) ? &groups[e->id] : nullptr);
        out << it;
    }
    QVector<DockItem> extra;
    for (auto g = groups.constBegin(); g != groups.constEnd(); ++g) {
        if (used.contains(g.key())) continue;
        DockItem it;
        it.key = g.key();
        if (g->e) {
            it.desktopId = g->e->id;
            it.location = g->e->effectiveLocation();
            it.name = g->e->name;
            it.icon = g->e->icon;
            it.canNewWindow = g->e->newWindowAction() || !g->e->singleMainWindow;
        } else {
            it.name = g->appId;
            it.icon = g->appId;
            it.location = g->location;
        }
        fill(it, &*g);
        extra << it;
    }
    std::sort(extra.begin(), extra.end(), [](const DockItem &a, const DockItem &b) { return a.windows.first() < b.windows.first(); });
    const int pinnedN = out.size();
    out += extra;
    // The corner mark only when it disambiguates: an item whose name is shared by 2+ dock items
    // (host + app-group copies), or any non-host item. A solo host app gets no mark.
    {
        QHash<QString, int> nameCounts;
        for (const DockItem &it : std::as_const(out))
            if (it.kind == DockItem::App && !it.name.isEmpty()) nameCounts[it.name]++;
        for (DockItem &it : out) {
            if (it.kind != DockItem::App) continue;
            const taos::LocationInfo loc = taos::locationFrom(it.location, QString(), QString(), QString());
            if (loc.kind != taos::LocationKind::Host || nameCounts.value(it.name, 0) > 1) it.showLocationMark = true;
        }
    }
    // Launch pulse: ends as soon as the app has a window.
    QStringList cleared;
    for (DockItem &it : out) {
        if (m_launching.contains(it.key)) {
            if (it.running) cleared << it.key;
            else it.launching = true;
        }
    }
    for (const QString &k : std::as_const(cleared)) m_launching.remove(k);

    QVector<DockItem> mins;
    for (const WindowInfo &w : std::as_const(m_windows)) {
        if (!w.minimised) continue;
        const DesktopEntry *e = m_idx ? m_idx->matchWindowWithSandbox(w.appId, w.location) : nullptr;
        DockItem it;
        it.kind = DockItem::Minimised;
        it.key = QStringLiteral("win:%1").arg(w.id);
        it.windowId = w.id;
        it.title = w.title;
        it.name = e ? e->name : w.appId;
        it.icon = e ? e->icon : w.appId;
        it.desktopId = e ? e->id : QString();
        it.location = e ? e->effectiveLocation() : w.location;
        it.windows << w.id;
        it.running = true;
        it.minimisedCount = 1;
        mins << it;
    }
    std::sort(mins.begin(), mins.end(), [](const DockItem &a, const DockItem &b) { return a.windowId < b.windowId; });
    out = byZone(out.mid(0, pinnedN), out.mid(pinnedN), mins);

    bool sameKeys = out.size() == m_items.size();
    for (int i = 0; sameKeys && i < out.size(); ++i) sameKeys = out[i].key == m_items[i].key;
    const int oldCount = m_items.size();
    if (sameKeys) {
        for (int i = 0; i < out.size(); ++i) {
            if (out[i] == m_items[i]) continue;
            m_items[i] = out[i];
            emit dataChanged(index(i), index(i));
        }
    } else {
        beginResetModel();
        m_items = out;
        endResetModel();
    }
    const int pc = pinnedCount();
    if (!sameKeys || oldCount != m_items.size() || pc != m_lastPinned) { m_lastPinned = pc; emit countChanged(); }
    for (const QString &k : std::as_const(cleared)) emit launchCleared(k);
}

// The rows zone by zone, in the setting's order. A hidden Pinned zone sends its running apps to Open (they are still
// open); a hidden Open zone hides what only it would show.
QVector<DockItem> DockModel::byZone(QVector<DockItem> pinned, QVector<DockItem> open, QVector<DockItem> mins) const {
    const int p = DockZones::indexOf(m_zones, QStringLiteral("pinned"));
    const bool pinnedShown = p >= 0 && m_zones[p].show;
    // Notifications pinned as an app: that icon is the bell (it carries the badge) and the System item steps aside, so
    // the dock never shows two bells. With the Pinned zone hidden the System item is the only way in and stays.
    bool bellPinned = false;
    if (pinnedShown)
        for (DockItem &it : pinned)
            if (it.key == QLatin1String(kNotificationsApp)) { it.itemId = QStringLiteral("notifications"); it.badge = m_notifications; bellPinned = true; }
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
                    if (m_visibleMetrics.contains(mid))
                        out << DockZoneItems::make(QStringLiteral("metrics"), mid, m_notifications, m_downloads, m_newestDownload);
                }
            }
            for (const QString &id : z.items)
                if (!(bellPinned && id == QLatin1String("notifications")))
                    out << DockZoneItems::make(z.id, id, m_notifications, m_downloads, m_newestDownload);
            if (z.id == QLatin1String("system")) {
                for (const QString &mid : {QStringLiteral("limits"), QStringLiteral("disk")}) {
                    if (m_visibleMetrics.contains(mid))
                        out << DockZoneItems::make(QStringLiteral("metrics"), mid, m_notifications, m_downloads, m_newestDownload);
                }
            }
        }
    }
    return out;
}

void DockModel::setZones(const QVector<DockZone> &z) {
    if (z == m_zones) return;
    m_zones = z;
    rebuild();
}

void DockModel::setVisibleMetrics(const QStringList &ids) {
    if (ids == m_visibleMetrics) return;
    m_visibleMetrics = ids;
    rebuild();
}

void DockModel::setNotificationCount(int n) {
    if (n == m_notifications) return;
    m_notifications = n;
    rebuild();
}

void DockModel::setDecisionCount(int n) {
    if (n == m_decisions) return;
    m_decisions = n;
    rebuild();
}

void DockModel::setDownloads(int count, const QString &newest) {
    if (count == m_downloads && newest == m_newestDownload) return;
    m_downloads = count;
    m_newestDownload = newest;
    rebuild();
}

QVector<DockModel::ZoneRun> DockModel::zoneRuns() const {
    auto islandId = [](const DockItem &it) {
        if (it.zone == QLatin1String("metrics")) return QStringLiteral("metric:") + it.itemId;
        if (it.itemId == QLatin1String("pill")) return QStringLiteral("pill");
        if (it.zone == QLatin1String("apps") || it.zone == QLatin1String("pinned") || it.zone == QLatin1String("open"))
            return QStringLiteral("apps");
        return it.zone;
    };
    QVector<ZoneRun> runs;
    for (int i = 0; i < m_items.size(); ++i) {
        const QString id = islandId(m_items[i]);
        if (runs.isEmpty() || runs.last().zone != id) runs << ZoneRun{id, i, 0};
        ++runs.last().count;
    }
    return runs;
}

int DockModel::pinnedStart() const {
    for (int i = 0; i < m_items.size(); ++i) if (m_items[i].zone == QLatin1String("pinned")) return i;
    return -1;
}

int DockModel::pinnedCount() const {
    int n = 0;
    for (const DockItem &i : m_items) if (i.zone == QLatin1String("pinned")) ++n;
    return n;
}

int DockModel::rowForKey(const QString &key) const {
    for (int i = 0; i < m_items.size(); ++i) if (m_items[i].key == key) return i;
    return -1;
}

// The location's label ("This computer", the group, "Web", ...). Empty only when the location is unknown: a
// window that matches no entry and for which the engine reports none. Unknown is never shown as the host.
static QString locationLabel(const DockItem &it) {
    return it.location.isEmpty() ? QString() : taos::locationFromRaw(it.location).label;
}
static QString withLabel(const QString &s, const QString &label, const QString &format) {
    return label.isEmpty() ? s : s + format.arg(label);
}

QString DockModel::accessibleName(const DockItem &it) {
    if (it.kind == DockItem::Apps || it.kind == DockItem::System || it.kind == DockItem::Widget) return DockZoneItems::accessibleName(it);
    const QString label = locationLabel(it);
    if (it.kind == DockItem::Minimised)
        return QStringLiteral("%1, minimised window of %2").arg(it.title.isEmpty() ? it.name : it.title, withLabel(it.name, label, QStringLiteral(" (%1)")));
    QString s = withLabel(it.name, label, QStringLiteral(" (%1)"));
    if (!it.running) {
        s += it.launching ? QStringLiteral(", opening") : QStringLiteral(", not running");
    } else {
        const int n = it.windows.size();
        s += n == 1 ? QStringLiteral(", running, 1 window") : QStringLiteral(", running, %1 windows").arg(n);
        if (it.minimisedCount > 0) s += QStringLiteral(", %1 minimised").arg(it.minimisedCount);
        if (it.focused) s += QStringLiteral(", focused");
    }
    if (it.itemId == QLatin1String("notifications") && it.badge >= 0)   // the pinned Notifications app is the bell
        s += it.badge == 0 ? QStringLiteral(", none unread") : QStringLiteral(", %1 unread").arg(it.badge);
    if (it.itemId == QLatin1String("decisions") && it.badge >= 0)
        s += it.badge == 0 ? QStringLiteral(", nothing waiting") : QStringLiteral(", %1 waiting").arg(it.badge);
    return s;
}

QVariant DockModel::data(const QModelIndex &i, int role) const {
    if (!i.isValid() || i.row() < 0 || i.row() >= m_items.size()) return {};
    const DockItem &it = m_items[i.row()];
    switch (role) {
    case KindRole:
        switch (it.kind) {
        case DockItem::App: return QStringLiteral("app");
        case DockItem::Minimised: return QStringLiteral("minimised");
        case DockItem::Apps: return QStringLiteral("apps");
        case DockItem::System: return QStringLiteral("system");
        case DockItem::Widget: return QStringLiteral("widget");
        }
        return {};
    case KeyRole: return it.key;
    case NameRole: return it.name;
    case IconRole: return it.icon;
    case PinnedRole: return it.pinned;
    case RunningRole: return it.running;
    case FocusedRole: return it.focused;
    case UrgentRole: return it.urgent;
    case LaunchingRole: return it.launching;
    case WindowCountRole: return it.windows.size();
    case MinimisedCountRole: return it.minimisedCount;
    case AccessibleRole: return accessibleName(it);
    // The tip is two lines: the name (a minimised cell keeps its title), then where the app runs below it,
    // as the launcher pill names it. The location is empty only when unknown, and the tip is then one line.
    case TooltipRole: return it.kind == DockItem::Minimised && !it.title.isEmpty() ? it.title : it.name;
    case TooltipDetailRole: return it.kind == DockItem::App || it.kind == DockItem::Minimised ? locationLabel(it) : it.detail;
    case WindowIdRole: return it.windowId;
    case TitleRole: return it.title;
    case LocationRole: return it.location;
    case ShowLocationMarkRole: return it.showLocationMark;
    case ZoneRole: return it.zone;
    case ItemIdRole: return it.itemId;
    case BadgeRole: return it.badge;
    case RowRole: return i.row();
    case ZoneLabelRole: return DockZones::label(it.zone);
    default: return {};
    }
}

QHash<int, QByteArray> DockModel::roleNames() const {
    return {{KindRole, "kind"}, {KeyRole, "key"}, {NameRole, "name"}, {IconRole, "icon"}, {PinnedRole, "pinned"},
            {RunningRole, "running"}, {FocusedRole, "focused"}, {UrgentRole, "urgent"}, {LaunchingRole, "launching"},
            {WindowCountRole, "windowCount"}, {MinimisedCountRole, "minimisedCount"}, {AccessibleRole, "accessibleText"},
            {TooltipRole, "tooltip"}, {WindowIdRole, "windowId"}, {TitleRole, "title"}, {LocationRole, "location"},
            {ShowLocationMarkRole, "showLocationMark"}, {TooltipDetailRole, "tooltipDetail"}, {ZoneRole, "zone"},
            {ItemIdRole, "itemId"}, {BadgeRole, "badge"}, {RowRole, "row"}, {ZoneLabelRole, "zoneLabel"}};
}

DockAction DockModel::primaryAction(int row) const {
    DockAction a;
    if (row < 0 || row >= m_items.size()) return a;
    const DockItem &it = m_items[row];
    a.key = it.key;
    a.desktopId = it.desktopId;
    if (it.kind == DockItem::Apps || it.kind == DockItem::System || it.kind == DockItem::Widget) {
        if (!DockZoneItems::actionText(it.itemId).isEmpty()) { a.type = DockAction::System; a.item = it.itemId; }
        return a;
    }
    if (it.kind == DockItem::Minimised) { a.type = DockAction::Restore; a.windowId = it.windowId; return a; }
    if (it.windows.isEmpty()) {
        if (!it.desktopId.isEmpty() && !it.launching) a.type = DockAction::Launch;
        return a;
    }
    auto toward = [&](int id) {
        const WindowInfo *w = window(id);
        a.windowId = id;
        a.type = w && w->minimised ? DockAction::Restore : DockAction::Focus;
    };
    if (!it.focused) { toward(mruOf(it).first()); return a; }
    if (it.windows.size() == 1) { a.type = DockAction::Minimise; a.windowId = it.windows.first(); return a; }
    // Several windows and one has focus: cycle through them in a fixed order.
    int cur = 0;
    for (int i = 0; i < it.windows.size(); ++i) {
        const WindowInfo *w = window(it.windows[i]);
        if (w && w->focused && !w->minimised) { cur = i; break; }
    }
    toward(it.windows[(cur + 1) % it.windows.size()]);
    return a;
}

DockAction DockModel::middleAction(int row) const {
    DockAction a;
    if (row < 0 || row >= m_items.size()) return a;
    const DockItem &it = m_items[row];
    a.key = it.key;
    a.desktopId = it.desktopId;
    if (it.kind != DockItem::App || it.desktopId.isEmpty()) return a;
    if (it.windows.isEmpty()) { a.type = it.launching ? DockAction::None : DockAction::Launch; return a; }
    if (it.canNewWindow) a.type = DockAction::NewWindow;
    return a;
}

QStringList DockModel::pinnedAfterMove(int from, int to) const {
    QStringList shown;
    for (const DockItem &i : m_items) if (i.zone == QLatin1String("pinned")) shown << i.key;
    if (from < 0 || to < 0 || from >= shown.size() || to >= shown.size() || from == to) return m_pinned;
    shown.move(from, to);
    QStringList result = shown;
    for (const QString &id : m_pinned) if (!shown.contains(id) && !result.contains(id)) result << id;
    return result;
}

QStringList DockModel::pinnedWith(const QString &id) const {
    QStringList l = m_pinned;
    if (!l.contains(id)) l << id;
    return l;
}

QStringList DockModel::pinnedWithout(const QString &id) const {
    QStringList l = m_pinned;
    l.removeAll(id);
    return l;
}

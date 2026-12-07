// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockmodel.h"

#include <algorithm>
#include <QMap>

bool DockItem::operator==(const DockItem &o) const {
    return kind == o.kind && key == o.key && desktopId == o.desktopId && name == o.name && icon == o.icon && title == o.title
        && pinned == o.pinned && running == o.running && focused == o.focused && launching == o.launching
        && canNewWindow == o.canNewWindow && windows == o.windows && minimisedCount == o.minimisedCount && windowId == o.windowId
        && location == o.location;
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
    // Group windows by application identity (taosAppId / desktop file id).
    // Location is tracked per-group but the icon represents the app as a whole.
    struct Group { QVector<WindowInfo> w; QString appId; QString location; const DesktopEntry *e = nullptr; };
    QMap<QString, Group> groups;
    for (const WindowInfo &w : std::as_const(m_windows)) {
        const DesktopEntry *e = m_idx ? m_idx->matchWindow(w.appId) : nullptr;
        QString key;
        QString loc;
        if (e) {
            // Use the entry's own location to identify the group.
            // If the entry has a location, key is just the id; locations are collected separately.
            key = e->id;
            loc = e->location;
        } else {
            key = QStringLiteral("app:%1").arg(w.appId.toLower());
        }
        Group &g = groups[key];
        if (g.w.isEmpty()) { g.appId = key; g.e = e; }
        g.w << w;
        if (!loc.isEmpty() && !g.location.contains(loc)) g.location += (g.location.isEmpty() ? QString() : QStringLiteral(" ")) + loc;
    }
    auto fill = [&](DockItem &it, const Group *g) {
        if (!g) return;
        it.running = !g->w.isEmpty();
        for (const WindowInfo &w : g->w) {
            it.windows << w.id;
            if (w.focused && !w.minimised) it.focused = true;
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
        it.name = e->name;
        it.icon = e->icon;
        it.pinned = true;
        it.canNewWindow = e->newWindowAction() || !e->singleMainWindow;
        // Collect all locations for this app across all groups.
        QString allLoc;
        for (auto gg = groups.constBegin(); gg != groups.constEnd(); ++gg) {
            if (gg->appId == e->id && gg.location.isEmpty()) {
                // first location wins as the displayed one
                if (allLoc.isEmpty()) allLoc = gg->location;
            } else if (gg->appId == e->id && !gg->location.isEmpty()) {
                if (allLoc.isEmpty()) allLoc = gg->location;
                else allLoc += QStringLiteral(" ") + gg->location;
            }
        }
        it.location = allLoc;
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
            it.name = g->e->name;
            it.icon = g->e->icon;
            it.canNewWindow = g->e->newWindowAction() || !g->e->singleMainWindow;
        } else {
            it.name = g->appId;
            it.icon = g->appId;
        }
        // Collect locations for extra groups too
        QString allLoc;
        for (auto gg = groups.constBegin(); gg != groups.constEnd(); ++gg) {
            if (gg->appId == g->appId && gg.location.isEmpty()) {
                if (allLoc.isEmpty()) allLoc = gg->location;
            } else if (gg->appId == g->appId && !gg->location.isEmpty()) {
                if (allLoc.isEmpty()) allLoc = gg->location;
                else allLoc += QStringLiteral(" ") + gg->location;
            }
        }
        it.location = allLoc;
        fill(it, &*g);
        extra << it;
    }
    std::sort(extra.begin(), extra.end(), [](const DockItem &a, const DockItem &b) { return a.windows.first() < b.windows.first(); });
    out += extra;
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
        const DesktopEntry *e = m_idx ? m_idx->matchWindow(w.appId) : nullptr;
        DockItem it;
        it.kind = DockItem::Minimised;
        it.key = QStringLiteral("win:%1").arg(w.id);
        it.windowId = w.id;
        it.title = w.title;
        it.name = e ? e->name : w.appId;
        it.icon = e ? e->icon : w.appId;
        it.desktopId = e ? e->id : QString();
        it.windows << w.id;
        it.running = true;
        it.minimisedCount = 1;
        mins << it;
    }
    std::sort(mins.begin(), mins.end(), [](const DockItem &a, const DockItem &b) { return a.windowId < b.windowId; });
    if (!mins.isEmpty()) {
        DockItem sep;
        sep.kind = DockItem::Separator;
        sep.key = QStringLiteral("separator");
        out << sep;
        out += mins;
    }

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
    if (oldCount != m_items.size() || pc != m_lastPinned) { m_lastPinned = pc; emit countChanged(); }
    for (const QString &k : std::as_const(cleared)) emit launchCleared(k);
}

int DockModel::separatorCount() const {
    int n = 0;
    for (const DockItem &i : m_items) if (i.kind == DockItem::Separator) ++n;
    return n;
}

int DockModel::pinnedCount() const {
    int n = 0;
    for (const DockItem &i : m_items) if (i.kind == DockItem::App && i.pinned) ++n;
    return n;
}

int DockModel::rowForKey(const QString &key) const {
    for (int i = 0; i < m_items.size(); ++i) if (m_items[i].key == key) return i;
    return -1;
}

QString DockModel::accessibleName(const DockItem &it) {
    if (it.kind == DockItem::Separator) return {};
    if (it.kind == DockItem::Minimised)
        return QStringLiteral("%1, minimised window of %2").arg(it.title.isEmpty() ? it.name : it.title, it.name);
    QString s = it.name;
    if (!it.running) {
        s += it.launching ? QStringLiteral(", opening") : QStringLiteral(", not running");
    } else {
        const int n = it.windows.size();
        s += n == 1 ? QStringLiteral(", running, 1 window") : QStringLiteral(", running, %1 windows").arg(n);
        if (it.minimisedCount > 0) s += QStringLiteral(", %1 minimised").arg(it.minimisedCount);
        if (it.focused) s += QStringLiteral(", focused");
    }
    return s;
}

QVariant DockModel::data(const QModelIndex &i, int role) const {
    if (!i.isValid() || i.row() < 0 || i.row() >= m_items.size()) return {};
    const DockItem &it = m_items[i.row()];
    switch (role) {
    case KindRole: return it.kind == DockItem::App ? QStringLiteral("app") : it.kind == DockItem::Separator ? QStringLiteral("separator") : QStringLiteral("minimised");
    case KeyRole: return it.key;
    case NameRole: return it.name;
    case IconRole: return it.icon;
    case PinnedRole: return it.pinned;
    case RunningRole: return it.running;
    case FocusedRole: return it.focused;
    case LaunchingRole: return it.launching;
    case WindowCountRole: return it.windows.size();
    case MinimisedCountRole: return it.minimisedCount;
    case AccessibleRole: return accessibleName(it);
    case LocationRole: return it.location;
    case TooltipRole: return it.kind == DockItem::Minimised ? (it.title.isEmpty() ? it.name : it.title) : it.name;
    case WindowIdRole: return it.windowId;
    case TitleRole: return it.title;
    default: return {};
    }
}

QHash<int, QByteArray> DockModel::roleNames() const {
    return {{KindRole, "kind"}, {KeyRole, "key"}, {NameRole, "name"}, {IconRole, "icon"}, {PinnedRole, "pinned"},
            {RunningRole, "running"}, {FocusedRole, "focused"}, {LaunchingRole, "launching"},
            {WindowCountRole, "windowCount"}, {MinimisedCountRole, "minimisedCount"}, {AccessibleRole, "accessibleText"},
            {LocationRole, "location"}, {TooltipRole, "tooltip"}, {WindowIdRole, "windowId"}, {TitleRole, "title"}};
}

DockAction DockModel::primaryAction(int row) const {
    DockAction a;
    if (row < 0 || row >= m_items.size()) return a;
    const DockItem &it = m_items[row];
    a.key = it.key;
    a.desktopId = it.desktopId;
    if (it.kind == DockItem::Separator) return a;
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

static DockMenuRow sep() { DockMenuRow r; r.kind = DockMenuRow::Separator; return r; }
static DockMenuRow entry(const QString &id, const QString &text, bool enabled = true, bool danger = false) {
    DockMenuRow r; r.id = id; r.text = text; r.enabled = enabled; r.danger = danger; return r;
}

// "1" is Space 1; a space the person named keeps its name.
static QString spaceLabel(const QString &name) {
    bool digits = !name.isEmpty();
    for (const QChar c : name) digits &= c.isDigit();
    return digits ? QObject::tr("Space %1").arg(name) : name;
}

QVector<DockMenuRow> DockModel::windowControlRows(int windowId) const {
    QVector<DockMenuRow> v;
    const WindowInfo *w = window(windowId);
    if (!w) return v;
    QString title = w->title;
    if (title.isEmpty())
        for (const DockItem &it : m_items) if (it.windows.contains(w->id) || it.windowId == w->id) { title = it.name; break; }
    const QString idn = QString::number(w->id);
    const bool maximised = w->fullSize;
    const bool canSize = !w->minimised;
    auto add = [&](const QString &id, const QString &text, const QString &verb, bool enabled = true, bool danger = false) -> DockMenuRow & {
        DockMenuRow r = entry(id + idn, text, enabled, danger);
        r.windowId = w->id;
        r.accessible = verb + QLatin1Char(' ') + title;
        v << r;
        return v.last();
    };
    add(QStringLiteral("window-min:"), w->minimised ? QObject::tr("Restore") : QObject::tr("Minimise"), w->minimised ? QStringLiteral("Restore") : QStringLiteral("Minimise"));
    add(QStringLiteral("window-full:"), maximised ? QObject::tr("Restore size") : QObject::tr("Maximise"), maximised ? QStringLiteral("Restore size of") : QStringLiteral("Maximise"), canSize);
    add(QStringLiteral("window-fs:"), w->fullscreen ? QObject::tr("Exit full screen") : QObject::tr("Full screen"), w->fullscreen ? QStringLiteral("Exit full screen of") : QStringLiteral("Full screen"), canSize);
    v << sep();
    add(QStringLiteral("window-bring:"), QObject::tr("Bring here"), QStringLiteral("Bring"));
    v.last().accessible = QStringLiteral("Bring ") + title + QStringLiteral(" here");
    // Tiled windows are sized by the layout; only a floating or full screen window has a size of its own to reset.
    add(QStringLiteral("window-reset:"), QObject::tr("Reset size"), QStringLiteral("Reset size of"), canSize && (w->floating || w->fullscreen));
    DockMenuRow &spaces = add(QStringLiteral("window-spaces:"), QObject::tr("Move to space"), QStringLiteral("Move to space"));
    spaces.accessible = QStringLiteral("Move ") + title + QStringLiteral(" to a space");
    for (const SpaceInfo &s : m_spaces) {
        DockMenuRow c = entry(QStringLiteral("window-space:%1:%2").arg(w->id).arg(s.name), spaceLabel(s.name), s.name != w->workspace);
        c.windowId = w->id;
        c.current = s.name == w->workspace;
        c.accessible = QStringLiteral("Move %1 to space %2").arg(title, s.name);
        spaces.children << c;
    }
    if (!spaces.children.isEmpty()) spaces.children << sep();
    DockMenuRow n = entry(QStringLiteral("window-newspace:") + idn, QObject::tr("New space"));
    n.windowId = w->id;
    n.accessible = QStringLiteral("Move ") + title + QStringLiteral(" to a new space");
    spaces.children << n;
    v << sep();
    add(QStringLiteral("window-close:"), QObject::tr("Close"), QStringLiteral("Close"), true, true);
    return v;
}

// Window rows: a title that focuses (or restores) the window, with the three actions inline.
QVector<DockMenuRow> DockModel::windowListFor(int row) const {
    QVector<DockMenuRow> rows;
    if (row < 0 || row >= m_items.size()) return rows;
    const DockItem &it = m_items[row];
    if (it.kind == DockItem::Separator) return rows;
    for (int id : it.windows) {
        const WindowInfo *w = window(id);
        if (!w) continue;
        const QString title = w->title.isEmpty() ? it.name : w->title;
        DockMenuRow r = entry(QStringLiteral("window:%1").arg(id), title);
        r.windowId = id;
        r.minimised = w->minimised;
        r.accessible = (w->minimised ? QStringLiteral("Restore ") : QStringLiteral("Show ")) + title;
        r.children = windowControlRows(id);
        rows << r;
    }
    return rows;
}

QVector<DockMenuRow> DockModel::menuFor(int row) const {
    QVector<DockMenuRow> rows;
    const bool onItem = row >= 0 && row < m_items.size() && m_items[row].kind != DockItem::Separator;
    if (onItem) {
        const DockItem &it = m_items[row];
        if (it.kind == DockItem::Minimised) {
            rows << entry(QStringLiteral("restore"), QStringLiteral("Restore"));
            rows.last().windowId = it.windowId;
            rows.last().accessible = QStringLiteral("Restore ") + it.name;
            rows << entry(QStringLiteral("close"), QStringLiteral("Close window"), true, true);
            rows.last().windowId = it.windowId;
            rows.last().accessible = QStringLiteral("Close ") + it.name;
        } else {
            if (it.windows.size() == 1) {
                // One window: its controls go straight at the top of the menu (and a title for a screen reader).
                rows += windowControlRows(it.windows.first());
            } else if (it.windows.size() > 1) {
                rows += windowListFor(row);
                bool anyUp = false;
                for (int id : it.windows) if (const WindowInfo *w = window(id)) anyUp |= !w->minimised;
                rows << sep();
                rows << entry(QStringLiteral("minimise-all"), QStringLiteral("Minimise all"), anyUp);
                rows.last().accessible = QStringLiteral("Minimise all ") + it.name;
            }
            if (!it.windows.isEmpty()) rows << sep();
            const DesktopEntry *e = m_idx && !it.desktopId.isEmpty() ? m_idx->byId(it.desktopId) : nullptr;
            if (e && e->newWindowAction()) rows << entry(QStringLiteral("new-window"), QStringLiteral("New window"));
            if (it.pinned) rows << entry(QStringLiteral("unpin"), QStringLiteral("Remove from Dock"));
            else rows << entry(QStringLiteral("pin"), QStringLiteral("Keep in Dock"), !it.desktopId.isEmpty());
            // 'Open from' submenu with every location
            if (!it.location.isEmpty()) {
                rows << sep();
                rows << entry(QStringLiteral("open-from"), QStringLiteral("Open from"));
                DockMenuRow &openFrom = rows.last();
                openFrom.children << sep();
                // Collect unique locations from windows
                QStringList locs;
                QStringList seen;
                for (int id : it.windows) {
                    const WindowInfo *w = window(id);
                    if (w && !w->appId.isEmpty()) {
                        const DesktopEntry *we = m_idx ? m_idx->matchWindow(w->appId) : nullptr;
                        if (we && !we->location.isEmpty() && !seen.contains(we->location)) {
                            seen << we->location;
                            locs << we->location;
                        }
                    }
                }
                // Also add from the item's collected location
                if (!locs.contains(it.location.section(' ', 0, 0))) {
                    locs << it.location.section(' ', 0, 0);
                }
                for (const QString &l : locs) {
                    DockMenuRow r = entry(QStringLiteral("open-from-%1").arg(l), QStringLiteral("Open from %1").arg(l));
                    r.accessible = QStringLiteral("Open from %1").arg(l);
                    r.id = QStringLiteral("open-from-%1").arg(l);
                    openFrom.children << r;
                }
            }
            // 'Show in Cluster' item (when Cluster app exists)
            if (it.appId == QStringLiteral("cluster") || it.name == QStringLiteral("Cluster")) {
                rows << sep();
                rows << entry(QStringLiteral("show-in-cluster"), QStringLiteral("Show in Cluster"));
                rows.last().accessible = QStringLiteral("Show in Cluster");
            }
            if (it.windows.size() > 1) {
                rows << entry(QStringLiteral("quit"), QStringLiteral("Close all (%1 windows)").arg(it.windows.size()), true, true);
                rows.last().accessible = QStringLiteral("Close all windows of ") + it.name;
            }
        }
        rows << sep();
    }
    rows << entry(QStringLiteral("settings"), QStringLiteral("Dock settings"));
    return rows;
}

QStringList DockModel::pinnedAfterMove(int from, int to) const {
    QStringList shown;
    for (const DockItem &i : m_items) if (i.kind == DockItem::App && i.pinned) shown << i.key;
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

// SPDX-License-Identifier: AGPL-3.0-or-later
// The dock model's menus: the window controls, the window list and the right-click menu of an item.
#include "dockmodel.h"
#include "dockzoneitems.h"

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

// An item's own menu. It never carries the dock's options (those live on the empty-dock menu, DockStripMenu, and in
// Settings): an app icon's menu is about the app.
QVector<DockMenuRow> DockModel::menuFor(int row) const {
    QVector<DockMenuRow> rows;
    if (row >= 0 && row < m_items.size()) {
        const DockItem &it = m_items[row];
        if (it.kind == DockItem::Apps || it.kind == DockItem::System || it.kind == DockItem::Widget) {
            return DockZoneItems::menu(it);
        } else if (it.kind == DockItem::Minimised) {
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
            // Offered when the launcher file has a New Window action, or when the app is running and allows several
            // windows (kitty, foot): launch() then starts it again from its Exec line, which opens another window.
            if (e && (e->newWindowAction() || (!it.windows.isEmpty() && it.canNewWindow)))
                rows << entry(QStringLiteral("new-window"), QStringLiteral("New window"));
            if (it.pinned) rows << entry(QStringLiteral("unpin"), QStringLiteral("Remove from Dock"));
            else rows << entry(QStringLiteral("pin"), QStringLiteral("Keep in Dock"), !it.desktopId.isEmpty());
            if (it.windows.size() > 1) {
                rows << entry(QStringLiteral("quit"), QStringLiteral("Close all (%1 windows)").arg(it.windows.size()), true, true);
                rows.last().accessible = QStringLiteral("Close all windows of ") + it.name;
            }
        }
    }
    return rows;
}

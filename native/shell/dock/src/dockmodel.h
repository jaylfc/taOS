// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QAbstractListModel>
#include <QSet>
#include <QVector>

#include "desktopentry.h"
#include "dockzones.h"
#include "windowinfo.h"

// The Notifications app's desktop id: pinned, it stands in for the System zone's Notifications item.
constexpr const char *kNotificationsApp = "my.taos.notifications";
constexpr const char *kDecisionsApp = "my.taos.decisions";   // its icon carries the number of things waiting

struct DockItem {
    // Apps: the app chooser (a system item of its own kind, so faces can draw it as the way in). System: search,
    // overview, notifications. Widget: a Custom zone item (downloads, clock).
    enum Kind { App, Minimised, Apps, System, Widget };
    Kind kind = App;
    QString zone;             // system | pinned | open | custom
    QString island;           // the piece of the dock it is drawn in (one per section once the person has an order)
    QString itemId;           // Apps, System, Widget: the item id ("search", "downloads", ...)
    int badge = -1;           // a count to show (notifications, downloads); -1 when unknown, never shown as 0
    QString detail;           // Widget/System: a second tip line (the newest download, "3 unread")
    QString key;              // desktop id; "app:<app_id>" for a window without an entry; "win:<id>" for a minimised window;
                              // "system:<id>" and "custom:<id>" for the zone items
    QString desktopId;        // empty when there is no .desktop entry
    QString location;         // X-taOS-Location of this item's app ("host", "app-group:<name>", ...); empty when there is none
    bool showLocationMark = false;   // the corner mark is worth showing: a duplicated name or a non-host item
    QString name, icon, title;
    bool pinned = false, running = false, focused = false, urgent = false, launching = false;
    bool canNewWindow = false;   // a second window can be asked for (an action, or an app that allows several)
    QVector<int> windows;     // every window of the app, minimised ones included, by id
    int minimisedCount = 0;
    int windowId = 0;         // Minimised: its window
    bool operator==(const DockItem &o) const;
};

// What a click decided.
struct DockAction {
    enum Type { None, Launch, Focus, Restore, Minimise, NewWindow, CloseAll, CloseWindow, System } type = None;
    int windowId = 0;
    QString desktopId, key;
    QString item;             // System: the zone item to run (apps, search, overview, notifications, downloads, clock)
    bool operator==(const DockAction &o) const { return type == o.type && windowId == o.windowId && desktopId == o.desktopId && item == o.item; }
};

struct DockMenuRow {
    enum Kind { Entry, Separator } kind = Entry;
    QString id;               // window:<id> window-min:<id> window-full:<id> window-fs:<id> window-bring:<id> window-reset:<id> window-spaces:<id>
                              // window-space:<id>:<space> window-newspace:<id> window-close:<id> minimise-all new-window pin unpin quit restore close
                              // item-open zone-remove (a zone item); the strip's own menu: see dockstripmenu.h
    QString text;
    QString accessible;       // the name a screen reader gets (defaults to text)
    QVector<DockMenuRow> children;   // a submenu: a window's controls (several windows), the spaces to move it to
    int windowId = 0;
    bool enabled = true, danger = false, minimised = false;
    bool current = false;     // a space: this is where the window is now (shown ticked); a switch or choice: on
    bool checkable = false;   // a switch or a choice: `current` is its state, the row stays in the normal text colour
};

// The dock's content, derived ONLY from four inputs: the zone setting, the pinned list, the installed applications
// and the compositor's window list (minimised windows included). Rows run zone by zone in the setting's order (a hidden
// or empty zone has no rows): System, then Pinned, then Open (running apps that are not pinned, then minimised
// windows), then Custom. Two live readouts come from outside (the notification count, the downloads folder). Nothing about minimised windows is
// kept here, so a restarted dock shows exactly what the compositor says. The only memory is cosmetic:
// the focus order (which window "most recent" means) and the launch pulse.
class DockModel : public QAbstractListModel {
    Q_OBJECT
    Q_PROPERTY(int count READ rowCount NOTIFY countChanged)
    Q_PROPERTY(int pinnedCount READ pinnedCount NOTIFY countChanged)
    Q_PROPERTY(int pinnedStart READ pinnedStart NOTIFY countChanged)
public:
    enum Role { KindRole = Qt::UserRole + 1, KeyRole, NameRole, IconRole, PinnedRole, RunningRole, FocusedRole, UrgentRole, LaunchingRole,
                WindowCountRole, MinimisedCountRole, AccessibleRole, TooltipRole, WindowIdRole, TitleRole, LocationRole,
                ShowLocationMarkRole, TooltipDetailRole,   // TooltipDetailRole: the tip's second line, the location
                ZoneRole, ItemIdRole, BadgeRole, RowRole, ZoneLabelRole, IslandRole };
    struct ZoneRun { QString zone; int first = 0; int count = 0; };
    explicit DockModel(QObject *parent = nullptr);

    void setZones(const QVector<DockZone> &zones);
    void setVisibleMetrics(const QStringList &ids);
    void setSections(const QStringList &order);             // empty: the zones' order (dockmodel_compose.cpp)
    void setLayoutPlan(const QVector<DockZone> &zones, const QStringList &sections, const QStringList &metrics);
    void setEditing(bool on);
    bool editing() const { return m_editing; }
    // The rows as they would be with these measuring islands, and the islands of a list of rows; nothing changes.
    QVector<DockItem> compose(const QStringList &metrics) const;
    static QVector<ZoneRun> runsOf(const QVector<DockItem> &items);
    QStringList visibleMetrics() const { return m_visibleMetrics; }
    void setNotificationCount(int n);                       // -1: unknown
    void setDecisionCount(int n);                           // -1: unknown
    void setDownloads(int count, const QString &newest);   // count -1: unknown
    QVector<ZoneRun> zoneRuns() const { return runsOf(m_items); }   // the islands that have rows, in order
    int pinnedStart() const;                               // the first pinned row; -1 when none is shown

    void setIndex(const DesktopIndex *idx);
    void setPinned(const QStringList &ids);
    void setWindows(const QVector<WindowInfo> &w);
    void setMinimiseIntoIcon(bool on);
    void setLaunching(const QString &key, bool on);
    // The spaces the engine reports (for "Move to space"); the window's own space is ticked.
    void setSpaces(const QVector<SpaceInfo> &spaces) { m_spaces = spaces; }
    const QVector<SpaceInfo> &spaces() const { return m_spaces; }
    bool launching(const QString &key) const { return m_launching.contains(key); }

    int rowCount(const QModelIndex &p = {}) const override { return p.isValid() ? 0 : m_items.size(); }
    QVariant data(const QModelIndex &i, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    const QVector<DockItem> &items() const { return m_items; }
    const QVector<WindowInfo> &windows() const { return m_windows; }
    const WindowInfo *window(int id) const;
    int pinnedCount() const;                   // pinned rows shown
    int rowForKey(const QString &key) const;

    // Click semantics (the state machine). `middle` is the middle button.
    DockAction primaryAction(int row) const;
    DockAction middleAction(int row) const;
    QVector<DockMenuRow> menuFor(int row) const;        // right click on an item (the strip's own menu: DockStripMenu)
    QVector<DockMenuRow> windowListFor(int row) const;  // long press
    // The window controls, one list for every menu: the single-window menu, the submenu of each window of an app with
    // several, and the Workbench taskbar button's menu. Minimise or Restore, Maximise or Restore size, Full screen or
    // Exit full screen, Bring here, Reset size, Move to space (a submenu), Close.
    QVector<DockMenuRow> windowControlRows(int windowId) const;
    // The pinned list after dragging row `from` to row `to` (both pinned rows); hidden ids keep their place at the end.
    QStringList pinnedAfterMove(int from, int to) const;
    // Pinned list with `id` added (end) or removed.
    QStringList pinnedWith(const QString &id) const;
    QStringList pinnedWithout(const QString &id) const;
    QStringList pinnedList() const { return m_pinned; }

    static QString accessibleName(const DockItem &it);

signals:
    void countChanged();
    void launchCleared(const QString &key);

private:
    void rebuild();
    QVector<DockItem> byZone(QVector<DockItem> pinned, QVector<DockItem> open, QVector<DockItem> mins, const QStringList &metrics) const;
    void apply(const QVector<DockItem> &out);
    QVector<DockItem> m_pinnedRows, m_openRows, m_minRows;
    QStringList m_sections;
    bool m_editing = false, m_hasPending = false;
    QVector<WindowInfo> m_pending;
    QVector<int> mruOf(const DockItem &it) const;
    QStringList m_pinned;
    const DesktopIndex *m_idx = nullptr;
    QVector<WindowInfo> m_windows;
    bool m_minimiseIntoIcon = false;
    QVector<int> m_minOrder;   // window ids in order of minimising, most recent last
    QVector<DockItem> m_items;
    int m_lastPinned = -1;
    QVector<int> m_mru;                         // window ids, most recent first (cosmetic memory only)
    QSet<QString> m_launching;
    QVector<SpaceInfo> m_spaces;
    QVector<DockZone> m_zones = DockZones::defaults();
    QStringList m_visibleMetrics;
    int m_notifications = -1;
    int m_decisions = -1;
    int m_downloads = -1;
    QString m_newestDownload;
};

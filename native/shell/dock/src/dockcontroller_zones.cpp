// SPDX-License-Identifier: AGPL-3.0-or-later
// The zones part of the dock controller: the zone geometry the view draws from, the System and Custom items' actions,
// and the dock's own menu (the only menu with the dock's options).
#include "dockcontroller.h"

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QPointer>
#include <QStandardPaths>
#include <QVariantMap>
#include <cmath>
#include <cstdio>

#include "dockmetrics.h"
#include "dockstripmenu.h"
#include "docksections.h"
#include "mimeapps.h"
#include "pillclient.h"

void DockController::setThemeStyle(const QString &dockZones, bool cells) {
    if (dockZones == m_themeZones && cells == m_cells) return;
    m_themeZones = dockZones;
    m_cells = cells;
    relayout();
}

void DockController::setStatusIndicators(bool bluetoothOn, bool batteryPresent) {
    if (m_statusBtOn == bluetoothOn && m_statusBatteryPresent == batteryPresent) return;
    m_statusBtOn = bluetoothOn;
    m_statusBatteryPresent = batteryPresent;
    relayout();
}

void DockController::setPillGeometry(int widthPx, bool expanded, int expandedHeightPx) {
    const int clamped = std::max(150, widthPx);
    if (m_pillWidthPx == clamped && m_pillExpanded == expanded && m_pillHeightPx == expandedHeightPx) return;
    m_pillWidthPx = clamped;
    m_pillExpanded = expanded;
    m_pillHeightPx = expandedHeightPx;
    relayout();
}

void DockController::attachPill(PillClient *pill) {
    if (!pill) return;
    auto sync = [this, pill] {
        const QString k = pill->kind();
        int w = 166;
        bool exp = false;
        int h = 64;
        if (pill->cardShown()) {
            // The open card: music (when there is a player) over the timer row, 8 px around and between.
            w = 440;
            h = pill->media().isEmpty() ? 68 : 188;
            exp = true;
        } else if (k == QLatin1String("volume") || k == QLatin1String("brightness")) {
            w = 264;
        } else if (k == QLatin1String("code")) {
            w = 220;
        } else if (k == QLatin1String("notification")) {
            const int chars = std::max(pill->title().size(), pill->body().size());
            w = std::clamp(132 + chars * 7, 220, 420);
        } else if (k == QLatin1String("question")) {
            const int textChars = std::max(pill->title().size(), pill->body().size());
            const int actCount = pill->actions().size();
            w = std::clamp(150 + textChars * 7 + actCount * 96, 360, 560);
            exp = true;
        } else if (k == QLatin1String("media")) {
            // cover, title over artist, bars, as wide as the words ask within limits
            const int chars = std::max(pill->media().value(QStringLiteral("title")).toString().size(),
                                       pill->media().value(QStringLiteral("artist")).toString().size());
            w = pill->locked() ? 220 : std::clamp(125 + chars * 6, 200, 270);
        } else if (k == QLatin1String("timer") || k == QLatin1String("timer_end")) {
            w = 200;
        }
        setPillGeometry(w, exp, h);
    };
    connect(pill, &PillClient::changed, this, sync);
    m_openPillCard = [pill = QPointer(pill)] { if (pill) pill->setOpen(true); };
    sync();
}

void DockController::attachMetrics(DockMetrics *metrics) {
    m_metrics = metrics;
    if (!metrics) return;
    connect(metrics, &DockMetrics::availabilityChanged, this, &DockController::relayout);
    relayout();
}

QVariantList DockController::zoneRects() const {
    QVariantList l;
    const QVector<DockModel::ZoneRun> runs = m_model.zoneRuns();
    for (int i = 0; i < m_layout.zoneRects.size() && i < runs.size(); ++i) {
        const QRect &r = m_layout.zoneRects[i];
        l << QVariantMap{{QStringLiteral("zone"), runs[i].zone}, {QStringLiteral("label"), DockZones::label(runs[i].zone)},
                         {QStringLiteral("x"), r.x()}, {QStringLiteral("y"), r.y()}, {QStringLiteral("width"), r.width()},
                         {QStringLiteral("height"), r.height()}, {QStringLiteral("first"), runs[i].first}, {QStringLiteral("count"), runs[i].count}};
    }
    return l;
}

QVariantList DockController::itemSlots() const {
    QVariantList l;
    for (const QPoint &p : m_layout.itemSlots) l << QVariantMap{{QStringLiteral("main"), p.x()}, {QStringLiteral("length"), p.y()}};
    return l;
}

QVariantList DockController::dividers() const {
    QVariantList l;
    for (int d : m_layout.dividers) l << d;
    return l;
}

// Overview: $TAOS_DOCK_OVERVIEW_CMD when set (argv split on spaces, no shell); in a KWin session KWin's own Overview
// through its global shortcut; else the sway session's taos-overview.
static void showOverview(const std::function<void(const QString &, const QStringList &)> &spawn) {
    const QString custom = qEnvironmentVariable("TAOS_DOCK_OVERVIEW_CMD");
    if (!custom.isEmpty()) {
        QStringList argv = custom.split(QLatin1Char(' '), Qt::SkipEmptyParts);
        const QString prog = argv.takeFirst();
        spawn(prog, argv);
        return;
    }
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (bus.isConnected() && bus.interface() && bus.interface()->isServiceRegistered(QStringLiteral("org.kde.kglobalaccel"))
        && bus.interface()->isServiceRegistered(QStringLiteral("org.kde.KWin"))) {
        QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("org.kde.kglobalaccel"), QStringLiteral("/component/kwin"),
                                                        QStringLiteral("org.kde.kglobalaccel.Component"), QStringLiteral("invokeShortcut"));
        m << QStringLiteral("Overview");
        bus.asyncCall(m);
        return;
    }
    spawn(QStringLiteral("taos-overview"), {QStringLiteral("overview")});
}

void DockController::runSystemItem(const QString &id) {
    if (m_editing) return;
    const QString launcher = qEnvironmentVariable("TAOS_LAUNCHER_CMD", QStringLiteral("taos-launcher"));
    if (id == QLatin1String("apps")) {
        m_spawn(launcher, {QStringLiteral("toggle")});
    } else if (id == QLatin1String("search")) {
        m_spawn(launcher, {QStringLiteral("show")});   // the launcher opens with its search field focused
    } else if (id == QLatin1String("overview")) {
        showOverview(m_spawn);
    } else if (id == QLatin1String("notifications")) {
        // The Notifications app: its window when it is open, else start it.
        const int r = m_model.rowForKey(QLatin1String(kNotificationsApp));
        if (r >= 0) perform(m_model.primaryAction(r));
        else launch(QLatin1String(kNotificationsApp), false);
    } else if (id == QLatin1String("downloads")) {
        openFiles(QStandardPaths::writableLocation(QStandardPaths::DownloadLocation));
    } else if (id == QLatin1String("status") || id == QLatin1String("agents")) {
        const QPointF anchor = anchorOf(id == QLatin1String("agents") ? QStringLiteral("metrics:agents") : QStringLiteral("system:status"));
        if (id == QLatin1String("agents")) openAgents(anchor.x(), anchor.y());
        else emit quickSettingsRequested(anchor.x(), anchor.y(), QString());
    } else if (id == QLatin1String("limits")) {
        const QPointF anchor = anchorOf(QStringLiteral("metrics:limits"));
        openLimits(anchor.x(), anchor.y());
    } else if (id == QLatin1String("cpu") || id == QLatin1String("memory")) {
        openActivityApp();
    } else if (id == QLatin1String("disk")) {
        openFiles();
    }
}

// The middle of an item on the strip, in surface coordinates; the strip's middle when it is not there.
QPointF DockController::anchorOf(const QString &key) const {
    const int row = m_model.rowForKey(key);
    if (row < 0 || row >= m_layout.itemSlots.size()) return m_layout.strip.center();
    const QPoint slot = m_layout.itemSlots[row];
    if (m_layout.vertical) return QPointF(m_layout.strip.center().x(), m_layout.strip.y() + slot.x() + slot.y() / 2.0);
    return QPointF(m_layout.strip.x() + slot.x() + slot.y() / 2.0, m_layout.strip.center().y());
}

void DockController::openActivityApp() {
    const int r = m_model.rowForKey(QStringLiteral("my.taos.dashboard"));
    if (r >= 0) perform(m_model.primaryAction(r));
    else launch(QStringLiteral("my.taos.dashboard"), false);
}

// taOS Files when it is there, else the person's file manager; never whatever else claims folders (a text editor).
void DockController::openFiles(const QString &folder) {
    QString id = QStringLiteral("my.taos.files");
    if (!m_index.byId(id)) {
        id = MimeApps::fileManager();
        if (id.endsWith(QLatin1String(".desktop"))) id.chop(8);
    }
    const DesktopEntry *e = id.isEmpty() ? nullptr : m_index.byId(id);
    QString prog;
    QStringList args;
    if (!e || !Desktop::commandLine(e->exec, &prog, &args)) {
        QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.Notifications"), QStringLiteral("/org/freedesktop/Notifications"),
                                                        QStringLiteral("org.freedesktop.Notifications"), QStringLiteral("Notify"));
        m.setArguments({tr("Dock"), quint32(0), QString(), tr("No file manager is installed"), tr("Get one from the Store."), QStringList(), QVariantMap(), -1});
        QDBusConnection::sessionBus().asyncCall(m);
        return;
    }
    if (!folder.isEmpty()) {
        m_spawn(prog, args << folder);
        return;
    }
    const int r = m_model.rowForKey(id);
    if (r >= 0) perform(m_model.primaryAction(r));
    else launch(id, false);
}

void DockController::openDecisionsApp() {
    const int r = m_model.rowForKey(QStringLiteral("my.taos.decisions"));
    if (r >= 0) activate(r);
    else launch(QStringLiteral("my.taos.decisions"), false);
}

void DockController::openNotificationsApp() { runSystemItem(QStringLiteral("notifications")); }

void DockController::openAgentsApp() {
    const int r = m_model.rowForKey(QStringLiteral("my.taos.agents"));
    if (r >= 0) perform(m_model.primaryAction(r));
    else launch(QStringLiteral("my.taos.agents"), false);
}

bool DockController::activateKey(const QString &key) {
    const int r = m_model.rowForKey(key);
    // The agents and AI limits panels open even while their island is away (nothing to show, or no answer).
    if (r < 0 && key == QLatin1String("metrics:agents")) { runSystemItem(QStringLiteral("agents")); return true; }
    if (r < 0 && key == QLatin1String("metrics:limits")) { runSystemItem(QStringLiteral("limits")); return true; }
    if (r < 0) return false;
    activate(r);
    return true;
}

void DockController::openStripMenu(qreal x, qreal y) {
    if (m_editing) return;
    showMenu([this] { return DockStripMenu::rows(m_settings.config(), DockZones::effectiveStyle(QStringLiteral("theme"), m_themeZones, m_cells)); },
             x, y, -1);
}

bool DockController::invokeZoneRow(const DockMenuRow &r, int row) {
    if (r.id == QLatin1String("overview")) {
        runSystemItem(QStringLiteral("overview"));
        return true;
    }
    if (r.id.startsWith(QLatin1String("zone-toggle:")) || r.id.startsWith(QLatin1String("dock-set:"))) {
        DockConfig c = m_settings.config();
        QString e;
        if (DockStripMenu::apply(r.id, &c, &e)) m_settings.replace(c);
        else fprintf(stderr, "taos-dock: %s\n", qPrintable(e));
        return true;
    }
    const DockItem *it = row >= 0 && row < m_model.items().size() ? &m_model.items()[row] : nullptr;
    if (r.id == QLatin1String("item-open") && it) {
        perform(m_model.primaryAction(row));
        return true;
    }
    if (r.id.startsWith(QLatin1String("metric-hide:"))) {
        m_settings.setMetricShown(r.id.mid(12), false);
        return true;
    }
    if (r.id == QLatin1String("zone-remove") && it) {
        DockConfig c = m_settings.config();
        QString e;
        if (DockZones::removeItem(&c.zones, it->zone, it->itemId, &e)) { c.zonesSet = true; m_settings.replace(c); }
        else fprintf(stderr, "taos-dock: %s\n", qPrintable(e));
        return true;
    }
    return false;
}

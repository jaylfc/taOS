// SPDX-License-Identifier: AGPL-3.0-or-later
// The zones part of the dock controller: the zone geometry the view draws from, the System and Custom items' actions,
// and the dock's own menu (the only menu with the dock's options).
#include "dockcontroller.h"

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QStandardPaths>
#include <QVariantMap>
#include <cmath>
#include <cstdio>

#include "dockmetrics.h"
#include "dockstripmenu.h"
#include "pillclient.h"

// The pill's width follows the dock, but only half as far below 28 px: its text stops at 10 px and needs the room.
static double pillScale(double k) { return std::max(k, (k + 1) / 2); }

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
    sync();
}

void DockController::attachMetrics(DockMetrics *metrics) {
    m_metrics = metrics;
    if (!metrics) return;
    connect(metrics, &DockMetrics::availabilityChanged, this, &DockController::relayout);
    relayout();
}

namespace {
int halvesForPx(int px, int nominalCell, bool vertical) {
    return vertical ? 2 : std::max(2, (px * 2 + nominalCell - 1) / nominalCell);
}

int dockItemHalves(const QString &iid, int statusHalves, int agentsSquares, bool agentsCompact,
                   int nominalCell, bool vertical) {
    // the island widths are drawn for a 32 px cell (a 28 px icon)
    const auto wide = [&](int px) { return halvesForPx(int(std::lround(px * nominalCell / 32.0)), nominalCell, vertical); };
    if (iid == QLatin1String("clock")) return 3;
    if (iid == QLatin1String("status")) return statusHalves;
    if (iid == QLatin1String("agents")) {
        return wide(agentsCompact ? 28 : (110 + agentsSquares * 12));
    }
    if (iid == QLatin1String("cpu")) return wide(122);
    if (iid == QLatin1String("memory")) return wide(132);
    if (iid == QLatin1String("limits")) return wide(26);
    if (iid == QLatin1String("disk")) return wide(112);
    return 2;
}
}  // namespace

// Fold order of DESIGN.md section 6 when the horizontal row does not fit the output width:
// disk, processor (cpu), memory, AI limits (limits), agents to icon-only, then the dock's own shrink rule.
// The pill and status islands never fold.
// Works out the fitting list from zone lengths FIRST without touching the model, then sets the model ONCE
// (and DockModel::setVisibleMetrics is a no-op when the list did not change, so unchanged relayouts emit no modelReset).
void DockController::syncMetricsFold() {
    if (m_inMetricFold) return;
    m_inMetricFold = true;
    const QStringList hidden = m_settings.config().hiddenMetrics;
    QStringList want;
    if (m_metrics) {
        for (const QString &id : {QStringLiteral("agents"), QStringLiteral("cpu"), QStringLiteral("memory"),
                                  QStringLiteral("limits"), QStringLiteral("disk")}) {
            if (m_metrics->isAvailable(id) && !hidden.contains(id)) want << id;
        }
    }
    const bool vertical = m_settings.position() == QLatin1String("left") || m_settings.position() == QLatin1String("right");
    bool compact = false;
    if (vertical || want.isEmpty()) {
        m_agentsCompact = false;
        m_model.setVisibleMetrics(want);
        m_inMetricFold = false;
        return;
    }

    const int nominalIcon = m_settings.sizePx();
    const double kn = nominalIcon / 28.0;   // fixed widths below are for a 28 px icon
    const int nominalCell = int(std::lround(nominalIcon * 32.0 / 28.0));
    const int nominalCross = int(std::lround(nominalIcon * 20.0 / 28.0)) * 2;
    const int avail = m_output.width() - 16 - 40;   // screen width minus margins and side shadow room
    const QString style = DockZones::effectiveStyle(m_settings.zoneStyle(), m_themeZones, m_cells);
    const int statusReqPx = int(std::lround((92 + (m_statusBtOn ? 28 : 0) + (m_statusBatteryPresent ? 62 : 0)) * kn));
    const int statusHalves = std::max(3, halvesForPx(statusReqPx, nominalCell, false));
    const int agentsSquares = m_metrics ? std::min(int(m_metrics->agentStates().size()), DockMetrics::kMaxAgentSquares) : 0;

    // Precompute non-metric zone runs from the current model once so probing never mutates m_model.
    const auto &items = m_model.items();
    const QVector<DockModel::ZoneRun> runs = m_model.zoneRuns();
    QVector<QVector<int>> beforeMetrics;
    QVector<QVector<int>> afterMetrics;
    int pillIdxInAfter = -1;
    bool seenPostMetrics = false;
    for (const DockModel::ZoneRun &run : runs) {
        if (run.zone.startsWith(QLatin1String("metric:"))) continue;
        QVector<int> lengths;
        for (int i = run.first; i < run.first + run.count; ++i) {
            lengths << dockItemHalves(items[i].itemId, statusHalves, agentsSquares, false, nominalCell, false);
        }
        if (run.zone == QLatin1String("status") || run.zone == QLatin1String("pill") || seenPostMetrics) {
            seenPostMetrics = true;
            if (run.zone == QLatin1String("pill")) pillIdxInAfter = afterMetrics.size();
            afterMetrics << lengths;
        } else {
            beforeMetrics << lengths;
        }
    }

    auto fitsAtNominal = [&](const QStringList &candidate, bool isCompact) {
        LayoutInput probe;
        probe.position = m_settings.position();
        probe.attached = m_settings.attached();
        probe.autohide = effectiveAutohide();
        probe.size = QString::number(nominalIcon);
        probe.magnify = m_settings.magnify();
        probe.magnifyLevel = m_settings.magnifyLevel();
        probe.gap = DockLayout::resolveGap(m_settings.gap());
        probe.output = m_output;
        probe.zoneStyle = m_cells ? QStringLiteral("cells") : style;
        probe.pillWidthPx = m_pillExpanded ? m_pillWidthPx : int(std::lround(m_pillWidthPx * pillScale(kn)));
        probe.pillExtraCross = m_pillExpanded ? std::max(0, m_pillHeightPx - nominalCross) : 0;
        probe.zones = beforeMetrics;
        for (const QString &mid : candidate)
            probe.zones << QVector<int>{dockItemHalves(mid, statusHalves, agentsSquares, isCompact, nominalCell, false)};
        probe.roundZoneIndex = candidate.contains(QStringLiteral("limits"))
            ? beforeMetrics.size() + candidate.indexOf(QStringLiteral("limits")) : -1;
        probe.pillZoneIndex = (pillIdxInAfter >= 0) ? (probe.zones.size() + pillIdxInAfter) : -1;
        for (const QVector<int> &z : afterMetrics)
            probe.zones << z;
        if (probe.zones.isEmpty()) probe.zones << QVector<int>{};
        const Layout lay = DockLayout::compute(probe);
        return lay.iconSize == nominalIcon && lay.stripMain <= avail;
    };

    if (!fitsAtNominal(want, false)) {
        const QStringList foldOrder = {QStringLiteral("disk"), QStringLiteral("cpu"),
                                       QStringLiteral("memory"), QStringLiteral("limits")};
        for (const QString &drop : foldOrder) {
            if (!want.contains(drop)) continue;
            want.removeAll(drop);
            if (fitsAtNominal(want, false)) break;
        }
        if (!fitsAtNominal(want, false) && want.contains(QStringLiteral("agents"))) {
            compact = true;
        }
    }

    m_agentsCompact = compact;
    m_model.setVisibleMetrics(want);
    m_inMetricFold = false;
}

// The rows' lengths, zone by zone, in half cells: a clock is a cell and a half wide on a horizontal strip,
// and the status and measuring islands size in half-cells to fit their visible indicators.
void DockController::zoneInput(LayoutInput *in) {
    const QString style = DockZones::effectiveStyle(m_settings.zoneStyle(), m_themeZones, m_cells);
    m_zoneStyle = style;
    in->zoneStyle = m_cells ? QStringLiteral("cells") : style;
    const bool vertical = m_settings.position() == QLatin1String("left") || m_settings.position() == QLatin1String("right");
    const int nominalIcon = m_settings.sizePx();
    const double kn = nominalIcon / 28.0;   // fixed widths below are for a 28 px icon
    const int nominalCell = int(std::lround(nominalIcon * 32.0 / 28.0));
    const int nominalCross = int(std::lround(nominalIcon * 20.0 / 28.0)) * 2;
    const int statusReqPx = int(std::lround((92 + (m_statusBtOn ? 28 : 0) + (m_statusBatteryPresent ? 62 : 0)) * kn));
    const int statusHalves = vertical ? 2 : std::max(3, halvesForPx(statusReqPx, nominalCell, vertical));
    const int agentsSquares = m_metrics ? std::min(int(m_metrics->agentStates().size()), DockMetrics::kMaxAgentSquares) : 0;
    const auto &items = m_model.items();
    in->pillZoneIndex = -1;
    in->roundZoneIndex = -1;
    in->pillWidthPx = m_pillExpanded ? m_pillWidthPx : int(std::lround(m_pillWidthPx * pillScale(kn)));   // the open card is a panel: as drawn
    in->pillExtraCross = (!vertical && m_pillExpanded) ? std::max(0, m_pillHeightPx - nominalCross) : 0;
    const QVector<DockModel::ZoneRun> runs = m_model.zoneRuns();
    for (int zi = 0; zi < runs.size(); ++zi) {
        const DockModel::ZoneRun &run = runs[zi];
        if (run.zone == QLatin1String("pill")) in->pillZoneIndex = zi;
        if (run.zone == QLatin1String("metric:limits")) in->roundZoneIndex = zi;   // the AI limits ring sits in a circle
        QVector<int> lengths;
        for (int i = run.first; i < run.first + run.count; ++i) {
            lengths << dockItemHalves(items[i].itemId, statusHalves, agentsSquares, m_agentsCompact, nominalCell, vertical);
        }
        in->zones << lengths;
    }
    if (in->zones.isEmpty()) in->zones << QVector<int>{};   // every zone hidden: an empty strip, still a place to right click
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
        m_spawn(QStringLiteral("xdg-open"), {QStandardPaths::writableLocation(QStandardPaths::DownloadLocation)});
    } else if (id == QLatin1String("status")) {
        QPointF anchor = m_layout.strip.center();
        const int row = m_model.rowForKey(QStringLiteral("system:status"));
        if (row >= 0 && row < m_layout.itemSlots.size()) {
            const QPoint slot = m_layout.itemSlots[row];
            if (m_layout.vertical) {
                anchor = QPointF(m_layout.strip.center().x(), m_layout.strip.y() + slot.x() + slot.y() / 2.0);
            } else {
                anchor = QPointF(m_layout.strip.x() + slot.x() + slot.y() / 2.0, m_layout.strip.center().y());
            }
        }
        emit quickSettingsRequested(anchor.x(), anchor.y(), QString());
    } else if (id == QLatin1String("agents")) {
        const int r = m_model.rowForKey(QStringLiteral("my.taos.agents"));
        if (r >= 0) perform(m_model.primaryAction(r));
        else launch(QStringLiteral("my.taos.agents"), false);
    } else if (id == QLatin1String("cpu") || id == QLatin1String("memory") || id == QLatin1String("limits") || id == QLatin1String("disk")) {
        const int r = m_model.rowForKey(QStringLiteral("my.taos.dashboard"));
        if (r >= 0) perform(m_model.primaryAction(r));
        else launch(QStringLiteral("my.taos.dashboard"), false);
    }
}

bool DockController::activateKey(const QString &key) {
    const int r = m_model.rowForKey(key);
    if (r < 0) return false;
    activate(r);
    return true;
}

void DockController::openStripMenu(qreal x, qreal y) {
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

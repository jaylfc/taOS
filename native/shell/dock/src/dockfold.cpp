// SPDX-License-Identifier: AGPL-3.0-or-later
// The dock controller's islands: how long each item is along the strip, and which measuring islands fold away when
// the row is too long for the screen. Both work from the model's islands, so they follow any order of sections.
#include "dockcontroller.h"

#include <cmath>

#include "dockmetrics.h"
#include "docksections.h"

// The pill's width follows the dock, but only half as far below 28 px: its text stops at 10 px and needs the room.
static double pillScale(double k) { return std::max(k, (k + 1) / 2); }

namespace {
int halvesForPx(int px, int nominalCell, bool vertical) {
    return vertical ? 2 : std::max(2, (px * 2 + nominalCell - 1) / nominalCell);
}

int dockItemHalves(const QString &iid, int statusHalves, int agentsSquares, bool agentsCompact,
                   int nominalCell, bool vertical, int limitsPx) {
    // the island widths are drawn for a 32 px cell (a 28 px icon)
    const auto wide = [&](int px) { return halvesForPx(int(std::lround(px * nominalCell / 32.0)), nominalCell, vertical); };
    if (iid == QLatin1String("clock")) return 3;
    if (iid == QLatin1String("status")) return statusHalves;
    if (iid == QLatin1String("agents")) {
        return wide(agentsCompact ? 28 : (110 + agentsSquares * 12));
    }
    if (iid == QLatin1String("cpu")) return wide(122);
    if (iid == QLatin1String("memory")) return wide(132);
    if (iid == QLatin1String("limits")) return wide(limitsPx);
    if (iid == QLatin1String("disk")) return wide(112);
    return 2;
}
}  // namespace

// The rows' lengths, island by island, in half cells: a clock is a cell and a half wide on a horizontal strip,
// and the status and measuring islands size in half-cells to fit their visible indicators.
void DockController::fillZones(LayoutInput *in, const QVector<DockItem> &items, bool agentsCompact) const {
    const bool vertical = m_settings.position() == QLatin1String("left") || m_settings.position() == QLatin1String("right");
    const int nominalIcon = m_settings.sizePx();
    const double kn = nominalIcon / 28.0;   // fixed widths below are for a 28 px icon
    const int nominalCell = int(std::lround(nominalIcon * 32.0 / 28.0));
    const int nominalCross = int(std::lround(nominalIcon * 20.0 / 28.0)) * 2;
    const int statusReqPx = int(std::lround((92 + (m_statusBtOn ? 28 : 0) + (m_statusBatteryPresent ? 62 : 0)) * kn));
    const int statusHalves = vertical ? 2 : std::max(3, halvesForPx(statusReqPx, nominalCell, vertical));
    const int agentsSquares = m_metrics ? std::min(int(m_metrics->agentStates().size()), DockMetrics::kMaxAgentSquares) : 0;
    // the AI limits island: rings (a side dock always), else as wide as its numbers or names
    const QString limitsStyle = vertical ? QStringLiteral("rings") : m_settings.config().limitsStyle;
    int limitsPx = 26;
    if (m_metrics && limitsStyle != QLatin1String("rings")) {
        const QStringList words = limitsStyle == QLatin1String("names") ? m_metrics->limitsNameLabels() : m_metrics->limitsNumberLabels();
        limitsPx = 24;
        for (const QString &w : words) limitsPx += int(std::lround(w.size() * 7.6)) + (limitsPx > 24 ? 14 : 0);
    }
    const bool expanded = m_pillExpanded && !m_editing;   // no open card while the dock is being customised
    in->pillZoneIndex = -1;
    in->roundZoneIndex = -1;
    in->pillWidthPx = expanded ? m_pillWidthPx : int(std::lround((m_pillExpanded ? 166 : m_pillWidthPx) * pillScale(kn)));
    in->pillExtraCross = (!vertical && expanded) ? std::max(0, m_pillHeightPx - nominalCross) : 0;
    in->zones.clear();
    const QVector<DockModel::ZoneRun> runs = DockModel::runsOf(items);
    for (int zi = 0; zi < runs.size(); ++zi) {
        const DockModel::ZoneRun &run = runs[zi];
        if (run.zone == QLatin1String("pill")) in->pillZoneIndex = zi;
        if (run.zone == QLatin1String("metric:limits") && limitsStyle == QLatin1String("rings")) in->roundZoneIndex = zi;   // the AI limits ring sits in a circle
        QVector<int> lengths;
        for (int i = run.first; i < run.first + run.count; ++i)
            lengths << dockItemHalves(items[i].itemId, statusHalves, agentsSquares, agentsCompact, nominalCell, vertical, limitsPx);
        in->zones << lengths;
    }
}

void DockController::zoneInput(LayoutInput *in) {
    const QString style = DockZones::effectiveStyle(m_settings.zoneStyle(), m_themeZones, m_cells);
    m_zoneStyle = style;
    in->zoneStyle = m_cells ? QStringLiteral("cells") : style;
    fillZones(in, m_model.items(), m_agentsCompact);
    if (in->zones.isEmpty()) in->zones << QVector<int>{};   // every zone hidden: an empty strip, still a place to right click
}

// Fold order of DESIGN.md section 6 when the horizontal row does not fit the output width:
// disk, processor (cpu), memory, AI limits (limits), agents to icon-only, then the dock's own shrink rule.
// The pill and status islands never fold. While the dock is being customised nothing folds and an island without a
// reading stays, so every section can be moved or removed; the icons shrink instead.
// Works out the fitting list from the composed rows FIRST without touching the model, then sets the model ONCE
// (and DockModel::setVisibleMetrics is a no-op when the list did not change, so unchanged relayouts emit no modelReset).
void DockController::syncMetricsFold() {
    if (m_inMetricFold) return;
    m_inMetricFold = true;
    QStringList want;
    if (m_metrics) {
        for (const QString &id : {QStringLiteral("agents"), QStringLiteral("cpu"), QStringLiteral("memory"),
                                  QStringLiteral("limits"), QStringLiteral("disk")}) {
            if ((m_editing || m_metrics->isAvailable(id)) && !m_settings.config().hiddenMetrics.contains(id)) want << id;
        }
    }
    const bool vertical = m_settings.position() == QLatin1String("left") || m_settings.position() == QLatin1String("right");
    bool compact = false;
    if (vertical || want.isEmpty() || m_editing) {
        m_agentsCompact = false;
        m_model.setVisibleMetrics(want);
        m_inMetricFold = false;
        return;
    }

    const int nominalIcon = m_settings.sizePx();
    const int avail = m_output.width() - 16 - 40;   // screen width minus margins and side shadow room
    const QString style = DockZones::effectiveStyle(m_settings.zoneStyle(), m_themeZones, m_cells);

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
        fillZones(&probe, m_model.compose(candidate), isCompact);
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

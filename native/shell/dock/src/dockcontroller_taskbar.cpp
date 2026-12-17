// SPDX-License-Identifier: AGPL-3.0-or-later
// The taskbar face of the dock controller (layout.dock "taskbar").
#include "dockcontroller.h"

#include <QVariantMap>

void DockController::taskbarStart() {
    m_spawn(qEnvironmentVariable("TAOS_LAUNCHER_CMD", QStringLiteral("taos-launcher")), {QStringLiteral("toggle")});
}

void DockController::taskbarActivate(int id) {
    const int p = m_taskbar.positionOf(id);
    if (p < 0) return;
    const TaskbarButton &b = m_taskbar.buttons()[p];
    if (b.minimised) m_engine->restore(id);
    else if (b.focused) m_engine->minimise(id);
    else m_engine->focus(id);
}

static DockMenuRow windowRow(const QString &id, const QString &text, int win, bool danger = false) {
    DockMenuRow r;
    r.id = id;
    r.text = text;
    r.windowId = win;
    r.danger = danger;
    return r;
}

void DockController::taskbarMenu(int id, qreal x, qreal y) {
    const int p = m_taskbar.positionOf(id);
    if (p < 0) return;
    // The same window controls as the dock's menu (one builder), after a Show for a window that is up.
    showMenu([this, id] {
        QVector<DockMenuRow> rows;
        const int p = m_taskbar.positionOf(id);
        if (p >= 0 && !m_taskbar.buttons()[p].minimised) {
            rows << windowRow(QStringLiteral("window:%1").arg(id), tr("Show"), id);
            DockMenuRow sep;
            sep.kind = DockMenuRow::Separator;
            rows << sep;
        }
        return rows + m_model.windowControlRows(id);
    }, x, y, -1);
}

void DockController::taskbarOverflowMenu(int first, int visible, qreal x, qreal y) {
    m_menu.clear();
    const auto &bs = m_taskbar.buttons();
    for (int i = 0; i < bs.size(); ++i) {
        if (i >= first && i < first + visible) continue;
        DockMenuRow r = windowRow(QStringLiteral("window:%1").arg(bs[i].id), bs[i].title, bs[i].id);
        r.minimised = bs[i].minimised;
        m_menu << r;
    }
    if (m_menu.isEmpty()) return;
    m_menuBuild = nullptr;
    m_menuRow = -1;
    m_menuRows = toVariant(m_menu);
    m_menuOpen = true;
    emit menuRowsChanged();
    emit menuRequested(x, y, -1);
}

QVariantMap DockController::taskbarLayout(int available, int minW, int maxW, int gap, int moreW) const {
    const TaskbarLayout::Result r = TaskbarLayout::compute(available, m_taskbar.rowCount(), m_taskbar.focusedPosition(), minW, maxW, gap, moreW);
    return {{QStringLiteral("buttonWidth"), r.buttonWidth}, {QStringLiteral("first"), r.first},
            {QStringLiteral("visible"), r.visible}, {QStringLiteral("hidden"), r.hidden}};
}

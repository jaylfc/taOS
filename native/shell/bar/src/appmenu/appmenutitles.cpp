// SPDX-License-Identifier: AGPL-3.0-or-later
// The titles and rows of AppMenuController: the app's own menus and the bar's Window menu among them.
#include "appmenucontroller.h"

#include "dbusmenuclient.h"
#include "menurows.h"
#include "windowactions.h"
#include "windowmenu.h"

namespace {
constexpr int kMaxTitles = 24;
constexpr int kMaxTitleChars = 40;
constexpr int kOwn = -2;  // no menu of the app's behind this title
}  // namespace

void AppMenuController::setWindowActions(WindowActions *actions) {
    m_actions = actions;
    connect(actions, &WindowActions::changed, this, &AppMenuController::rebuild);
    actions->watch(m_uuid);
}

void AppMenuController::rebuild() {
    if (m_uuid.isEmpty()) return;
    QStringList titles;
    QList<int> ids;
    if (m_client) {
        const QList<MenuModel::Item> top = m_client->model()->rows(0);
        for (const MenuModel::Item &item : top) {
            const QString text = appinfo::plain(item.label, kMaxTitleChars);
            if (!item.visible || item.isSeparator || text.isEmpty()) continue;
            titles << text;
            ids << item.id;
            if (titles.size() >= kMaxTitles) break;
        }
    }
    int at = -1;
    if (m_actions && m_actions->state(m_uuid)) {
        const QString window = tr("Window");
        for (int i = 0; i < titles.size() && at < 0; ++i)
            if (titles.at(i).compare(window, Qt::CaseInsensitive) == 0) at = i;
        if (at < 0) {
            at = titles.size();
            // Before Help, which stays last.
            if (at > 0 && titles.last().compare(tr("Help"), Qt::CaseInsensitive) == 0) --at;
            titles.insert(at, window);
            ids.insert(at, kOwn);
        }
    }
    ++m_revision;
    if (titles != m_titles || ids != m_titleIds || at != m_windowAt) {
        m_titles = titles;
        m_titleIds = ids;
        m_windowAt = at;
        emit changed();
    }
    emit rowsChanged();
}

QVariantList AppMenuController::ownWindowRows() const {
    if (!m_actions || m_uuid.isEmpty()) return {};
    const auto state = m_actions->state(m_uuid);
    if (!state) return {};
    return WindowMenu::rows(*state, m_windows->desktops(), m_actions->screens(), m_output);
}

QVariantList AppMenuController::rows(int menu) const {
    if (menu == -1) return appRows();
    if (menu < 0 || menu >= m_titleIds.size()) return {};
    const int id = m_titleIds.at(menu);
    QVariantList app;
    if (m_client && id != kOwn && !(menu == m_windowAt && m_taos)) app = menurows::below(*m_client->model(), id);
    if (menu != m_windowAt) return app;
    const QVariantList own = ownWindowRows();
    if (app.isEmpty()) return own;
    app << QVariantMap{{QStringLiteral("separator"), true}};
    return app + own;
}

void AppMenuController::aboutToShow(int menu) {
    if (menu == -1)
        for (const auto &other : m_others) other->aboutToShow(0);
    if (!m_client || menu < 0 || menu >= m_titleIds.size() || m_titleIds.at(menu) == kOwn) return;
    m_client->aboutToShow(m_titleIds.at(menu));
}

bool AppMenuController::pressWindowRow(const QString &id) {
    return m_actions && WindowMenu::press(*m_actions, m_uuid, ownWindowRows(), id);
}

// SPDX-License-Identifier: AGPL-3.0-or-later
// What the board does when the list of projects changes from the Settings page. Kept here, beside the page that
// needs it. BoardEngine::refresh() reads the cards of the open project, never the list of projects.
#include <QDateTime>
#include <QJsonArray>

#include "boardcache.h"
#include "boardengine.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

void BoardEngine::reloadProjects() { fetchProjects(); }

void BoardEngine::leaveProject(const QString &id)
{
    QList<ProjectModel::Row> rows = m_projects.rows();
    qsizetype at = 0;
    while (at < rows.size() && rows[at].id != id)
        ++at;
    if (at < rows.size()) {
        rows.removeAt(at);
        m_projects.setRows(rows);
    }
    if (m_lastProject == id)
        m_lastProject.clear();
    if (m_projectId == id) {
        if (!rows.isEmpty()) {
            selectProject(rows[qMin(at, rows.size() - 1)].id);
        } else {
            closeStream();
            ++m_gen; // replies about the project that is gone are dropped
            m_cards.clear();
            m_pending.clear();
            m_cardRev.clear();
            m_selected.clear();
            m_comments.clear();
            m_checklist.clear();
            m_activity.clear();
            m_ancestry.clear();
            m_error.clear();
            m_projectId.clear();
            m_loaded = false;
            m_loading = false;
            // the next start must not look for it
            BoardCache::write(u"_last"_s, QJsonArray(), double(QDateTime::currentSecsSinceEpoch()));
            Q_EMIT projectChanged();
            Q_EMIT selectedChanged();
            Q_EMIT detailChanged();
            setState(u"noprojects"_s);
            rebuild();
        }
    }
    fetchProjects();
}

} // namespace Taos::ProjectsApp

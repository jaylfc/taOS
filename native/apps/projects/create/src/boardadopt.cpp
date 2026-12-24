// SPDX-License-Identifier: AGPL-3.0-or-later
// The board takes up a project this person has just made: it goes into the list and is opened at once, so it
// is on screen even if the list cannot be read again just then. Kept here, beside the form that needs it.
#include "boardengine.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

void BoardEngine::adoptProject(const QVariantMap &project)
{
    ProjectModel::Row row;
    row.id = project.value(u"id"_s).toString();
    if (row.id.isEmpty())
        return;
    row.name = project.value(u"name"_s).toString();
    row.slug = project.value(u"slug"_s).toString();
    row.status = project.value(u"status"_s).toString();
    QList<ProjectModel::Row> rows = m_projects.rows();
    rows << row;
    m_projects.setRows(rows);
    selectProject(row.id);
    fetchProjects();
}

} // namespace Taos::ProjectsApp

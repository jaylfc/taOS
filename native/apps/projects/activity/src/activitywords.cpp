// SPDX-License-Identifier: AGPL-3.0-or-later
#include "activitywords.h"

namespace Taos::ProjectsApp::Activity {

/// Turn an unknown kind into plain words: dots become spaces, multiple spaces
/// collapse, leading/trailing spaces are trimmed. Never raw data, never an id.
QString kindFallback(QStringView kind)
{
    QString s = kind.toString();
    s.replace(QLatin1String("."), QLatin1String(" "));
    QString result;
    bool lastWasSpace = false;
    for (const QChar &ch : s) {
        if (ch == QLatin1Char(' ')) {
            if (!lastWasSpace) {
                result.append(QLatin1Char(' '));
                lastWasSpace = true;
            }
        } else {
            result.append(ch);
            lastWasSpace = false;
        }
    }
    int start = 0;
    while (start < result.size() && result[start] == QLatin1Char(' ')) ++start;
    int end = result.size() - 1;
    while (end >= start && result[end] == QLatin1Char(' ')) --end;
    if (start > end)
        return {};
    return result.mid(start, end - start + 1);
}

const QMap<QString, QString>& kindMap()
{
    static const QMap<QString, QString> map = []() {
        QMap<QString, QString> m;
        // Project lifecycle
        m.insert(QLatin1String("project.created"),        QLatin1String("Project created"));
        m.insert(QLatin1String("project.updated"),        QLatin1String("Project updated"));
        m.insert(QLatin1String("project.settings.updated"), QLatin1String("Project settings updated"));
        m.insert(QLatin1String("project.archived"),       QLatin1String("Project archived"));
        m.insert(QLatin1String("project.deleted"),        QLatin1String("Project deleted"));
        // Membership
        m.insert(QLatin1String("member.added"),           QLatin1String("Member added"));
        m.insert(QLatin1String("member.removed"),         QLatin1String("Member removed"));
        m.insert(QLatin1String("member.grants_revoked"),  QLatin1String("Member grants revoked"));
        // Board governance
        m.insert(QLatin1String("project.lead_changed"),   QLatin1String("Project lead changed"));
        // Task lifecycle
        m.insert(QLatin1String("task.created"),           QLatin1String("Task created"));
        m.insert(QLatin1String("task.claimed"),           QLatin1String("Task claimed"));
        m.insert(QLatin1String("task.claimable"),         QLatin1String("Task marked claimable"));
        m.insert(QLatin1String("task.closed"),            QLatin1String("Task closed"));
        m.insert(QLatin1String("task.qmd_index_failed"),  QLatin1String("Task indexing failed"));
        m.insert(QLatin1String("task.reopened"),          QLatin1String("Task reopened"));
        m.insert(QLatin1String("task.unquarantined"),     QLatin1String("Task unquarantined"));
        // Checklist
        m.insert(QLatin1String("checklist.item.created"), QLatin1String("Checklist item created"));
        // Elements
        m.insert(QLatin1String("element.created"),        QLatin1String("Element created"));
        m.insert(QLatin1String("element.updated"),        QLatin1String("Element updated"));
        m.insert(QLatin1String("element.archived"),       QLatin1String("Element archived"));
        m.insert(QLatin1String("element.deleted"),        QLatin1String("Element deleted"));
        // Lists
        m.insert(QLatin1String("list.created"),           QLatin1String("List created"));
        m.insert(QLatin1String("list.deleted"),           QLatin1String("List deleted"));
        m.insert(QLatin1String("list.updated"),           QLatin1String("List updated"));
        // List entries
        m.insert(QLatin1String("entry.created"),          QLatin1String("Entry created"));
        m.insert(QLatin1String("entry.deleted"),          QLatin1String("Entry deleted"));
        m.insert(QLatin1String("entry.reordered"),        QLatin1String("Entry reordered"));
        m.insert(QLatin1String("entry.updated"),          QLatin1String("Entry updated"));
        return m;
    }();
    return map;
}

QString kindToWord(QStringView kind)
{
    QString k = kind.toString();
    const QMap<QString, QString> &map = kindMap();
    auto it = map.find(k);
    if (it != map.end())
        return it.value();
    // Unknown kind: dots turned into spaces, plain words, never raw data.
    return kindFallback(kind);
}

} // namespace Taos::ProjectsApp::Activity

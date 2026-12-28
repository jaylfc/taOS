// SPDX-License-Identifier: AGPL-3.0-or-later
#include "activitywords.h"

#include <QCoreApplication>
#include <QHash>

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

namespace {
struct Forms { const char *titled; const char *bare; };   // %1 the person, %2 the card's title

#define S(x) QT_TRANSLATE_NOOP("ActivityWords", x)
const QHash<QString, Forms> &sentences()
{
    static const QHash<QString, Forms> map{
        {QStringLiteral("project.created"),          {nullptr, S("%1 created the project")}},
        {QStringLiteral("project.updated"),          {nullptr, S("%1 updated the project")}},
        {QStringLiteral("project.settings.updated"), {nullptr, S("%1 changed the project settings")}},
        {QStringLiteral("project.archived"),         {nullptr, S("%1 archived the project")}},
        {QStringLiteral("project.deleted"),          {nullptr, S("%1 deleted the project")}},
        {QStringLiteral("project.lead_changed"),     {nullptr, S("%1 changed the project lead")}},
        {QStringLiteral("member.added"),             {nullptr, S("%1 added a member")}},
        {QStringLiteral("member.removed"),           {nullptr, S("%1 removed a member")}},
        {QStringLiteral("member.grants_revoked"),    {nullptr, S("%1 revoked a member's grants")}},
        {QStringLiteral("task.created"),             {S("%1 created %2"), S("%1 created a card")}},
        {QStringLiteral("task.claimed"),             {S("%1 claimed %2"), S("%1 claimed a card")}},
        {QStringLiteral("task.claimable"),           {S("%1 marked %2 claimable"), S("%1 marked a card claimable")}},
        {QStringLiteral("task.closed"),              {S("%1 closed %2"), S("%1 closed a card")}},
        {QStringLiteral("task.reopened"),            {S("%1 reopened %2"), S("%1 reopened a card")}},
        {QStringLiteral("task.unquarantined"),       {S("%1 released %2 from quarantine"), S("%1 released a card from quarantine")}},
        {QStringLiteral("checklist.item.created"),   {S("%1 added a checklist item to %2"), S("%1 added a checklist item")}},
        {QStringLiteral("element.created"),          {nullptr, S("%1 created an element")}},
        {QStringLiteral("element.updated"),          {nullptr, S("%1 updated an element")}},
        {QStringLiteral("element.archived"),         {nullptr, S("%1 archived an element")}},
        {QStringLiteral("element.deleted"),          {nullptr, S("%1 deleted an element")}},
        {QStringLiteral("list.created"),             {nullptr, S("%1 created a list")}},
        {QStringLiteral("list.updated"),             {nullptr, S("%1 updated a list")}},
        {QStringLiteral("list.deleted"),             {nullptr, S("%1 deleted a list")}},
        {QStringLiteral("entry.created"),            {nullptr, S("%1 added a list entry")}},
        {QStringLiteral("entry.updated"),            {nullptr, S("%1 updated a list entry")}},
        {QStringLiteral("entry.reordered"),          {nullptr, S("%1 reordered a list")}},
        {QStringLiteral("entry.deleted"),            {nullptr, S("%1 deleted a list entry")}},
    };
    return map;
}
#undef S
} // namespace

QString sentence(const QString &name, QStringView kind, const QString &title)
{
    const Forms forms = sentences().value(kind.toString(), {nullptr, nullptr});
    if (!title.isEmpty() && forms.titled)
        return QCoreApplication::translate("ActivityWords", forms.titled).arg(name, title);
    if (forms.bare)
        return QCoreApplication::translate("ActivityWords", forms.bare).arg(name);
    const QString label = kindToWord(kind);
    return title.isEmpty() ? QStringLiteral("%1 %2").arg(name, label) : QStringLiteral("%1 %2 %3").arg(name, label, title);
}

} // namespace Taos::ProjectsApp::Activity

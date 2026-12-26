// SPDX-License-Identifier: AGPL-3.0-or-later
#include "listorder.h"

#include <QJsonObject>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp::ListOrder {

namespace {
int indexOfImpl(const QVariantList &rows, const QString &id)
{
    for (int i = 0; i < rows.size(); ++i)
        if (rows.at(i).toMap().value(u"id"_s).toString() == id)
            return i;
    return -1;
}
} // namespace

int indexOf(const QVariantList &rows, const QString &entryId) { return indexOfImpl(rows, entryId); }

QVariantList moveOne(const QVariantList &stored, const QString &entryId, bool up)
{
    QVariantList out = stored;
    const int i = indexOfImpl(out, entryId);
    if (i < 0)
        return out;
    const int j = up ? i - 1 : i + 1;
    if (j < 0 || j >= out.size())
        return out;
    const QVariant moved = out.at(i);
    out.removeAt(i);
    out.insert(j, moved);
    return out;
}

QVariantList visible(const QVariantList &stored, const QString &filterStatus, bool hideDone)
{
    QVariantList out;
    for (const QVariant &v : stored) {
        const QVariantMap row = v.toMap();
        if (row.value(u"pending"_s).toBool())
            continue;   // a row still on its way is shown until it answers
        const bool done = row.value(u"done"_s).toBool();
        const bool statusOk = filterStatus == u"all"_s || row.value(u"status"_s).toString() == filterStatus;
        if (done && hideDone)
            continue;
        if (!statusOk)
            continue;
        out << v;
    }
    return out;
}

int hiddenCount(const QVariantList &stored, const QString &filterStatus, bool hideDone)
{
    int hidden = 0;
    for (const QVariant &v : stored) {
        const QVariantMap row = v.toMap();
        if (row.value(u"pending"_s).toBool())
            continue;
        const bool done = row.value(u"done"_s).toBool();
        const bool statusOk = filterStatus == u"all"_s || row.value(u"status"_s).toString() == filterStatus;
        if ((done && hideDone) || !statusOk)
            ++hidden;
    }
    return hidden;
}

const QStringList kStatuses{u"all"_s, u"new"_s, u"seen"_s, u"actioned"_s, u"discuss"_s};

bool setFilterStatus(FilterStore &store, QHash<QString, QPair<QString, bool>> &perProject, const QString &projectId, const QString &status)
{
    if (!kStatuses.contains(status))
        return false;
    store.status = status;
    store.save(perProject, projectId);
    return true;
}

bool setHideDone(FilterStore &store, QHash<QString, QPair<QString, bool>> &perProject, const QString &projectId, bool hide)
{
    store.hideDone = hide;
    store.save(perProject, projectId);
    return true;
}

QJsonArray body(const QVariantList &ordered)
{
    QJsonArray out;
    for (int i = 0; i < ordered.size(); ++i)
        out.append(QJsonObject{{u"id"_s, ordered.at(i).toMap().value(u"id"_s).toString()},
                              {u"position"_s, i}});
    return out;
}

} // namespace Taos::ProjectsApp::ListOrder
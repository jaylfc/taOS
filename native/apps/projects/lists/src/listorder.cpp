// SPDX-License-Identifier: AGPL-3.0-or-later
#include "listorder.h"

#include <QDir>
#include <QJsonObject>
#include <QSettings>

#include "boardcache.h"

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

QString filterSettingsFile() { return BoardCache::directory() + u"/lists-filter.ini"_s; }
} // namespace

const QStringList kStatuses{u"all"_s, u"new"_s, u"seen"_s, u"actioned"_s, u"discuss"_s};

int indexOf(const QVariantList &rows, const QString &entryId) { return indexOfImpl(rows, entryId); }

bool isVisibleRow(const QVariantMap &row, const QString &filterStatus, bool hideDone)
{
    if (row.value(u"pending"_s).toBool())
        return false;
    const bool done = row.value(u"done"_s).toBool();
    const bool statusOk = filterStatus == u"all"_s || row.value(u"status"_s).toString() == filterStatus;
    return !(done && hideDone) && statusOk;
}

QVariantList moveOne(const QVariantList &stored, const QString &entryId, bool up,
                     const QString &filterStatus, bool hideDone)
{
    QVariantList out = stored;
    const int i = indexOfImpl(out, entryId);
    if (i < 0 || out.at(i).toMap().value(u"pending"_s).toBool())
        return out;
    const int step = up ? -1 : 1;
    int j = i + step;
    while (j >= 0 && j < out.size()) {
        if (isVisibleRow(out.at(j).toMap(), filterStatus, hideDone))
            break;
        j += step;
    }
    if (j < 0 || j >= out.size())
        return out;
    out.swapItemsAt(i, j);
    return out;
}

QVariantList moveToVisibleIndex(const QVariantList &stored, const QString &entryId, int targetVisibleIndex,
                                const QString &filterStatus, bool hideDone)
{
    QVariantList out = stored;
    QList<int> visSlots;
    int fromVis = -1;
    for (int i = 0; i < out.size(); ++i) {
        const QVariantMap row = out.at(i).toMap();
        if (!isVisibleRow(row, filterStatus, hideDone))
            continue;
        if (row.value(u"id"_s).toString() == entryId)
            fromVis = visSlots.size();
        visSlots.append(i);
    }
    if (fromVis < 0 || visSlots.size() < 2)
        return out;
    const int toVis = qBound(0, targetVisibleIndex, visSlots.size() - 1);
    if (fromVis == toVis)
        return out;
    QVariantList visItems;
    visItems.reserve(visSlots.size());
    for (int idx : visSlots)
        visItems.append(out.at(idx));
    const QVariant moved = visItems.takeAt(fromVis);
    visItems.insert(toVis, moved);
    for (int k = 0; k < visSlots.size(); ++k)
        out[visSlots.at(k)] = visItems.at(k);
    return out;
}

QVariantList visible(const QVariantList &stored, const QString &filterStatus, bool hideDone)
{
    QVariantList out;
    for (const QVariant &v : stored) {
        const QVariantMap row = v.toMap();
        if (row.value(u"pending"_s).toBool()) {
            out << v; // a row still on its way is shown until it answers
            continue;
        }
        if (!isVisibleRow(row, filterStatus, hideDone))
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
        if (!isVisibleRow(row, filterStatus, hideDone))
            ++hidden;
    }
    return hidden;
}

void FilterStore::load(const QString &projectId)
{
    if (projectId.isEmpty()) {
        status = u"all"_s;
        hideDone = false;
        return;
    }
    const QSettings s(filterSettingsFile(), QSettings::IniFormat);
    const QString savedStatus = s.value(u"status/"_s + projectId, u"all"_s).toString();
    status = kStatuses.contains(savedStatus) ? savedStatus : u"all"_s;
    hideDone = s.value(u"hideDone/"_s + projectId, false).toBool();
}

void FilterStore::save(const QString &projectId) const
{
    if (projectId.isEmpty())
        return;
    QDir().mkpath(BoardCache::directory());
    QSettings s(filterSettingsFile(), QSettings::IniFormat);
    s.setValue(u"status/"_s + projectId, status);
    s.setValue(u"hideDone/"_s + projectId, hideDone);
    s.sync();
}

bool setFilterStatus(FilterStore &store, const QString &projectId, const QString &status)
{
    if (!kStatuses.contains(status))
        return false;
    store.status = status;
    store.save(projectId);
    return true;
}

bool setHideDone(FilterStore &store, const QString &projectId, bool hide)
{
    store.hideDone = hide;
    store.save(projectId);
    return true;
}

QJsonArray body(const QVariantList &ordered)
{
    QJsonArray out;
    int pos = 0;
    for (const QVariant &v : ordered) {
        const QVariantMap row = v.toMap();
        if (row.value(u"pending"_s).toBool())
            continue;
        out.append(QJsonObject{{u"id"_s, row.value(u"id"_s).toString()}, {u"position"_s, pos++}});
    }
    return out;
}

} // namespace Taos::ProjectsApp::ListOrder

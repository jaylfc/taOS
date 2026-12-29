// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The list order and the row filter, with no UI and no controller in it. The engine calls these and the QML
// only presents. A row is a QVariantMap with at least id, done and status, as ListsRows::entryRow builds it.
#include <QJsonArray>
#include <QString>
#include <QStringList>
#include <QVariantList>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp::ListOrder {

/// The index of an entry in a list, or -1.
int indexOf(const QVariantList &rows, const QString &entryId);

/// Whether a non-pending row passes the current status filter and Hide done setting.
bool isVisibleRow(const QVariantMap &row, const QString &filterStatus, bool hideDone);

/// The whole list in its new order after swapping one entry with its next VISIBLE neighbour up (true) or down
/// (false). Hidden entries stay at their exact stored indices. Pending rows are never moved.
QVariantList moveOne(const QVariantList &stored, const QString &entryId, bool up,
                     const QString &filterStatus = u"all"_s, bool hideDone = false);

/// Move one non-pending visible entry to `targetVisibleIndex` among visible non-pending rows. Every hidden
/// entry stays at its exact stored index.
QVariantList moveToVisibleIndex(const QVariantList &stored, const QString &entryId, int targetVisibleIndex,
                                const QString &filterStatus = u"all"_s, bool hideDone = false);

/// The rows to draw with the current filter: "all" is no status filter, and hideDone drops the done rows.
/// The relative order is kept. A row still on its way (pending) is always shown until it answers.
QVariantList visible(const QVariantList &stored, const QString &filterStatus, bool hideDone);

/// How many non-pending rows the current filter hides: 0 when nothing is hidden.
int hiddenCount(const QVariantList &stored, const QString &filterStatus, bool hideDone);

/// The status filter and Hide done for one project, persisted per project in QSettings (lists-filter.ini
/// beside the board cache, matching boardengine.cpp).
struct FilterStore
{
    QString status = u"all"_s;
    bool hideDone = false;
    int hiddenCount(const QVariantList &stored) const { return ListOrder::hiddenCount(stored, status, hideDone); }
    QVariantList visible(const QVariantList &stored) const { return ListOrder::visible(stored, status, hideDone); }
    void load(const QString &projectId);
    void save(const QString &projectId) const;
};

/// The reorder body for one request: every non-pending entry of `ordered` with its position, 0..k-1.
QJsonArray body(const QVariantList &ordered);

/// The status words the filter and the menus use, in order. "all" is no filter at all.
extern const QStringList kStatuses;

/// Apply a status filter and save it for the project. False when the word is not one of kStatuses.
bool setFilterStatus(FilterStore &store, const QString &projectId, const QString &status);
/// Show or hide done rows and save it for the project.
bool setHideDone(FilterStore &store, const QString &projectId, bool hide);

} // namespace Taos::ProjectsApp::ListOrder

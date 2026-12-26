// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The list order and the row filter, with no UI and no controller in it. The engine calls these and the QML
// only presents. A row is a QVariantMap with at least id, done and status, as ListsRows::entryRow builds it.
#include <QHash>
#include <QJsonArray>
#include <QPair>
#include <QString>
#include <QVariantList>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp::ListOrder {

/// The index of an entry in a list, or -1.
int indexOf(const QVariantList &rows, const QString &entryId);

/// The whole list in its new order after moving one entry up (true) or down (false) by one place. The list is
/// the stored order, hidden entries included, so a hidden entry keeps its place. The moved entry keeps its own
/// row; only its position in the list changes.
QVariantList moveOne(const QVariantList &stored, const QString &entryId, bool up);

/// The rows to draw with the current filter: "all" is no status filter, and hideDone drops the done rows.
/// The relative order is kept. A row still on its way (pending) is drawn until it answers.
QVariantList visible(const QVariantList &stored, const QString &filterStatus, bool hideDone);

/// How many rows the current filter hides, in plain words: 0 when nothing is hidden.
int hiddenCount(const QVariantList &stored, const QString &filterStatus, bool hideDone);

/// The status filter and Hide done for one project. "all" is no status filter. The engine holds one of these
/// per project and asks it to load/save/apply; the pure functions above are where the filter is decided.
struct FilterStore
{
    QString status = u"all"_s;
    bool hideDone = false;
    /// How many rows the current settings hide, or 0.
    int hiddenCount(const QVariantList &stored) const { return ListOrder::hiddenCount(stored, status, hideDone); }
    /// The rows to draw under the current settings.
    QVariantList visible(const QVariantList &stored) const { return ListOrder::visible(stored, status, hideDone); }
    /// Load this project's saved settings (or the default: all shown, nothing hidden).
    void load(const QHash<QString, QPair<QString, bool>> &perProject, const QString &projectId)
    {
        if (perProject.contains(projectId)) {
            const auto f = perProject.value(projectId);
            status = f.first;
            hideDone = f.second;
        } else {
            status = u"all"_s;
            hideDone = false;
        }
    }
    /// Keep this project's settings.
    void save(QHash<QString, QPair<QString, bool>> &perProject, const QString &projectId) const
    {
        perProject.insert(projectId, {status, hideDone});
    }
};

/// The reorder body for one request: every entry of `ordered` with its new position, 0..n-1.
QJsonArray body(const QVariantList &ordered);

/// The status words the filter and the menus use, in order. "all" is no filter at all.
extern const QStringList kStatuses;

/// Apply a status filter to a store and keep it for the project. False when the word is not one of kStatuses.
bool setFilterStatus(FilterStore &store, QHash<QString, QPair<QString, bool>> &perProject, const QString &projectId, const QString &status);
/// Show or hide done rows and keep it for the project.
bool setHideDone(FilterStore &store, QHash<QString, QPair<QString, bool>> &perProject, const QString &projectId, bool hide);

} // namespace Taos::ProjectsApp::ListOrder
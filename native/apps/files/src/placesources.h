// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Turns what is known into the rows of the Files app's list. No requests here.
// A row: {id, group, parent, name, kind, state, stateText, can, location, lastSeen, isController}
//   group    devices | places | shared | bin
//   state    ready | online | away | offline | signedout | refused | error | unknown
//   can      what the Files app can do there now; empty: nothing to open
//   location what PlaceFolder takes; "" when there is nothing to open
// Only names, kinds, states and times are taken from an answer: never an address.
#include <QJsonArray>
#include <QJsonObject>
#include <QString>
#include <QVariantMap>
#include <functional>

namespace Taos::FilesApp {

/// One answer of the controller: what it said last, and how the last asking went.
struct Source {
    QJsonArray rows;
    QString state = QStringLiteral("loading"); ///< loading | ready | offline | signedout | refused | error
};

struct Known {
    Source workers, locations, folders, projects, agents;
    /// GET /api/cluster/this-computer, as Taos::Machines keeps it: the controller, and whether a row is the
    /// computer the person sits at. Not known: empty, and no row is.
    QJsonObject controller;
    std::function<bool(const QVariantMap &)> isHere;
};

/// The sentence for a controller state.
QString stateWords(const QString &state);
QJsonArray placeRows(const Known &known);

} // namespace Taos::FilesApp

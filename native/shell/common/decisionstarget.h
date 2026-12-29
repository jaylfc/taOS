// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Which controller notifications are answered in Decisions, and what Decisions is told so that it shows the item.
// One rule for every face that can be clicked: the Notifications app and the toasts.
#include <QJsonObject>
#include <QString>
#include <QStringList>
#include <QVariantMap>

namespace taos {

/// True when a row from `source` is answered in Decisions. `props` gets `item` (a decision id) or `kind` (a
/// decision's metadata kind) when the row names one.
bool decisionsTarget(const QString &source, const QJsonObject &data, QVariantMap *props = nullptr);
/// Those props as the command line of taos-decisions: --item=<id>, --kind=<kind>.
QStringList decisionsArgs(const QVariantMap &props);

}  // namespace taos

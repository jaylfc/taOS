// SPDX-License-Identifier: AGPL-3.0-or-later
#include "gpuplacement.h"

// RED: the rules are not written yet; every answer is empty.
namespace TaosSettings::GpuPlacement {
Devices parseDevices(const QJsonObject &) { return {}; }
Choice parsePlacement(const QJsonObject &) { return {}; }
QString apiPath(const QString &, const QString &) { return {}; }
QJsonObject apiPayload(const QString &, const Choice &) { return {}; }
QStringList appGroupArgs(const QString &, const Choice &) { return {}; }
bool ramCapApplies(const QString &) { return false; }
QString cardLabel(const Card &, const QList<Card> &) { return {}; }
QString memoryLine(const Card &) { return {}; }
QVariantMap cardView(const Card &, const QList<Card> &) { return {}; }
QString effectSentence(const QString &, const QString &, const Choice &, const Devices &) { return {}; }
QString restartNote(const QString &, const QString &) { return {}; }
QString shortSummary(const Choice &, const Devices &) { return {}; }
} // namespace TaosSettings::GpuPlacement

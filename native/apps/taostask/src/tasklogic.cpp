// SPDX-License-Identifier: AGPL-3.0-or-later
#include "tasklogic.h"

namespace Taos::TaskApp {

DeviceInfo TaskLogic::normaliseDevice(const QJsonObject &) { return {}; }
JobInfo TaskLogic::normaliseJob(const QJsonObject &) { return {}; }
JobEvent TaskLogic::normaliseEvent(const QJsonObject &, const QString &) { return {}; }
QueueConfig TaskLogic::normaliseConfig(const QJsonObject &) { return {}; }
PlacementRecord TaskLogic::normalisePlacement(const QJsonObject &) { return {}; }

State TaskLogic::reduce(const State &prev, const Frame &) { return prev; }

QList<JobInfo> TaskLogic::orderedWaiting(const State &, const QString &) { return {}; }
QList<JobInfo> TaskLogic::waitingWithoutDevice(const State &) { return {}; }
bool TaskLogic::hasBandMetadata(const QList<JobInfo> &) { return false; }

QString TaskLogic::shortCardName(const DeviceInfo &) { return {}; }
QString TaskLogic::formatMemoryLine(const DeviceInfo &) { return {}; }
QString TaskLogic::formatDuration(double) { return {}; }
QString TaskLogic::formatWaitTime(double) { return {}; }
QString TaskLogic::bandLabel(int) { return {}; }
QString TaskLogic::bandGlyph(int) { return {}; }
QString TaskLogic::bandSubtitle(int) { return {}; }
QString TaskLogic::displayJobTitle(const JobInfo &) { return {}; }
QString TaskLogic::displayRequester(const JobInfo &) { return {}; }
bool TaskLogic::canActOnJob(const JobInfo &, bool) { return false; }
PlainFailure TaskLogic::plainFailure(const QString &) { return {}; }
QString TaskLogic::laneSentence(const DeviceInfo &, const JobInfo *, double) { return {}; }
QString TaskLogic::placementEffectSentence(const QString &, bool, const QStringList &,
                                           const QList<DeviceInfo> &, const QString &) { return {}; }
QString TaskLogic::placementShortSubtitle(bool, const QStringList &, const QList<DeviceInfo> &) { return {}; }

QJsonObject TaskLogic::bumpToFrontPayload(const JobInfo &, const QList<JobInfo> &) { return {}; }
QJsonObject TaskLogic::changeBandPayload(int) { return {}; }
QString TaskLogic::cancelPath(const JobInfo &) { return {}; }
QJsonObject TaskLogic::placementPayload(bool, const QStringList &, int) { return {}; }
QJsonObject TaskLogic::retryImagePayload(const JobInfo &) { return {}; }

} // namespace Taos::TaskApp

// SPDX-License-Identifier: AGPL-3.0-or-later
// The per-session socket devices (wl-*, pa-*) of an app group: who made each one, where they listen, and when a
// launch may remove one. Not API: shared by run, health and devices prune.
#pragma once
#include <QJsonObject>
#include <QString>

namespace TaosAppGroups {

QString sessionRecordPath(const QString &ct);
QJsonObject readSessionRecords(const QString &ct);
bool writeSessionRecords(const QString &ct, const QJsonObject &o, QString *err);
void logDeviceEvent(const QString &ct, const QString &name, const QString &what, const QString &reason);
bool isSessionDevice(const QString &name);
QString sessionDir();
bool listenUnderSessionDir(const QString &path);
bool hostEndIsSessionSocket(const QString &conn);
QString removableByThisSession(const QJsonObject &record, const QString &conn, const QString &runtime);

} // namespace TaosAppGroups

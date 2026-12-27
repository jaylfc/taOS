// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDir>
#include <QFileInfo>
#include <QString>
#include <QStringList>

namespace Taos::ShellCaller {

inline QStringList defaultTrustedDirs() {
    QStringList dirs{QStringLiteral("/opt/taos/shell/bin")};
    const QString selfDir = QCoreApplication::applicationDirPath();
    if (!selfDir.isEmpty() && !dirs.contains(selfDir)) dirs << selfDir;
    return dirs;
}

inline QString serviceExePath(const QDBusConnection &bus, const QString &service) {
    if (!bus.isConnected() || service.isEmpty() || !bus.interface()) return {};
    const QDBusReply<uint> pidReply = bus.interface()->servicePid(service);
    if (!pidReply.isValid() || pidReply.value() == 0) return {};
    const QString link = QFileInfo(QStringLiteral("/proc/%1/exe").arg(pidReply.value())).symLinkTarget();
    return link.isEmpty() ? QString() : QFileInfo(link).canonicalFilePath();
}

inline bool isTrustedExePath(const QString &exePath, const QStringList &allowedDirs) {
    if (exePath.isEmpty()) return false;
    const QString canonExe = QFileInfo(exePath).canonicalFilePath();
    if (canonExe.isEmpty()) return false;
    for (const QString &dir : allowedDirs) {
        const QString canonDir = QDir(dir).canonicalPath();
        if (canonDir.isEmpty()) continue;
        if (canonExe.startsWith(canonDir + QLatin1Char('/'))) return true;
    }
    return false;
}

inline bool isTrustedCaller(const QDBusConnection &bus, const QString &service,
                            const QStringList &allowedDirs = defaultTrustedDirs()) {
    return isTrustedExePath(serviceExePath(bus, service), allowedDirs);
}

}  // namespace Taos::ShellCaller

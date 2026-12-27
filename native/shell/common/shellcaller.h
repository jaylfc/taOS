// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QString>
#include <QStringList>
#include <sys/stat.h>

namespace Taos::ShellCaller {

inline QStringList defaultTrustedDirs() {
    QStringList dirs{QStringLiteral("/opt/taos/shell/bin")};
    const QString selfDir = QCoreApplication::applicationDirPath();
    if (!selfDir.isEmpty() && !dirs.contains(selfDir)) dirs << selfDir;
    return dirs;
}

// Verify both that `reportedPath` resolves inside one of `allowedDirs` AND that the file currently
// at that path on disk has the exact same (st_dev, st_ino) as the running process's /proc/<pid>/exe.
// Checking the path text alone can be spoofed from a private mount namespace (unshare -Urm).
inline bool isTrustedExeIdentity(const QString &reportedPath, dev_t procDev, ino_t procIno,
                                 const QStringList &allowedDirs) {
    if (reportedPath.isEmpty()) return false;
    const QString canonExe = QFileInfo(reportedPath).canonicalFilePath();
    if (canonExe.isEmpty()) return false;
    bool inAllowedDir = false;
    for (const QString &dir : allowedDirs) {
        const QString canonDir = QDir(dir).canonicalPath();
        if (canonDir.isEmpty()) continue;
        if (canonExe.startsWith(canonDir + QLatin1Char('/'))) {
            inAllowedDir = true;
            break;
        }
    }
    if (!inAllowedDir) return false;
    struct stat diskSt {};
    if (::stat(QFile::encodeName(canonExe).constData(), &diskSt) != 0) return false;
    return diskSt.st_dev == procDev && diskSt.st_ino == procIno;
}

inline bool isTrustedCaller(const QDBusConnection &bus, const QString &service,
                            const QStringList &allowedDirs = defaultTrustedDirs()) {
    if (!bus.isConnected() || service.isEmpty() || !bus.interface()) return false;
    const QDBusReply<uint> pidReply = bus.interface()->servicePid(service);
    if (!pidReply.isValid() || pidReply.value() == 0) return false;
    const QString procExe = QStringLiteral("/proc/%1/exe").arg(pidReply.value());
    struct stat procSt {};
    if (::stat(QFile::encodeName(procExe).constData(), &procSt) != 0) return false;
    const QString link = QFileInfo(procExe).symLinkTarget();
    return isTrustedExeIdentity(link, procSt.st_dev, procSt.st_ino, allowedDirs);
}

}  // namespace Taos::ShellCaller

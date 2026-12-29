// SPDX-License-Identifier: AGPL-3.0-or-later
#include "external.h"

#include <QFile>
#include <QNetworkInterface>

#include <linux/wireless.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>

#include <cstring>

namespace External {

QString address(const QString &iface) {
    QString v6;
    const QList<QNetworkAddressEntry> entries = QNetworkInterface::interfaceFromName(iface).addressEntries();
    for (const QNetworkAddressEntry &e : entries) {
        const QHostAddress a = e.ip();
        if (a.isLoopback() || a.isLinkLocal()) continue;
        if (a.protocol() == QAbstractSocket::IPv4Protocol) return a.toString();
        if (v6.isEmpty()) v6 = a.toString();
    }
    return v6;
}

QString ssid(const QString &iface) {
    const QByteArray name = iface.toUtf8();
    if (name.isEmpty() || name.size() >= IFNAMSIZ) return {};
    const int fd = ::socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return {};
    char essid[IW_ESSID_MAX_SIZE + 1] = {};
    iwreq request = {};
    std::memcpy(request.ifr_name, name.constData(), size_t(name.size()));
    request.u.essid.pointer = essid;
    request.u.essid.length = IW_ESSID_MAX_SIZE;
    const bool ok = ::ioctl(fd, SIOCGIWESSID, &request) == 0;
    ::close(fd);
    return ok ? QString::fromUtf8(essid, int(qstrnlen(essid, IW_ESSID_MAX_SIZE))) : QString();
}

int strength(const QString &sysRoot, const QString &iface) {
    QFile f(sysRoot + QStringLiteral("/proc/net/wireless"));
    if (!f.open(QIODevice::ReadOnly)) return 0;
    while (!f.atEnd()) {
        const QList<QByteArray> words = f.readLine().simplified().split(' ');
        if (words.size() < 3 || words.first() != iface.toUtf8() + ':') continue;
        // link quality out of 70
        return qBound(0, qRound(words.at(2).toDouble() * 100 / 70), 100);
    }
    return 0;
}

}  // namespace External

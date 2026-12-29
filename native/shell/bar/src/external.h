// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>

// What can be read about a link that NetworkManager does not run: asked of the kernel, nothing sent.
namespace External {
QString address(const QString &iface);                        // first routable address, IPv4 first
QString ssid(const QString &iface);                           // the joined Wi-Fi network, empty when none
int strength(const QString &sysRoot, const QString &iface);   // 0..100 from /proc/net/wireless, 0 when unknown
}

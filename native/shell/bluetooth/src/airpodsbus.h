// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>

// Where the AirPods engine lives on the session bus. See airpodsservice.h for the interface.
namespace AirPodsBus {
inline QString service() { return QStringLiteral("org.taos.AirPods"); }
inline QString path() { return QStringLiteral("/org/taos/AirPods"); }
inline QString iface() { return QStringLiteral("org.taos.AirPods1"); }
}  // namespace AirPodsBus

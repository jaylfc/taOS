// SPDX-License-Identifier: AGPL-3.0-or-later
// The host end of the URL broker: the per-user link service (socket activated), the host's own web handler, and the
// replacement of the hand-made interim relay. The service answers every app in every group (and taOS's own apps)
// through one door per group, so it knows who asked.
#pragma once
#include "appgroups.h"

namespace TaosAppGroups {

// Writes the user units (service and one socket per group and for the host), enables them, checks the service
// answers, registers taOS as this computer's web handler (the old handler is remembered), and only then replaces the
// interim relay (imports its choice, stops it, keeps its files under a new name). Safe to run again.
Result brokerInstall(Engine &e);
// Stops and removes the units and the handler entry, and puts the previous web handler back.
Result brokerUninstall(Engine &e);
Result brokerStatus(Engine &e);
// A new group needs its own socket unit (a no-op until brokerInstall has run).
void brokerGroupAdded(const QString &group);
// The host's own door: sends one link to the service. Used by `taos-appgroups link` (the handler of host apps).
Result linkClient(const QString &url);
// The service: answers the per-group sockets until stopped (sockets come from systemd, or are bound here).
int serveLinks(Engine &e);

} // namespace TaosAppGroups

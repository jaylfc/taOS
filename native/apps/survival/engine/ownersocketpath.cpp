// SPDX-License-Identifier: AGPL-3.0-or-later
// In a file of its own, so that the command line program of the tests can bring another one.
#include "ownernonce.h"

#include <unistd.h>

namespace Taos::Survival {

QString ownerSocketPath()
{
    // This account's runtime directory, from the system. Not $XDG_RUNTIME_DIR, and not /tmp.
    return QStringLiteral("/run/user/") + QString::number(getuid()) + QStringLiteral("/taos-survival/owner.sock");
}

} // namespace Taos::Survival

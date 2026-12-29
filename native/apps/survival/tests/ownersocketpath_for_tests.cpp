// SPDX-License-Identifier: AGPL-3.0-or-later
// Only in taos-survival-cli-for-tests, in the place of engine/ownersocketpath.cpp. The shipped programs do not have it.
#include "ownernonce.h"

namespace Taos::Survival {

QString ownerSocketPath()
{
    return qEnvironmentVariable("TAOS_SURVIVAL_OWNER_SOCKET_FOR_TESTS");
}

} // namespace Taos::Survival

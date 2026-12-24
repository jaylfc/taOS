// SPDX-License-Identifier: AGPL-3.0-or-later
// Linked only into test builds. The shipped programs do not link this file.
#include "owner.h"

namespace TaosAppGroups {

QString ownerDir()
{
    return qEnvironmentVariable("TAOS_APPGROUPS_OWNER_DIR");
}

} // namespace TaosAppGroups

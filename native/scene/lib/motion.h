// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>

namespace Scene {

// The system's "reduce motion": KDE's animation speed set to none (kdeglobals), or TAOS_REDUCE_MOTION.
bool reducedMotion(const QString &kdeglobals = QString());

}

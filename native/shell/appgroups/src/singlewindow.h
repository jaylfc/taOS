// SPDX-License-Identifier: AGPL-3.0-or-later
// Apps that only ever have one window (manifest "window": {"single": true}). Their launcher entry says
// SingleMainWindow=true, so the dock does not offer a "New window" that would only raise the old one.
#pragma once
#include <QString>

#include "manifest.h"

namespace TaosAppGroups {

// The app's own manifest says so, or the catalogue shipped with this engine does: an app installed before the flag
// existed keeps a saved manifest without it.
bool isSingleWindow(const Manifest &m);
// Adds the line to an existing launcher entry that lacks it, and touches nothing else in it. A missing file stays
// missing; a failed write leaves the old entry in place.
void markSingleWindowLauncher(const QString &path);

} // namespace TaosAppGroups

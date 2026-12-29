// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The events PlasmaWindows hears. libwayland needs a function for every event of an interface, so the ones the
// bar has no use for (titles, icons, geometry, ...) are there and empty.
#include "plasmawindows.h"

namespace plasma {
void listen(wl_registry *registry, PlasmaWindows *self);
void listen(org_kde_plasma_window_management *manager);
void listen(org_kde_plasma_window *window, PlasmaWindows *self);
void listen(PlasmaWindows::Output *output);
}  // namespace plasma

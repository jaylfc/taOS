// SPDX-License-Identifier: AGPL-3.0-or-later
// May a panel of the dock show and read anything right now? Not while locked or the lock has not answered (lockwatch.h
// fails closed), not while the dock is being customised, not while a full-screen window is in front.
#pragma once
#include "dockcontroller.h"
#include "lockwatch.h"

inline bool dockPanelAllowed(const Taos::Pairing::LockWatch &lock, DockController *dock) {
    if (lock.locked() || dock->editing()) return false;
    for (const WindowInfo &w : dock->model()->windows())
        if (w.fullscreen && w.focused && !w.minimised) return false;
    return true;
}

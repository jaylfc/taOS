// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>

// The picture draws on the chip the desktop draws on (the one behind /dev/dri/taos-display) and on no
// other: the others are for AI work.
namespace ChipCheck {

// Do the two device nodes belong to the same graphics chip?
bool sameChip(const QString &a, const QString &b);

// No link: fine. Otherwise the chip OpenGL picked must be the one behind it. A chip that cannot be told
// is a wrong one.
bool openGlIsOn(const QString &link);

}

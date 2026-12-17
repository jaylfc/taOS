// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockstripmenu.h"
namespace DockStripMenu {
QVector<DockMenuRow> rows(const DockConfig &, const QString &) { return {}; }
bool apply(const QString &, DockConfig *, QString *) { return false; }
}

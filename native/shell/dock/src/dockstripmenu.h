// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QVector>

#include "dockconfig.h"
#include "dockmodel.h"

// The dock's own menu: a right click on empty dock space or a zone gap, Ctrl+Menu with the dock focused, or
// `taos-dock menu`. It is the only menu that carries the dock's options (an app icon's menu never does). Rows:
//   Zones > (switches)   Zone style > (choices)   Position >   Size >   Magnify (switch)   Hide automatically (switch)
//   --   Customise the dock
// Row ids: zones, zone-toggle:<zone>, zone-style, dock-set:<key>:<value>, position, size, settings.
namespace DockStripMenu {
// `effectiveStyle` names the look "Theme default" stands for right now.
QVector<DockMenuRow> rows(const DockConfig &c, const QString &effectiveStyle);
// Applies a row to a config with the same edits as the CLI. False for an unknown row or a refused value.
bool apply(const QString &rowId, DockConfig *c, QString *error = nullptr);
}

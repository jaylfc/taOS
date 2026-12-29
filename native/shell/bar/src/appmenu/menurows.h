// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A menu of an application as the rows the faces draw and the command lists:
// {id, text, enabled, reason, check, checked, separator, icon, shortcut, submenu, rows}
// Everything in it came from the application: plain short text, inside the limits of MenuCaps.
#include <QVariant>

class MenuModel;

namespace menurows {
QVariantList below(const MenuModel &model, int parentId);
// Is there an enabled row with this id, reachable and leading nowhere further?
bool pressable(const QVariantList &rows, const QString &id);
}  // namespace menurows

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonArray>
#include <QString>
#include <QStringList>
#include <QVector>

#include "desktopitems.h"
#include "iconsettings.h"

class LiveIconSettings;

// The desktop's context menus as rows of the shared rich-menu model (rich-context-menu spec, section 6):
// {"kind":"action|submenu|check|radio|separator|header","id":"<domain>.<verb>[:arg]","text","icon","shortcut",
//  "detail","enabled","reason","danger","checked","style":"switch|tick","confirm":"inline","rows":[...]}.
// The UI draws these rows and an agent reads the same JSON (`taos-desktop-icons menu --json`), so both see the
// same actions with the same reasons. `run` is the one place a row's id becomes an action.
namespace DesktopMenu {
// The rows for `selected` (item keys; empty means the desktop background). `pasteCount` is how many files the
// clipboard holds (0: Paste is disabled and says why).
QJsonArray rows(const QVector<DesktopItem> &all, const QStringList &selected, const IconSettings &s, int pasteCount);

struct Result {
    bool ok = true;
    QString error;   // plain words, for the person and for an agent
    QString ui;      // a step only a running desktop can take: "rename:<key>", "properties:<key>", "copy", "paste"
    QString created; // the key of an item the action created (New folder): the UI starts renaming it
};
// Runs a row id against `keys`. Rows that need the screen (rename in place, Properties, clipboard) come back with
// `ui` set and nothing done; the caller decides (the UI does it, the CLI explains the command to use instead).
Result run(const QString &id, const QStringList &keys, const QVector<DesktopItem> &all, LiveIconSettings *settings,
           const QStringList &pastePaths = {});
}

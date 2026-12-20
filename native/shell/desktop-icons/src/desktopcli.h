// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>
#include <QStringList>

// `taos-desktop-icons <command>`: the agent path for everything the desktop does. Works with or without a running
// desktop (it reads and writes the same folder and settings file the desktop watches); only the verbs that need the
// screen (select, menu-open, rename-begin, properties) talk to the running copy.
namespace DesktopCli {
bool isCommand(const QString &word);
QString usage();
// Runs `args` (the command and its arguments). Returns the exit code: 0 done, 1 refused or failed, 2 bad usage.
int run(const QStringList &args, QString *out, QString *err);
}

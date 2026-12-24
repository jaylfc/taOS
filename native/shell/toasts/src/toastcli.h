// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// `taos-toasts get|set|mute|unmute|dnd|apps`: the agent and terminal path to every toast setting (the same file
// Settings > Notifications writes, so a running taos-toasts follows at once).
#include <QString>
#include <QStringList>

namespace ToastCli {
bool isCommand(const QString &word);
/// args without the program name. Returns the exit code; output and errors go to the strings.
int run(const QStringList &args, const QString &configPath, QString *out, QString *err);
}

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QStringList>

// The agent and script path of the overview desktop. Everything goes through the shared files, so no
// running board is needed for get/set/toggle/widgets (a running board follows the files within a moment):
//   get                          print the desktop view: icons or overview
//   set icons|overview           change it
//   toggle                       flip it; prints the new view
//   widgets list [--json]        the built-in widgets and whether each is shown
//   widgets show|hide <id>       show or hide one widget
//   board [--json]               what the board shows, as text (written by the running board)
// Returns the exit code; -1 when the arguments are not a CLI command (run the board).
namespace OverviewCli {
int run(const QStringList &args, const QString &runtimeDir);
QString usage();
}

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>
#include <QStringList>

// `taos-dock get [key] | set <key> <value> | pin <id> | unpin <id> | list | zones [--json] | zone <verb> ...`: edits
// dock.json, which a running dock picks up live. Output goes to `out`, problems to `err`; returns the exit code.
namespace DockCli {
bool isCommand(const QString &word);
int run(const QStringList &args, const QString &configPath, QString *out, QString *err, const QStringList &appDirs = {});
bool isZoneCommand(const QString &word);   // zones | zone (dockzonecli.cpp)
int runZones(const QStringList &args, const QString &configPath, QString *out, QString *err);
bool isSectionCommand(const QString &word);   // sections | section (docksectioncli.cpp)
int runSections(const QStringList &args, const QString &configPath, QString *out, QString *err);
}

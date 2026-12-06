// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The folders, the outside tools and the small file helpers of the taos-game engine. No Qt Quick here.
#include <QJsonObject>
#include <QString>

namespace Taos::Game {

/// The result of an engine operation: a value, or an error in plain words. Never both.
struct Outcome
{
    bool ok = false;
    QString error;
    QJsonObject value;
    static Outcome good(const QJsonObject &v = {}) { return {true, QString(), v}; }
    static Outcome fail(const QString &e) { return {false, e, {}}; }
};

/// Where projects live: $TAOS_GAME_DIR, or the person's own data folder. Never the repository.
QString gameDataDir();

/// The path of an outside tool, or empty when it is not on this machine. `tool` is "godot", "blender" or
/// "blender-mcp". An override ($TAOS_GAME_GODOT, $TAOS_GAME_BLENDER, $TAOS_GAME_BLENDER_MCP) wins; set to an
/// empty value it means "not installed" (tests). Otherwise the PATH is searched. Nothing is ever installed.
QString findTool(const QString &tool);
/// What is installed, for `taos-game tools` and the app: one entry per tool with path, found and licence state.
QJsonObject toolsReport(const QString &dataDir);

/// The start time of a process in clock ticks since boot (field 22 of /proc/<pid>/stat), or 0 when there is no
/// such process. A pid is only ever signalled when this still matches what was recorded at start.
qint64 processStartTicks(qint64 pid);

/// Third-party licences a person accepts on first use (the tool is a separate program, never part of taOS).
bool licenceAccepted(const QString &dataDir, const QString &id);
Outcome acceptLicence(const QString &dataDir, const QString &id, const QString &who);

bool writeJsonAtomic(const QString &path, const QJsonObject &o, QString *error);
QJsonObject readJsonFile(const QString &path, bool *ok, QString *error);
/// A folder-safe id from a title: lower case letters, digits and dashes. Never empty.
QString slugify(const QString &title);
QString isoNow();

} // namespace Taos::Game

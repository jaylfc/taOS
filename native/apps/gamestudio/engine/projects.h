// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Templates and projects. A project is a folder: game.json (what taOS knows), a Godot 4 project made from the
// template (project.godot, main.tscn), assets/ and .taos/ (proposals, preview state). The folder is the person's.
#include <QJsonArray>
#include <QStringList>

#include "gamepaths.h"
#include "level.h"

namespace Taos::Game {

class TemplateCatalog
{
public:
    /// The templates that come with the engine, in shelf order.
    static QJsonArray all();
    static QJsonObject byId(const QString &id);
};

class ProjectStore
{
public:
    explicit ProjectStore(const QString &dataDir);
    QString dataDir() const { return m_dir; }
    QString projectDir(const QString &id) const;

    /// Every project, most recently opened first. A folder whose game.json cannot be read is still listed, marked
    /// `unreadable` with the reason: a project is never silently left out.
    QJsonArray list() const;
    Outcome create(const QString &title, const QString &templateId, const QString &prompt) const;
    Outcome get(const QString &id) const;
    /// Marks the project as opened now (it moves to the front of the list).
    Outcome open(const QString &id) const;
    Outcome setChannel(const QString &id, const QString &channelId) const;
    /// Replaces the level: game.json and the scene file follow.
    Outcome setLevel(const QString &id, const Level &level) const;

private:
    Outcome save(const QString &id, const QJsonObject &game, bool rewriteScene) const;
    QString m_dir;
};

} // namespace Taos::Game

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A level block-out: the small, checkable description of a scene that templates ship and proposals change. The
// engine draws it (covers, snapshots, before and after pictures) and writes it out as a Godot 4 scene.
#include <QImage>
#include <QJsonArray>
#include <QJsonObject>
#include <QSize>
#include <QString>

namespace Taos::Game {

struct Level
{
    int width = 32;          // in cells
    int height = 18;
    QString view = QStringLiteral("side");   // side | top
    QJsonArray items;        // {kind, x, y, w, h}: ground, block, hazard, pickup, player, goal, track

    static Level fromJson(const QJsonObject &o);
    QJsonObject toJson() const;
    /// False, with the reason, when the size is out of range, a kind is unknown or an item leaves the level.
    bool valid(QString *error) const;
    int count(const QString &kind) const;
};

/// How two levels differ, in the numbers a proposal card shows: items added, removed and unchanged.
QJsonObject levelDiff(const Level &before, const Level &after);

/// A picture of the level. This is game content, so its colours are the engine's own and do not follow the theme.
QImage renderLevel(const Level &level, const QSize &pixels);

/// The Godot 4 text files of a project made from the level.
QString godotProjectFile(const QString &title);
QString godotScene(const Level &level);

} // namespace Taos::Game

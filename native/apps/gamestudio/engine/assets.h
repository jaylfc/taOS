// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A project's assets. Every asset has a provenance record written by the engine, never by hand: where it came
// from, who made it, its licence and, for made or generated assets, the recipe. The record travels with the file.
#include <QJsonArray>

#include "projects.h"

namespace Taos::Game {

/// free | share-alike | non-commercial | unknown, from a licence id (CC0-1.0, CC-BY-4.0, CC-BY-SA-4.0, own, ...).
QString licenceClass(const QString &licence);
/// The short name shown on a badge ("CC0", "CC BY 4.0", "Your own work", "No licence stated").
QString licenceLabel(const QString &licence);
/// What a licence class means for the person, in one plain sentence.
QString licenceMeaning(const QString &licenceClass);
/// image | model | audio | other, from the file name.
QString assetKind(const QString &fileName);
/// The licences the import sheet offers: [{id, label, class}].
QJsonArray knownLicences();

class AssetStore
{
public:
    explicit AssetStore(const ProjectStore *projects) : m_projects(projects) {}
    /// Every file in the project's assets folder, newest first. A file with no record is listed with the licence
    /// "unknown": unknown is said as unknown, never guessed.
    QJsonArray list(const QString &projectId) const;
    Outcome get(const QString &projectId, const QString &assetId) const;
    /// Copies `filePath` into the project and writes its record. `provenance`: licence, author, source
    /// (imported | made-here | generated | pack), credit, recipe {tool, agent, prompt}, pictures [paths, copied too].
    /// The file the person chose is never moved or changed.
    Outcome import(const QString &projectId, const QString &filePath, const QJsonObject &provenance) const;
    /// What would stop this project being shared, by licence class: counts and the names of the assets that block.
    QJsonObject licenceReport(const QString &projectId) const;

private:
    const ProjectStore *m_projects;
};

} // namespace Taos::Game

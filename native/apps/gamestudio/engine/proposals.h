// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Proposals: a change an agent (or a person) puts forward for a project. Nothing in the project changes until a
// person accepts. A chat message points at a proposal by a reference; the card is drawn from this store.
#include <QImage>
#include <QJsonArray>

#include "assets.h"

namespace Taos::Game {

class ProposalStore
{
public:
    ProposalStore(const ProjectStore *projects, const AssetStore *assets) : m_projects(projects), m_assets(assets) {}

    /// `draft`: title, summary, agent, kind ("level" with `level`, or "asset" with `asset` {file, name, licence,
    /// tool, prompt, turntable[]}), files [{path, added, removed}], checks [{name, state}]. The engine adds the id,
    /// the state "open", the time and, for a level, the level it would replace and the diff.
    Outcome create(const QString &projectId, const QJsonObject &draft) const;
    /// Newest first.
    QJsonArray list(const QString &projectId) const;
    Outcome get(const QString &projectId, const QString &id) const;
    /// Applies the change. Accepting twice is fine (the second call changes nothing and says `already`). Accepting
    /// a rejected proposal, or rejecting an accepted one, is an error.
    Outcome accept(const QString &projectId, const QString &id, const QString &who) const;
    Outcome reject(const QString &projectId, const QString &id, const QString &who) const;
    /// "before" or "after" picture of a level proposal; a null image for any other kind or an unknown proposal.
    QImage picture(const QString &projectId, const QString &id, const QString &which, const QSize &pixels) const;

    static QString reference(const QString &projectId, const QString &id);
    /// Finds a proposal reference in a chat message.
    static bool parseReference(const QString &text, QString *projectId, QString *id);

private:
    QString dir(const QString &projectId) const;
    Outcome decide(const QString &projectId, const QString &id, const QString &who, bool accept) const;
    const ProjectStore *m_projects;
    const AssetStore *m_assets;
};

} // namespace Taos::Game

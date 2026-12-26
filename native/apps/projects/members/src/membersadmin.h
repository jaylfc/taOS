// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QJsonObject>
#include <QJsonArray>
#include <QVariantMap>
#include <QStringList>

#include "taosqt/client.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

/// The project's members with the registry joined in, and the four actions this tab owns: set or clear the
/// lead, rename an agent by its canonical id, and change an agent's canvas read/edit rights. It reads the
/// same routes the web reads (PATCH /api/projects/{id}/lead, PATCH /api/agents/registry/{canonical_id},
/// PATCH /api/projects/{id}/canvas/permissions/{agent}) and refreshes the context after each one so the
/// page cannot keep a stale lead or name. Session-only today: the routes refuse agent tokens, and that is
/// stated in the manual rather than worked around here.
class MembersAdmin : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorTextChanged)
    Q_PROPERTY(QVariantList members READ members NOTIFY membersChanged)
    Q_PROPERTY(QString selectedId READ selectedId WRITE setSelectedId NOTIFY selectedIdChanged)

public:
    explicit MembersAdmin(QObject *parent = nullptr);

    Q_INVOKABLE void setProjectId(const QString &id);
    QString projectId() const;

    /// Load the members and the agent registry for the current project. Does nothing while `active` is false.
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void setActive(bool active);
    bool active() const { return m_active; }

    Q_INVOKABLE QString state() const { return m_state; }
    Q_INVOKABLE QString errorText() const { return m_error; }

    /// Every member, with the registry joined: id (the member id, possibly a legacy handle), name (display
    /// name, then handle), handle, kind, kindText, glyph, lead, canonicalId (the registry id, empty when the
    /// registry knows the member by a handle only), framework (the agent's framework, empty for people),
    /// canReadCanvas, canEditCanvas, statusText, statusTone.
    Q_INVOKABLE QVariantList members() const { return m_members; }

    Q_INVOKABLE QVariantMap member(const QString &id) const;

    Q_INVOKABLE QString selectedId() const { return m_selectedId; }
    Q_INVOKABLE void setSelectedId(const QString &id);

    /// Set this member as the project's lead (clears any previous one), or pass an empty id to clear the
    /// lead. Shows the controller's words and reverts the view when it is refused.
    Q_INVOKABLE void setLead(const QString &memberId);
    Q_INVOKABLE void clearLead();

    /// Rename an agent by its CANONICAL id (a member id may be a legacy handle). The handle stays and is
    /// still shown. Only agents (and external agents) are offered this; people are not.
    Q_INVOKABLE void renameAgent(const QString &canonicalId, const QString &displayName);
    Q_INVOKABLE QString agentDisplayName(const QString &canonicalId) const;

    /// Set an agent's canvas rights. Editing without seeing is not offered: a call with canEdit and no
    /// canRead is ignored. When the controller refuses, the flags are read back so the page shows reality.
    Q_INVOKABLE void setCanvasPermissions(const QString &memberId, bool canRead, bool canEdit);

    Q_INVOKABLE bool agentCanReadCanvas(const QString &memberId) const;
    Q_INVOKABLE bool agentCanEditCanvas(const QString &memberId) const;

    Q_INVOKABLE bool isPerson(const QString &memberId) const;
    Q_INVOKABLE bool canRename(const QString &memberId) const;
    Q_INVOKABLE QString frameworkLabel(const QString &framework) const;

    Q_INVOKABLE void retry();

    Q_INVOKABLE void setActionError(const QString &e);
    Q_INVOKABLE void clearActionError() { setActionError(QString()); }

    QString actionError() const { return m_actionError; }

    bool canManage() const { return m_canManage; }

    Q_INVOKABLE int memberCount() const { return int(m_members.size()); }

    /// Human names for the people in the list, so a person is never shown as an id.
    QString memberName(const QString &memberId) const;

    static QString frameworkLabelStatic(const QString &framework);
    static void registerTypes();

    Q_INVOKABLE QStringList frameworkOptions() const;

signals:
    void projectIdChanged();
    void activeChanged();
    void stateChanged();
    void errorTextChanged();
    void membersChanged();
    void selectedIdChanged();
    void actionErrorChanged();

private:
    Taos::Client *client() const;
    void applyMembers(const QJsonArray &rows, const QJsonArray &registry);
    void load(int gen);
    void setError(const QString &e);
    void clearError();

    QString m_projectId;
    QString m_state = u"idle"_s;
    QString m_error;
    QString m_actionError;
    QString m_selectedId;
    QVariantList m_members;
    QHash<QString, QJsonObject> m_registry;   ///< canonical id and handle, both to the entry
    QHash<QString, QVariantMap> m_byMember;   ///< member id -> the joined row
    bool m_canManage = false;
    bool m_active = true;
    int m_gen = 0;
};

} // namespace Taos::ProjectsApp
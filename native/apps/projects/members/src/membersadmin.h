// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonArray>
#include <QJsonObject>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

/// The project's members with the registry joined in, and the actions the Members tab owns: set or clear the
/// lead (PATCH /api/projects/{id}/lead), rename an agent by its canonical id (PATCH
/// /api/agents/registry/{canonical_id}) and change an agent's canvas rights (PATCH
/// /api/projects/{id}/canvas/permissions/{member}). The members are read again after each change and after each
/// refusal, so the page shows what the controller holds. The routes are for a signed-in person.
class MembersAdmin : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    /// loading | ready | notowner | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    /// Why the last change did not happen: what was not changed, and the reason.
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
    Q_PROPERTY(QVariantList members READ members NOTIFY membersChanged)

public:
    explicit MembersAdmin(QObject *parent = nullptr) : QObject(parent) {}
    static void registerTypes();

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    bool active() const { return m_active; }
    void setActive(bool on);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QString actionError() const { return m_actionError; }
    QVariantList members() const { return m_members; }

    Q_INVOKABLE void refresh();
    /// One row of `members` by member id; a row of empty values when there is none.
    Q_INVOKABLE QVariantMap member(const QString &id) const;
    /// Make this member the lead (which unsets any other); an empty id clears the lead.
    Q_INVOKABLE void setLead(const QString &memberId);
    Q_INVOKABLE void clearLead() { setLead({}); }
    /// The CANONICAL id: a member id may be a legacy handle. The handle stays.
    Q_INVOKABLE void renameAgent(const QString &canonicalId, const QString &displayName);
    /// Editing without seeing is not offered: canEdit without canRead is ignored.
    Q_INVOKABLE void setCanvasPermissions(const QString &memberId, bool canRead, bool canEdit);
    Q_INVOKABLE void clearActionError() { setActionError({}); }
    Q_INVOKABLE QString frameworkLabel(const QString &framework) const;

Q_SIGNALS:
    void projectIdChanged();
    void activeChanged();
    void stateChanged();
    void actionErrorChanged();
    void membersChanged();

private:
    Taos::Client *client() const { return Taos::defaultClient(); }
    void loadMembers(int gen);
    void applyMembers(const QJsonArray &rows, const QJsonArray &registry);
    void failLoad(const Taos::Error &error);
    void patch(const QString &path, const QJsonObject &body, const QString &failed);
    void setState(const QString &state, const QString &error = {});
    void setActionError(const QString &e);
    bool canChange() const { return m_state == QStringLiteral("ready") && client(); }

    QString m_projectId;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QString m_actionError;
    QString m_me;                  ///< the signed-in person, whose own row reads "You"
    QVariantList m_members;
    bool m_active = false;
    int m_gen = 0;                 ///< bumped on every load: an older read is dropped
    int m_projectGen = 0;          ///< bumped on a project change: an older change's answer is dropped
};

} // namespace Taos::ProjectsApp

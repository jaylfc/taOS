// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The project's members and agent invites, with no UI in it. Every call goes through the app's client, so it
// follows the active controller. The routes are the web Members panel's (tinyagentos/routes/projects.py and
// routes/project_invites.py); they are open to the project's owner and to admins only, and so is this panel.
#include <QJsonArray>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class MembersEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    /// loading | ready | notowner | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    /// The signed-in person is an admin or owns the project: invites and removals are offered.
    Q_PROPERTY(bool canManage READ canManage NOTIFY stateChanged)
    Q_PROPERTY(QVariantList members READ members NOTIFY membersChanged)
    /// Open (pending) invites, newest first.
    Q_PROPERTY(QVariantList invites READ invites NOTIFY invitesChanged)
    Q_PROPERTY(bool minting READ minting NOTIFY mintChanged)
    Q_PROPERTY(QString mintError READ mintError NOTIFY mintChanged)
    /// The invite just made: {inviteId, link, pin, instruction, kind, approval, expiresText}. The PIN is held
    /// only here, only until dismissMinted(): the controller never shows it again.
    Q_PROPERTY(QVariantMap minted READ minted NOTIFY mintChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
    /// The controller's address is this computer's own (loopback): an agent elsewhere cannot open the link.
    Q_PROPERTY(bool linkIsLocal READ linkIsLocal NOTIFY mintChanged)
public:
    explicit MembersEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    bool canManage() const { return m_canManage; }
    QVariantList members() const { return m_members; }
    QVariantList invites() const { return m_invites; }
    bool minting() const { return m_minting; }
    QString mintError() const { return m_mintError; }
    QVariantMap minted() const { return m_minted; }
    QString actionError() const { return m_actionError; }
    bool linkIsLocal() const;

    Q_INVOKABLE void refresh();
    /// kind: agent | cloud_agent; approval: auto | manual; label: the name the agent should give itself (it is
    /// sent by the agent when it redeems, so it goes into the instruction, not to the controller).
    Q_INVOKABLE void mint(const QString &kind, int ttlSecs, const QString &approval, const QString &label);
    Q_INVOKABLE void dismissMinted();
    Q_INVOKABLE void revoke(const QString &inviteId);
    Q_INVOKABLE void removeMember(const QString &memberId);
    Q_INVOKABLE void clearActionError();

    /// The scopes every invite from this panel grants (the web dialog's defaults).
    static QStringList inviteScopes();

Q_SIGNALS:
    void projectIdChanged();
    void stateChanged();
    void membersChanged();
    void invitesChanged();
    void mintChanged();
    void actionErrorChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    /// `landed` runs once the answer is in (the first load waits for members AND invites before "ready").
    void fetchMembers(int gen, const std::function<void()> &landed = {});
    void fetchInvites(int gen, const std::function<void()> &landed = {});
    void applyMembers(const QJsonArray &rows, const QJsonArray &registry);
    void setActionError(const QString &e);
    QString inviteLink(const QString &id) const;

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    bool m_canManage = false;
    QString m_me;    ///< the signed-in person, whose own row reads "You"
    QVariantList m_members, m_invites;
    bool m_minting = false;
    QString m_mintError;
    QVariantMap m_minted;
    QString m_actionError;
    int m_gen = 0;   ///< bumped on every refresh and project switch: older replies are dropped
    int m_mintGen = 0;   ///< bumped when the result is dismissed (the panel closes): a late mint answer is dropped
};

} // namespace Taos::ProjectsApp

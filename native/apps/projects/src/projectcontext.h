// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The project every tab is about, with no UI in it: the row from GET /api/projects/{id} (files routes take the
// slug, doc review routes the id, so both are here), the launch flags that choose a tab, and the tab last chosen
// for each project.
#include <QPointer>
#include <QStringList>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class ProjectContext : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectChanged)
    Q_PROPERTY(QString slug READ slug NOTIFY projectChanged)
    Q_PROPERTY(QString name READ name NOTIFY projectChanged)
    Q_PROPERTY(QString description READ description NOTIFY projectChanged)
    Q_PROPERTY(QString status READ status NOTIFY projectChanged)
    /// Seconds since 1970; 0 when unknown.
    Q_PROPERTY(double createdAt READ createdAt NOTIFY projectChanged)
    Q_PROPERTY(QString leadMemberId READ leadMemberId NOTIFY projectChanged)
    /// The element the tabs are scoped to; empty until elements exist here.
    Q_PROPERTY(QString elementId READ elementId NOTIFY projectChanged)
    /// That element's slug (files routes take slugs); empty with elementId.
    Q_PROPERTY(QString elementSlug READ elementSlug NOTIFY projectChanged)
    /// none | loading | ready | refused | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    /// The launch arguments that apply to this project (a tab reads --file and the like from them).
    Q_PROPERTY(QStringList startupArgs READ startupArgs NOTIFY startupArgsChanged)
public:
    explicit ProjectContext(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    QString slug() const { return m_slug; }
    QString name() const { return m_name; }
    QString description() const { return m_description; }
    QString status() const { return m_status; }
    double createdAt() const { return m_createdAt; }
    QString leadMemberId() const { return m_lead; }
    QString elementId() const { return {}; }
    QString elementSlug() const { return {}; }
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QStringList startupArgs() const { return m_args; }

    Q_INVOKABLE void refresh();
    /// Signed out: no project, no launch arguments, no launch waiting.
    Q_INVOKABLE void forget();
    /// Read a launch or a second launch's command line. True when it says which tab to open; openingTab() answers.
    Q_INVOKABLE bool takeArguments(const QStringList &args);
    /// The tab to open for the current project, out of `available`: what the launch asked for (once), else the one
    /// remembered for this project, else Overview, else Board.
    Q_INVOKABLE QString openingTab(const QStringList &available);
    Q_INVOKABLE void rememberTab(const QString &tab);
    /// The launch flags still wait for their project.
    Q_INVOKABLE bool launchPending() const { return m_launch.pending; }

Q_SIGNALS:
    void projectChanged();
    void stateChanged();
    void startupArgsChanged();

private:
    struct Launch { bool pending = false; QString project, tab; bool board = false; };
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void clearRow();

    QPointer<Taos::Client> m_client;
    QString m_projectId, m_slug, m_name, m_description, m_status, m_lead;
    double m_createdAt = 0;
    QString m_state = QStringLiteral("none");
    QString m_error;
    QStringList m_args;
    QString m_argsProject;   ///< the project the launch arguments were applied to
    Launch m_launch;
    int m_gen = 0;   ///< bumped on every refresh and project switch: older replies are dropped
};

} // namespace Taos::ProjectsApp

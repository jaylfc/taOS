// SPDX-License-Identifier: AGPL-3.0-or-later
#include "projectcontext.h"
#include "boardcache.h"

#include <QCoreApplication>
#include <QDir>
#include <QJsonObject>
#include <QSettings>
#include <QUrl>
#include <QtQml/qqml.h>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

namespace {
// Beside the board cache (so tests and screenshots keep away from the person's own), but not one of its *.json files:
// a chosen tab is not board data and outlives a sign-out.
QString tabsFile() { return BoardCache::directory() + u"/tabs.ini"_s; }

// Flags that are about the board itself.
const QStringList kBoardFlags{u"--card"_s, u"--view"_s, u"--group"_s, u"--search"_s, u"--label"_s, u"--priority"_s,
                              u"--hide-finished"_s, u"--menu"_s, u"--new"_s, u"--tray"_s, u"--filters"_s, u"--palette"_s,
                              u"--new-project"_s};
} // namespace

ProjectContext::ProjectContext(QObject *parent) : QObject(parent) {}

void ProjectContext::registerTypes() { qmlRegisterType<ProjectContext>("Taos.Projects", 1, 0, "ProjectContext"); }

Taos::Client *ProjectContext::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void ProjectContext::setState(const QString &s, const QString &err)
{
    if (s == m_state && err == m_error)
        return;
    m_state = s;
    m_error = err;
    Q_EMIT stateChanged();
}

void ProjectContext::clearRow()
{
    m_slug.clear();
    m_name.clear();
    m_description.clear();
    m_status.clear();
    m_lead.clear();
    m_createdAt = 0;
}

void ProjectContext::setProjectId(const QString &id)
{
    if (id == m_projectId)
        return;
    // the launch arguments were about one project: they do not follow the person to the next
    const bool leftTheirs = !m_argsProject.isEmpty() && m_projectId == m_argsProject;
    m_projectId = id;
    ++m_gen;
    clearRow();
    if (leftTheirs) {
        m_argsProject.clear();
        m_args.clear();
        Q_EMIT startupArgsChanged();
    }
    setState(id.isEmpty() ? u"none"_s : u"loading"_s);
    Q_EMIT projectChanged();
    refresh();
}

void ProjectContext::forget()
{
    m_launch = {};
    m_argsProject.clear();
    if (!m_args.isEmpty()) {
        m_args.clear();
        Q_EMIT startupArgsChanged();
    }
    setProjectId(QString());
}

void ProjectContext::refresh()
{
    if (m_projectId.isEmpty() || !client())
        return;
    const int gen = ++m_gen;
    if (m_name.isEmpty())
        setState(u"loading"_s);
    const QString path = u"/api/projects/%1"_s.arg(QString::fromLatin1(QUrl::toPercentEncoding(m_projectId)));
    client()->http(u"GET"_s, path)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen)
            return;
        if (!r.ok()) {
            if (r.error.kind() == Taos::Error::Forbidden || r.error.kind() == Taos::Error::NotFound)
                setState(u"refused"_s, u"You do not have access to this project, or it no longer exists."_s);
            else
                setState(u"error"_s, r.error.userMessage());
            return;
        }
        const QJsonObject o = r.value.toObject();
        m_slug = o.value(u"slug"_s).toString();
        m_name = o.value(u"name"_s).toString();
        m_description = o.value(u"description"_s).toString();
        m_status = o.value(u"status"_s).toString();
        m_lead = o.value(u"lead_member_id"_s).toString();
        m_createdAt = o.value(u"created_at"_s).toDouble();
        Q_EMIT projectChanged();
        setState(u"ready"_s);
    });
}

bool ProjectContext::takeArguments(const QStringList &args)
{
    QString project, tab, file;
    bool board = false;
    auto value = [&args](int &i, const QString &name, QString *out) {
        const QString &a = args.at(i);
        if (a == name && i + 1 < args.size())
            *out = args.at(++i);
        else if (a.startsWith(name + u'='))
            *out = a.mid(name.size() + 1);
        else
            return false;
        return true;
    };
    for (int i = 0; i < args.size(); ++i) {
        const QString flag = args.at(i).section(u'=', 0, 0);
        board = board || kBoardFlags.contains(flag);
        if (!value(i, u"--project"_s, &project) && !value(i, u"--tab"_s, &tab))
            value(i, u"--file"_s, &file);
    }
    if (tab.isEmpty() && !file.isEmpty())
        tab = u"files"_s;
    m_launch = {!tab.isEmpty() || board, project, tab, board};
    m_args = args;
    m_argsProject = project.isEmpty() ? m_projectId : project;
    Q_EMIT startupArgsChanged();
    return m_launch.pending;
}

QString ProjectContext::openingTab(const QStringList &available)
{
    const QString fallback = available.contains(u"overview"_s) ? u"overview"_s : u"board"_s;
    if (m_projectId.isEmpty())
        return u"board"_s;
    if (m_argsProject.isEmpty() && !m_args.isEmpty())   // a first launch: the first project shown is theirs
        m_argsProject = m_projectId;
    if (m_launch.pending && (m_launch.project.isEmpty() || m_launch.project == m_projectId)) {
        const Launch launch = m_launch;
        m_launch = {};
        const QString byDefault = launch.board ? u"board"_s : fallback;
        if (launch.tab.isEmpty())
            return byDefault;
        if (available.contains(launch.tab))
            return launch.tab;
        qWarning().noquote() << u"projects: tab \"%1\" is not available, opening %2"_s.arg(launch.tab, byDefault);
        return byDefault;
    }
    const QString kept = QSettings(tabsFile(), QSettings::IniFormat).value(u"tabs/"_s + m_projectId).toString();
    return available.contains(kept) ? kept : fallback;
}

void ProjectContext::rememberTab(const QString &tab)
{
    if (m_projectId.isEmpty())
        return;
    QDir().mkpath(BoardCache::directory());
    QSettings(tabsFile(), QSettings::IniFormat).setValue(u"tabs/"_s + m_projectId, tab);
}

} // namespace Taos::ProjectsApp

namespace {
void registerProjectContextTypes() { Taos::ProjectsApp::ProjectContext::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerProjectContextTypes)

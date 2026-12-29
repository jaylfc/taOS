// SPDX-License-Identifier: AGPL-3.0-or-later
// What a place can do, how the controller's places are read, and every state. This computer is in
// placefolder_local.cpp, together with the changes a person makes.
#include "placefolder.h"

#include <QJsonObject>
#include <QUrl>
#include <cmath>

#include "placesources.h"
#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::FilesApp {

namespace {
/// The folder's address on the controller for the places the shared engine does not know; "" for the others.
QString ownRoute(const QString &location)
{
    if (location == "photos"_L1)
        return u"/api/photos/files"_s;
    if (!location.startsWith("shared:"_L1))
        return {};
    const QString name = location.mid(7);
    if (!nameProblem(name).isEmpty())
        return {};
    return u"/api/shared-folders/%1/files"_s.arg(QString::fromLatin1(QUrl::toPercentEncoding(name)));
}
} // namespace

PlaceFolder::PlaceFolder(QObject *parent) : FilesEngine(parent)
{
    m_settle.setSingleShot(true);
    m_settle.setInterval(150);
    connect(&m_settle, &QTimer::timeout, this, &PlaceFolder::scan);
    connect(&m_dirWatch, &DirWatch::changed, this, [this] {
        if (!m_settle.isActive())
            m_settle.start();
    });
    m_actions.setFiles(this);
    connect(&m_actions, &FileParts::FileActions::busyChanged, this, &PlaceFolder::busyChanged);
    connect(&m_actions, &FileParts::FileActions::folderMade, this, [this] { finish(true); });
    connect(&m_actions, &FileParts::FileActions::trashed, this, [this] { finish(true); });
    connect(&m_actions, &FileParts::FileActions::errorTextChanged, this, [this] {
        if (!m_actions.errorText().isEmpty())
            finish(false, m_actions.errorText());
    });
}

void PlaceFolder::setClient(Taos::Client *c)
{
    FilesEngine::setClient(c);
    m_actions.setClient(c);
}

bool PlaceFolder::local() const { return m_location.startsWith("here:"_L1); }

QStringList PlaceFolder::capabilities(const QString &location)
{
    const QStringList everything{u"list"_s, u"watch"_s, u"newFolder"_s, u"rename"_s, u"copy"_s, u"bin"_s};
    if (location.startsWith("here:/"_L1) || location == "workspace"_L1)
        return everything;
    if ((location.startsWith("agent:"_L1) || location.startsWith("project:"_L1))
        && !Taos::Files::root(location).isEmpty())
        return {u"list"_s, u"watch"_s, u"newFolder"_s, u"bin"_s};
    if (location == "photos"_L1)
        return {u"list"_s, u"bin"_s};
    if (!ownRoute(location).isEmpty())
        return {u"list"_s};
    return {};
}

void PlaceFolder::setState(const QString &s, const QString &err)
{
    FilesEngine::setState(s, err);
    if (s == "ready"_L1)
        setReason(m_entries.isEmpty() ? u"empty"_s : QString());
    else if (s == "loading"_L1)
        setReason({});
    else
        setReason(m_nextReason.isEmpty() ? u"error"_s : m_nextReason);
}

void PlaceFolder::setReason(const QString &reason)
{
    if (reason == m_reason)
        return;
    m_reason = reason;
    Q_EMIT reasonChanged();
}

/// Nothing can be shown: no rows of before stay, and the reason is said.
void PlaceFolder::fail(const QString &reason, const QString &state, const QString &text)
{
    m_entries = {};
    showRows();
    m_nextReason = reason;
    setState(state, text);
    m_nextReason.clear();
}

void PlaceFolder::load()
{
    if (!local()) {
        FilesEngine::load();
        return;
    }
    if (!m_active)
        return;
    watch();
    list();
}

void PlaceFolder::watch()
{
    if (local())
        setLive(m_dirWatch.watch(localDir(m_path)));
    else if (ownRoute(m_location).isEmpty())
        FilesEngine::watch(); // photos and shared folders have no watch route
}

void PlaceFolder::unwatch()
{
    m_dirWatch.stop();
    m_settle.stop();
    FilesEngine::unwatch();
}

void PlaceFolder::fetchStats()
{
    if (!local() && ownRoute(m_location).isEmpty())
        FilesEngine::fetchStats();
}

void PlaceFolder::list()
{
    if (local()) {
        scan();
        return;
    }
    if (!client())
        return;
    const QString route = ownRoute(m_location);
    QJsonObject query;
    if (m_location == "photos"_L1 && !m_path.isEmpty())
        query.insert(u"path"_s, m_path);
    Taos::Reply *reply = route.isEmpty() ? Taos::Files(client()).list(m_location, m_path)
                                         : client()->http(u"GET"_s, route, query);
    const int gen = m_gen;
    reply->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_gen || !m_active)
            return;
        if (r.ok() && r.value.isArray()) {
            if (m_framed)
                return; // the watch already delivered something newer
            QJsonArray rows = r.value.toArray();
            if (m_location.startsWith("shared:"_L1)) { // a flat list of files, sizes in MB
                for (qsizetype i = 0; i < rows.size(); ++i) {
                    QJsonObject o = rows.at(i).toObject();
                    const QJsonValue mb = o.value(u"size_mb"_s);
                    o.insert(u"size"_s, mb.isDouble() ? std::round(mb.toDouble() * 1048576.0) : -1.0);
                    rows[i] = o;
                }
            }
            apply(rows);
            return;
        }
        const auto kind = r.ok() ? Taos::Error::Decode : r.error.kind();
        // the words are ours: the controller's and the transport's may name an address
        if (kind == Taos::Error::NotFound && !m_path.isEmpty()) {
            vanished();
        } else if (kind == Taos::Error::Forbidden || kind == Taos::Error::NotFound) {
            unwatch();
            fail(kind == Taos::Error::Forbidden ? u"refused"_s : u"missing"_s, u"refused"_s,
                 kind == Taos::Error::Forbidden ? u"You do not have access to these files."_s
                                                : u"This place is not there any more."_s);
        } else if (kind == Taos::Error::Unauthenticated) {
            unwatch();
            fail(u"signedout"_s, u"error"_s, stateWords(u"signedout"_s));
        } else {
            const QString reason = kind == Taos::Error::Network ? u"offline"_s : u"error"_s;
            if (m_state == "ready"_L1) {
                setReason(reason);
                say(stateWords(reason) + u". What you see may be out of date."_s);
            } else {
                fail(reason, u"error"_s, stateWords(reason));
            }
        }
    });
}

} // namespace Taos::FilesApp

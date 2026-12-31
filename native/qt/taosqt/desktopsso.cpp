// SPDX-License-Identifier: AGPL-3.0-or-later
#include "taosqt/desktopsso.h"

#include <iterator>

#include <QDateTime>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalSocket>

using namespace Qt::StringLiterals;

namespace Taos {

QString DesktopSso::defaultSocketPath()
{
    const QString env = qEnvironmentVariable("TAOS_DESKTOP_SSO_SOCKET");
    return env.isEmpty() ? u"/run/taos-sso/desktop-sso.sock"_s : env;
}

DesktopSso::DesktopSso(const QString &socketPath, const QUrl &baseUrl, DesktopSessionTokenSource *store, const QString &kind, QObject *parent)
    : QObject(parent), m_socket(socketPath), m_base(baseUrl), m_store(store), m_kind(kind)
{
    m_timer.setInterval(5000);
    connect(&m_timer, &QTimer::timeout, this, &DesktopSso::tick);
    m_retry.setSingleShot(true);
    connect(&m_retry, &QTimer::timeout, this, &DesktopSso::acquire);
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, [this] {
        if (!m_retry.isActive())
            return; // signed in, or asking right now
        watchSocket();
        if (!QFile::exists(m_socket))
            return;
        m_pause = 0; // the service may need a moment after its socket is there: short pauses again
        m_retry.stop();
        acquire();
    });
}

// One line out, one line back. A nested event loop keeps the caller's own servers (tests) alive.
QByteArray DesktopSso::request(const QByteArray &line, bool *reached)
{
    *reached = false;
    QLocalSocket s;
    QEventLoop loop;
    QTimer guard;
    guard.setSingleShot(true);
    QByteArray buf;
    connect(&guard, &QTimer::timeout, &loop, &QEventLoop::quit);
    connect(&s, &QLocalSocket::connected, &s, [&] { s.write(line + "\n"); });
    connect(&s, &QLocalSocket::readyRead, &s, [&] {
        buf += s.readAll();
        if (buf.contains('\n') || buf.size() > 8192)
            loop.quit();
    });
    connect(&s, &QLocalSocket::disconnected, &loop, &QEventLoop::quit);
    connect(&s, &QLocalSocket::errorOccurred, &loop, &QEventLoop::quit);
    guard.start(4000);
    s.connectToServer(m_socket);
    loop.exec();
    const int nl = buf.indexOf('\n');
    if (nl < 0)
        return {};
    *reached = true;
    return buf.left(nl);
}

void DesktopSso::acquire()
{
    if (m_asking)
        return; // the request runs its own event loop, so a timer can come in here
    m_asking = true;
    connect(this, &DesktopSso::finished, this, [this](Result r) {
        if (r == Unlinked || r == Unpaired || r == Refused) m_dueAt = QDateTime::currentMSecsSinceEpoch() + 600000;
        else if (r != Issued) m_dueAt = QDateTime::currentMSecsSinceEpoch() + 30000;
        m_asking = false;
        if (m_wait)
            r == NoSocket || r == Unpaired ? waitAgain() : stopWaiting();
    }, Qt::SingleShotConnection);
    if (m_store->signedOut()) {
        Q_EMIT finished(SignedOut);
        return;
    }
    const QByteArray cur = m_store->stored();
    if (!cur.isEmpty() && cur != m_ours) {
        Q_EMIT finished(NotOurs); // a password sign-in (or another source) owns the file: leave it
        return;
    }
    if (!QFile::exists(m_socket)) {
        Q_EMIT finished(NoSocket);
        return;
    }
    bool reached = false;
    const QJsonObject r = QJsonDocument::fromJson(request(QJsonDocument(QJsonObject{{u"op"_s, u"session"_s}, {u"kind"_s, m_kind}}).toJson(QJsonDocument::Compact), &reached)).object();
    if (!reached) {
        Q_EMIT finished(NoSocket);
        return;
    }
    const QString error = r.value(u"error"_s).toString();
    static const QStringList refused{u"not_opted_in"_s, u"approval_denied"_s, u"approver_mismatch"_s};
    const bool waiting = error == u"pending_approval"_s;
    if (error == u"unlinked"_s || error == u"unpaired"_s || waiting || refused.contains(error)) {
        // No session for this person here: whatever we stored is dead at the hub too.
        if (!m_ours.isEmpty() && m_store->stored() == m_ours)
            QFile::remove(m_store->path());
        m_ours.clear();
        m_store->setAccountUnlinked(error == u"unlinked"_s);
        m_store->setSignInPending(waiting);
        Q_EMIT finished(error == u"unlinked"_s ? Unlinked : error == u"unpaired"_s ? Unpaired : waiting ? Pending : Refused);
        return;
    }
    const QString token = r.value(u"session"_s).toString();
    if (token.isEmpty()) {
        Q_EMIT finished(Failed);
        return;
    }
    // A worker node's answer names the hub the session belongs to; only an http(s) URL with a host is taken.
    QUrl base = m_base;
    const QUrl named(r.value(u"base_url"_s).toString());
    if (named.isValid() && (named.scheme() == u"http"_s || named.scheme() == u"https"_s) && !named.host().isEmpty())
        base = named;
    const QJsonObject snap{{u"v"_s, 1}, {u"base_url"_s, base.toString()}, {u"user_agent"_s, r.value(u"user_agent"_s)},
                           {u"session"_s, token}, {u"csrf"_s, r.contains(u"csrf"_s) ? r.value(u"csrf"_s) : QJsonValue(QJsonValue::Null)}};
    const QByteArray json = QJsonDocument(snap).toJson(QJsonDocument::Compact);
    m_store->remember(json);
    if (m_store->stored() != json) {
        Q_EMIT finished(Failed); // could not be written owner-only: say so, do not pretend
        return;
    }
    m_ours = json;
    m_store->setAccountUnlinked(false);
    m_store->setSignInPending(false);
    const int expires = qMax(120, r.value(u"expires_in"_s).toInt(86400));
    m_renewMs = qMin(expires / 2, 12 * 3600) * 1000;
    m_dueAt = QDateTime::currentMSecsSinceEpoch() + m_renewMs;
    Q_EMIT finished(Issued);
}

void DesktopSso::tick()
{
    if (m_store->signedOut())
        return;
    const QByteArray cur = m_store->stored();
    if (!cur.isEmpty() && cur != m_ours)
        return; // someone else's session: leave it
    const bool vanished = cur.isEmpty() && !m_ours.isEmpty(); // the controller refused it and an app removed it
    if (!vanished && QDateTime::currentMSecsSinceEpoch() < m_dueAt)
        return;
    acquire();
}

void DesktopSso::run()
{
    m_timer.start();
    acquire();
}

void DesktopSso::waitAgain()
{
    // TAOS_SSO_RETRY_MS is the longest pause (one minute); the first ones are shorter: 2, 5, 10 and 30 s.
    static constexpr int parts[] = {30, 12, 6, 2, 1};
    bool ok = false;
    const int set = qEnvironmentVariableIntValue("TAOS_SSO_RETRY_MS", &ok);
    const int longest = ok && set > 0 ? set : 60000;
    m_timer.stop(); // it wakes every 5 s: not while there is nobody to ask
    m_retry.start(longest / parts[m_pause]);
    m_pause = qMin(m_pause + 1, int(std::size(parts)) - 1);
    watchSocket();
}

void DesktopSso::stopWaiting()
{
    m_pause = 0;
    m_retry.stop();
    if (!m_timer.isActive())
        m_timer.start();
}

void DesktopSso::watchSocket()
{
    const QString folder = QFileInfo(m_socket).absolutePath();
    const QString want = QFileInfo::exists(folder) ? folder : QFileInfo(folder).absolutePath();
    const QStringList now = m_watcher.directories();
    if (now == QStringList{want})
        return;
    if (!now.isEmpty())
        m_watcher.removePaths(now);
    m_watcher.addPath(want);
}

void DesktopSso::stop()
{
    // Stopping the service is not a sign-out: restarting the shell pieces must not sign anyone out. Logging out
    // (`taos-session logout`, the launcher's Log out) revokes at the controller and removes the file.
    m_timer.stop();
    m_retry.stop();
}

} // namespace Taos

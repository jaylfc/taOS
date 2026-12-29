// SPDX-License-Identifier: AGPL-3.0-or-later
// The session half of the controller feed: who is signed in, and what happens when that changes. The desktop's
// session file and its folder are watched (it is replaced by rename). A change drops both connections; the toasts
// stay only when the controller says the new session is the same person on the same controller.
#include "controllerfeed.h"

#include <QDir>
#include <QFileInfo>
#include <QJsonDocument>

#include "controllerhttp.h"
#include "presenter.h"
#include "ssestream.h"
#include "wsclient.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

namespace {
constexpr int kSettleMs = 200; // a file written in place is briefly empty: let it settle

/// The person in an /auth/me answer: their id, empty on an install without ids, nothing when it cannot be told.
std::optional<QString> personIn(int status, const QByteArray &body)
{
    const QJsonValue user = QJsonDocument::fromJson(body).object()[u"user"_s];
    if (status != 200 || !user.isObject())
        return std::nullopt;
    return user[u"id"_s].toString();
}
} // namespace

void ControllerFeed::watchSession()
{
    if (m_o.runtimeDir.isEmpty())
        return;
    const QString dir = QDir(m_o.runtimeDir).filePath(u"taos"_s);
    if (!QFileInfo::exists(dir) && QDir().mkpath(dir)) // there must be a folder to watch before the first sign-in
        QFile::setPermissions(dir, QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
    m_settle.setSingleShot(true);
    m_settle.setInterval(kSettleMs);
    const auto changed = [this] {
        if (!m_settle.isActive())
            m_settle.start();
    };
    connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, changed);
    connect(&m_watch, &QFileSystemWatcher::fileChanged, this, changed);
    connect(&m_settle, &QTimer::timeout, this, [this] {
        rewatch();
        sessionChanged();
    });
    rewatch();
}

void ControllerFeed::rewatch()
{
    const QDir run(m_o.runtimeDir);
    for (const QString &path : {m_o.runtimeDir, run.filePath(u"taos"_s), run.filePath(u"taos/session"_s)})
        if (QFileInfo::exists(path) && !m_watch.files().contains(path) && !m_watch.directories().contains(path))
            m_watch.addPath(path); // a replaced file has lost its watch
}

bool ControllerFeed::sessionChanged()
{
    Taos::Shell::Credentials now = m_http->credentials();
    if (!now.valid())
        now = {};
    if (now.baseUrl == m_session.baseUrl && now.session == m_session.session && now.userAgent == m_session.userAgent)
        return false;
    const bool sameController = now.baseUrl == m_session.baseUrl;
    m_session = now;
    ++m_epoch; // whatever was asked under the old session is no longer wanted
    m_verifying = false;
    m_http->forgetCsrf();
    disconnectAll();
    if (!now.valid()) {
        forgetAccount(); // signed out: nothing to connect with until the file is back
        return true;
    }
    if (!sameController || !m_person || m_person->isEmpty()) {
        forgetAccount(); // cannot be the same person, or cannot be told
        connectAll();
        return true;
    }
    m_verifying = true; // nothing is connected or answered until the controller has said who this is
    m_http->get(u"/auth/me"_s, guarded([this](int status, const QByteArray &body) {
        const std::optional<QString> person = personIn(status, body);
        m_verifying = false;
        if (person != m_person)
            forgetAccount();
        m_person = person;
        const auto held = std::exchange(m_held, {});
        for (const auto &[id, why] : held)
            failed(id, why);
        connectAll();
    }));
    return true;
}

ControllerHttp::Done ControllerFeed::guarded(ControllerHttp::Done done)
{
    return [this, epoch = m_epoch, done = std::move(done)](int status, const QByteArray &body) {
        sessionChanged();
        if (epoch == m_epoch)
            done(status, body);
    };
}

void ControllerFeed::withPerson(const std::function<void()> &then)
{
    if (m_person) {
        then();
        return;
    }
    m_http->get(u"/auth/me"_s, guarded([this, then](int status, const QByteArray &body) {
        m_person = personIn(status, body);
        if (m_person)
            then();
    }));
}

void ControllerFeed::disconnectAll()
{
    m_sse->stop();
    m_ws->close();
    m_chatRetry.stop();
    m_recheck.stop();
    m_chatBackoff = m_o.reconnectMinMs;
    setChatting(false);
    m_channels.clear();
}

void ControllerFeed::connectAll()
{
    m_sse->start();
    connectChat();
}

void ControllerFeed::forgetAccount()
{
    const QList<quint32> ids = m_items.keys();
    m_items.clear();
    m_byChannel.clear();
    m_byDecision.clear();
    m_bellRows.clear();
    m_offered.clear();
    m_unfetched = false;
    m_closed.clear();
    m_closedOrder.clear();
    m_pending.clear();
    m_held.clear();
    m_lastMessage.clear();
    m_seen.clear();
    m_seenOrder.clear();
    m_lostAt = 0;
    m_person.reset();
    for (const quint32 id : ids)
        m_hub->closeExternal(id, 3);
}

} // namespace Taos::Notifyd

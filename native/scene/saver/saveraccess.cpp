// SPDX-License-Identifier: AGPL-3.0-or-later
#include "saveraccess.h"
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileSystemWatcher>
#include <QJsonDocument>
#include <QLocalSocket>
#include <QNetworkReply>
#include <QRandomGenerator>
#include <QUrl>
#include <QUrlQuery>
#include <unistd.h>

namespace saver {
namespace {
// The activity address the key's `path` must be exactly (commit 2 item 4).
constexpr const char *ActivityPath = "/api/saver/v1/activity";
// Answers over 1 MiB are refused (commit 2 item 4).
constexpr qint64 MaxAnswerBytes = 1024 * 1024;
// The feed is read every 2 s while it plays (commit 2 item 4); the hub allows 2 requests a second per key.
constexpr int FetchMs = 2000;
// The key ask's backoff: 30 s, then 60 s, at most every 5 min (commit 2 item 2).
constexpr int RetryFirstMs = 30000;
constexpr int RetryMaxMs = 300000;
// A 429/503 waits 5 s and keeps nothing older than 60 s (commit 2 item 4).
constexpr int BusyWaitMs = 5000;
constexpr qint64 BusyKeepMs = 60000;
} // namespace

SaverAccess::SaverAccess(const QString &socketPath, const QString &sessionPath, bool lockedAtStart, QObject *parent)
    : QObject(parent), m_socketPath(socketPath), m_sessionPath(sessionPath), m_lockedAtStart(lockedAtStart) {
    // A new random `lock` value for every start with --locked (commit 2 item 5): 32 hex characters.
    if (m_lockedAtStart) {
        QString hex;
        for (int i = 0; i < 32; ++i)
            hex += QString::number(QRandomGenerator::system()->bounded(16), 16);
        m_lock = hex;
    }
    m_fetchTimer.setInterval(FetchMs);
    connect(&m_fetchTimer, &QTimer::timeout, this, &SaverAccess::fetchActivity);
}

void SaverAccess::setLockSource(LockSource source) { m_lockSource = std::move(source); }

bool SaverAccess::locked() const {
    if (m_lockedAtStart) return true;
    return m_lockSource && m_lockSource();
}

QByteArray SaverAccess::feed() const { return m_haveFeed ? m_feed.feed() : QByteArray(); }
QString SaverAccess::level() const { return m_level; }

QString SaverAccess::sessionBaseUrl() const {
    QFile f(m_sessionPath);
    if (!f.open(QIODevice::ReadOnly)) return QString();
    const QJsonDocument doc = QJsonDocument::fromJson(f.readAll());
    if (!doc.isObject()) return QString();
    return doc.object().value("base_url").toString();
}

void SaverAccess::start() {
    if (m_running) return;
    m_running = true;
    // Watch the session file and its directory (commit 2 item 1): gone or a signed-out mark drops everything.
    auto *watcher = new QFileSystemWatcher(this);
    const QDir dir(QFileInfo(m_sessionPath).absolutePath());
    if (dir.exists()) watcher->addPath(dir.absolutePath());
    watcher->addPath(m_sessionPath);
    connect(watcher, &QFileSystemWatcher::fileChanged, this, &SaverAccess::sessionChanged);
    connect(watcher, &QFileSystemWatcher::directoryChanged, this, &SaverAccess::sessionChanged);
    sessionChanged();
}

void SaverAccess::stop() {
    m_running = false;
    m_fetchTimer.stop();
    m_keyTimer.stop();
    m_retryTimer.stop();
    m_key.clear();
    m_level.clear();
    Q_EMIT keyDropped();
}

void SaverAccess::sessionChanged() {
    if (!m_running) return;
    // Gone or a signed-out mark: drop the key, the feed and all text at once (commit 2 item 1).
    const QFileInfo fi(m_sessionPath);
    const bool signedOut = QFileInfo::exists(fi.absolutePath() + "/signed-out");
    if (!fi.exists() || signedOut) {
        m_key.clear();
        m_level.clear();
        m_fetchTimer.stop();
        Q_EMIT keyDropped();
        return;
    }
    // Owner-only checks (the DesktopSessionTokenSource rule): never trust a file someone else owns or can read.
    constexpr auto others = QFileDevice::ReadGroup | QFileDevice::WriteGroup | QFileDevice::ExeGroup
        | QFileDevice::ReadOther | QFileDevice::WriteOther | QFileDevice::ExeOther;
    const QFileInfo di(fi.absolutePath());
    if (fi.isSymLink() || fi.ownerId() != ::getuid() || (fi.permissions() & others)
        || !di.isDir() || di.isSymLink() || di.ownerId() != ::getuid() || (di.permissions() & others)) {
        m_key.clear();
        m_level.clear();
        m_fetchTimer.stop();
        Q_EMIT keyDropped();
        return;
    }
    m_baseUrl = sessionBaseUrl();
    if (m_key.isEmpty()) askKey();
}

void SaverAccess::askKey() {
    if (!m_running) return;
    auto *socket = new QLocalSocket(this);
    connect(socket, &QLocalSocket::connected, this, [this, socket] {
        socket->write(QJsonDocument(QJsonObject{{"op", "saver"}}).toJson(QJsonDocument::Compact) + "\n");
    });
    connect(socket, &QLocalSocket::readyRead, this, [this, socket] {
        const QByteArray line = socket->readLine();
        if (line.isEmpty()) return;
        keyAnswered(line);
        socket->deleteLater();
    });
    connect(socket, &QLocalSocket::errorOccurred, this, [this, socket] {
        // The socket is not there or refused: nothing on the screen says so; ask again after the backoff.
        socket->deleteLater();
        scheduleRetry();
    });
    socket->connectToServer(m_socketPath);
}

void SaverAccess::scheduleRetry() {
    m_retryTimer.setSingleShot(true);
    connect(&m_retryTimer, &QTimer::timeout, this, &SaverAccess::askKey, Qt::UniqueConnection);
    m_retryTimer.start(m_retryWait);
    m_retryWait = qMin(m_retryWait * 2, RetryMaxMs);
}

void SaverAccess::keyAnswered(const QByteArray &line) {
    const QJsonDocument doc = QJsonDocument::fromJson(line);
    if (!doc.isObject()) {
        scheduleRetry();
        return;
    }
    const QJsonObject answer = doc.object();
    if (answer.contains("error")) {
        // A scene without agents, or a refusal: ask again after the backoff. Nothing on the screen says so.
        scheduleRetry();
        return;
    }
    const QString key = answer.value("key").toString();
    const QString path = answer.value("path").toString();
    const QString base = answer.value("base_url").toString();
    // The key's base_url must equal the session file's, else no key (commit 2 item 3). The path must be
    // exactly the activity address (commit 2 item 4).
    if (key.isEmpty() || path != QLatin1String(ActivityPath) || base != m_baseUrl) {
        scheduleRetry();
        return;
    }
    m_key = key;
    m_keyPath = path;
    m_retryWait = RetryFirstMs;
    // Ask for a new key at half of expires_in (commit 2 item 4).
    const int expiresIn = answer.value("expires_in").toInt(3600);
    m_keyTimer.setSingleShot(true);
    connect(&m_keyTimer, &QTimer::timeout, this, &SaverAccess::askKey, Qt::UniqueConnection);
    m_keyTimer.start(qMax(1, expiresIn / 2) * 1000);
    // Start reading the feed every 2 s while it plays (commit 2 item 4).
    m_fetchTimer.start();
    fetchActivity();
}

void SaverAccess::fetchActivity() {
    if (m_key.isEmpty() || !m_running) return;
    QUrl url(m_baseUrl + QLatin1String(ActivityPath));
    QUrlQuery query;
    query.addQueryItem("locked", locked() ? "1" : "0");
    if (!m_lock.isEmpty()) query.addQueryItem("lock", m_lock);
    if (!m_boot.isEmpty()) query.addQueryItem("boot", m_boot);
    if (m_after > 0) query.addQueryItem("after", QString::number(m_after));
    url.setQuery(query);
    QNetworkRequest request(url);
    request.setRawHeader("Authorization", QByteArray("Bearer ") + m_key.toUtf8());
    auto *reply = m_net.get(request);
    // The 5 s timeout (commit 2 item 4) is a timer on the reply, not a member: QNetworkReply has none.
    auto *timeout = new QTimer(reply);
    timeout->setSingleShot(true);
    connect(timeout, &QTimer::timeout, reply, [reply] { reply->abort(); });
    connect(reply, &QNetworkReply::finished, timeout, &QTimer::stop);
    timeout->start(5000);
    connect(reply, &QNetworkReply::finished, this, &SaverAccess::activityAnswered);
}

void SaverAccess::activityAnswered() {
    auto *reply = qobject_cast<QNetworkReply *>(sender());
    if (!reply) return;
    reply->deleteLater();
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    const QByteArray body = reply->readAll();
    if (body.size() > MaxAnswerBytes) {
        // An answer over 1 MiB is refused (commit 2 item 4).
        return;
    }
    if (status == 401 || status == 403) {
        // The key no longer stands: drop it and ask again after the backoff (commit 2 items 2 and 4).
        m_key.clear();
        m_fetchTimer.stop();
        scheduleRetry();
        return;
    }
    if (status == 429 || status == 503) {
        // Wait 5 s and keep nothing older than 60 s (commit 2 item 4).
        m_fetchTimer.stop();
        QTimer::singleShot(BusyWaitMs, this, &SaverAccess::fetchActivity);
        return;
    }
    if (status != 200) return;
    const QJsonDocument doc = QJsonDocument::fromJson(body);
    if (!doc.isObject()) return;
    const QJsonObject answer = doc.object();
    // The level is set together with the feed of the same answer (commit 2 item 6).
    const QString level = answer.value("level").toString();
    if (level.isEmpty()) return;
    const double pcTime = QDateTime::currentMSecsSinceEpoch() / 1000.0;
    if (!m_feed.apply(QJsonDocument(answer).toJson(QJsonDocument::Compact), pcTime, level)) return;
    m_boot = answer.value("boot").toString();
    m_after = qMax(m_after, static_cast<qint64>(answer.value("seq").toDouble()));
    m_level = level;
    m_haveFeed = true;
    Q_EMIT feedReady(m_feed.feed(), level);
}

} // namespace saver
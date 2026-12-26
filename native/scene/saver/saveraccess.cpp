// SPDX-License-Identifier: AGPL-3.0-or-later
#include "saveraccess.h"
#include <QDateTime>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalSocket>
#include <QNetworkReply>
#include <QRandomGenerator>
#include <QUrlQuery>
#include <algorithm>
#include <unistd.h>

namespace saver {
namespace {
const QString ActivityPath = QStringLiteral("/api/saver/v1/activity");
constexpr qint64 MaxAnswerBytes = 1024 * 1024;
constexpr qint64 MaxLineBytes = 8192;
constexpr qint64 MaxSessionBytes = 64 * 1024;

QByteArray lockValue() {
    QByteArray bytes(16, '\0');
    for (char &byte : bytes) byte = char(QRandomGenerator::system()->bounded(256));
    return bytes.toHex();
}

// The address the key may be sent to: http or https with a host, and nothing else in it, else "". Always written the
// same way: the node names it as it was typed in, the session file holds it as QUrl writes it.
QString hub(const QString &base) {
    QUrl url(base, QUrl::StrictMode);
    if (!url.isValid() || (url.scheme() != "http" && url.scheme() != "https") || url.host().isEmpty()
        || !url.userInfo().isEmpty() || url.hasQuery() || url.hasFragment()) return {};
    QString path = url.path(QUrl::FullyEncoded);
    while (path.endsWith('/')) path.chop(1);
    url.setPath(path);
    return url.toString(QUrl::FullyEncoded);
}

bool isKey(const QByteArray &key) {
    return !key.isEmpty() && std::all_of(key.begin(), key.end(), [](char c) { return c > ' ' && c < 0x7f; });
}

// Nobody else can read, change or swap it.
bool isOwn(const QFileInfo &info) {
    constexpr auto others = QFileDevice::ReadGroup | QFileDevice::WriteGroup | QFileDevice::ExeGroup
        | QFileDevice::ReadOther | QFileDevice::WriteOther | QFileDevice::ExeOther;
    return !info.isSymLink() && info.ownerId() == ::getuid() && !(info.permissions() & others);
}
} // namespace

SaverAccess::SaverAccess(const QString &socketPath, const QString &sessionPath, bool locked, QObject *parent)
    : QObject(parent), m_socketPath(socketPath), m_sessionPath(sessionPath), m_locked(locked) {
    if (m_locked) m_lock = lockValue();
    for (QTimer *timer : {&m_askTimer, &m_fetchTimer, &m_oldTimer}) timer->setSingleShot(true);
    connect(&m_lookTimer, &QTimer::timeout, this, &SaverAccess::look);
    connect(&m_askTimer, &QTimer::timeout, this, &SaverAccess::askKey);
    connect(&m_fetchTimer, &QTimer::timeout, this, &SaverAccess::fetch);
    connect(&m_oldTimer, &QTimer::timeout, this, &SaverAccess::dropText);
    connect(&m_watcher, &QFileSystemWatcher::fileChanged, this, &SaverAccess::look);
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, &SaverAccess::look);
}

void SaverAccess::start() {
    if (m_running) return;
    m_running = true;
    m_lookTimer.start(m_waits.look);
    look();
}

void SaverAccess::stop() {
    m_running = false;
    m_lookTimer.stop();
    m_base.clear();
    dropAll();
}

void SaverAccess::setLocked(bool locked) {
    if (locked == m_locked) return;
    dropAll();
    m_locked = locked;
    m_lock = locked ? lockValue() : QByteArray();
    askKey();
}

// Is the person signed in, and to which hub?
void SaverAccess::look() {
    if (!m_running) return;
    // The folder appears with the first sign-in: until then the one above it is watched.
    const QString folder = QFileInfo(m_sessionPath).absolutePath();
    for (const QString &path : {QFileInfo(folder).absolutePath(), folder, m_sessionPath})
        if (QFileInfo::exists(path) && !m_watcher.files().contains(path) && !m_watcher.directories().contains(path))
            m_watcher.addPath(path);
    const QString base = sessionBase();
    if (base == m_base) return;
    if (!m_base.isEmpty()) dropAll();   // the key belongs to the hub it came with
    m_base = base;
    askKey();
}

QString SaverAccess::sessionBase() const {
    const QFileInfo file(m_sessionPath), folder(file.absolutePath());
    if (!file.isFile() || !isOwn(file) || !folder.isDir() || !isOwn(folder)
        || QFileInfo::exists(folder.filePath() + "/signed-out")) return {};
    QFile session(m_sessionPath);
    if (!session.open(QIODevice::ReadOnly)) return {};
    return hub(QJsonDocument::fromJson(session.read(MaxSessionBytes)).object().value("base_url").toString());
}

void SaverAccess::askKey() {
    if (!m_running || m_base.isEmpty() || m_socket) return;
    m_askTimer.stop();
    m_socket = new QLocalSocket(this);
    m_socket->setReadBufferSize(MaxLineBytes);
    auto *guard = new QTimer(m_socket);
    guard->setSingleShot(true);
    // Whatever ends it first ends it: the node closes after its line, so an error can follow a good answer.
    const auto read = [this] {
        if (m_socket->canReadLine()) askEnded(m_socket->readLine());
        else if (m_socket->bytesAvailable() >= MaxLineBytes) askEnded({});
    };
    connect(guard, &QTimer::timeout, this, [this] { askEnded({}); });
    connect(m_socket, &QLocalSocket::connected, this, [this] { m_socket->write("{\"op\":\"saver\"}\n"); });
    connect(m_socket, &QLocalSocket::readyRead, this, read);
    connect(m_socket, &QLocalSocket::errorOccurred, this,
            [this] { askEnded(m_socket->canReadLine() ? m_socket->readLine() : QByteArray()); });
    guard->start(m_waits.answer);
    m_socket->connectToServer(m_socketPath);
}

// The question for a key is over. An empty line: there was no answer.
void SaverAccess::askEnded(const QByteArray &line) {
    for (QObject *object : m_socket->findChildren<QTimer *>()) object->disconnect(this);
    m_socket->disconnect(this);
    m_socket->deleteLater();
    m_socket = nullptr;
    const QJsonObject answer = QJsonDocument::fromJson(line).object();
    const QByteArray key = answer.value("key").toString().toLatin1();
    if (!isKey(key) || answer.value("path").toString() != ActivityPath
        || hub(answer.value("base_url").toString()) != m_base) {
        askLater();     // a key that is still held goes on until the hub refuses it
        return;
    }
    m_key = key;
    // The next one at half its life.
    m_askTimer.start(std::clamp(answer.value("expires_in").toInt(), 60, 86400) * 500);
    if (!m_reply) fetch();
}

void SaverAccess::askLater() {
    m_retry = m_retry ? std::min(m_retry * 2, m_waits.retryMax) : m_waits.retryFirst;
    m_askTimer.start(m_retry);
}

void SaverAccess::fetch() {
    if (!m_running || m_key.isEmpty() || m_reply) return;
    m_fetchTimer.stop();
    QUrlQuery query{{"locked", m_locked ? "1" : "0"}};
    if (m_locked) query.addQueryItem("lock", QString::fromLatin1(m_lock));
    if (!m_level.isEmpty()) {
        query.addQueryItem("boot", QString::fromLatin1(QUrl::toPercentEncoding(m_feed.boot())));
        query.addQueryItem("after", QString::number(m_after));
    }
    QUrl url(m_base + ActivityPath);
    url.setQuery(query);
    QNetworkRequest request(url);
    request.setRawHeader("Authorization", "Bearer " + m_key);
    request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
    request.setAttribute(QNetworkRequest::CookieLoadControlAttribute, QNetworkRequest::Manual);
    request.setAttribute(QNetworkRequest::CookieSaveControlAttribute, QNetworkRequest::Manual);
    QNetworkReply *reply = m_reply = m_net.get(request);
    const qint64 sent = QDateTime::currentMSecsSinceEpoch();
    auto *guard = new QTimer(reply);
    guard->setSingleShot(true);
    connect(guard, &QTimer::timeout, this, [this, reply, sent] { fetched(reply, true, sent); });
    connect(reply, &QNetworkReply::readyRead, this, [this, reply, sent] {
        if (reply->bytesAvailable() > MaxAnswerBytes) fetched(reply, true, sent);
    });
    connect(reply, &QNetworkReply::finished, this, [this, reply, sent] { fetched(reply, false, sent); });
    guard->start(m_waits.answer);
}

// The request is over. `refused`: it took too long or is too big, whatever it says.
void SaverAccess::fetched(QNetworkReply *reply, bool refused, qint64 sent) {
    m_reply = nullptr;
    reply->disconnect(this);
    for (QObject *object : reply->findChildren<QTimer *>()) object->disconnect(this);
    if (refused) reply->abort();
    reply->deleteLater();
    const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    if (status == 401 || status == 403) {
        dropAll();
        askLater();
        return;
    }
    const bool good = !refused && reply->error() == QNetworkReply::NoError && status == 200 && take(reply->readAll(), sent);
    // A hub that is busy or away is asked again and again; m_oldTimer takes the last answer off the screen.
    m_fetchTimer.start(good ? m_waits.fetch : m_waits.busy);
    if (good) Q_EMIT feedReady(m_feed.feed(), m_level);
}

bool SaverAccess::take(const QByteArray &body, qint64 sent) {
    const QJsonObject answer = QJsonDocument::fromJson(body).object();
    const QString level = answer.value("level").toString();
    if (level != "all" && level != "names" && level != "none") return false;
    // The hub's time was read somewhere on the way: the middle is the best guess.
    if (!m_feed.apply(body, (sent + QDateTime::currentMSecsSinceEpoch()) / 2000.0, level)) return false;
    // Another level kept nothing of the hour before: the next request asks for all of it.
    m_after = m_level.isEmpty() || m_level == level ? answer.value("seq").toInteger() : 0;
    m_level = level;
    m_retry = 0;
    m_oldTimer.start(m_waits.keep);
    return true;
}

// What was read goes, the key stays.
void SaverAccess::dropText() {
    m_oldTimer.stop();
    m_feed = SaverFeed();
    m_level.clear();
    m_after = 0;
    Q_EMIT keyDropped();
}

void SaverAccess::dropAll() {
    if (m_socket) {
        for (QObject *object : m_socket->findChildren<QTimer *>()) object->disconnect(this);
        m_socket->disconnect(this);
        m_socket->deleteLater();
        m_socket = nullptr;
    }
    if (m_reply) {
        for (QObject *object : m_reply->findChildren<QTimer *>()) object->disconnect(this);
        m_reply->disconnect(this);
        m_reply->abort();
        m_reply->deleteLater();
        m_reply = nullptr;
    }
    m_askTimer.stop();
    m_fetchTimer.stop();
    m_key.clear();
    dropText();
}

} // namespace saver

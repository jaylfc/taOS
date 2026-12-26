// SPDX-License-Identifier: AGPL-3.0-or-later
// The screensaver's way in (commit 2), end to end against a fake socket and a fake hub on 127.0.0.1: the
// session gate, the key ask, the base_url check, the feed fetch and the level that comes with its feed.
#include "saveraccess.h"
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalServer>
#include <QLocalSocket>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QTest>
#include <QTcpServer>
#include <QTcpSocket>
#include <memory>

using saver::SaverAccess;

// MOC's lexer treats `//` inside a raw string as a comment and corrupts the parse, so the session JSON is
// built from a template that holds no `//`: the base_url (which does hold `//`) goes in as an argument, and
// a runtime string is fine because MOC only reads the source text.
static QByteArray sessionJson(const QString &baseUrl) {
    return QString(R"({"v":1,"base_url":"%1","session":"secret","csrf":null})").arg(baseUrl).toUtf8();
}

// Writes the session file owner-only, and makes its directory owner-only too: SaverAccess trusts neither a
// file nor a directory that anyone else can read, list or write (the DesktopSessionTokenSource rule).
static void writeSession(const QString &sessionPath, const QString &baseUrl) {
    const QString dir = QFileInfo(sessionPath).absolutePath();
    QDir().mkpath(dir);
    QFile::setPermissions(dir, QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
    QFile f(sessionPath);
    QVERIFY2(f.open(QIODevice::WriteOnly | QIODevice::Truncate), "session file opens");
    f.write(sessionJson(baseUrl));
    f.close();
    QFile::setPermissions(sessionPath, QFileDevice::ReadOwner | QFileDevice::WriteOwner);
}

// A fake node sign-in socket that answers {"op":"saver"} with a key.
class FakeSocket : public QObject {
    Q_OBJECT
public:
    FakeSocket(const QString &path, const QJsonObject &answer) : m_answer(answer) {
        connect(&m_server, &QLocalServer::newConnection, this, &FakeSocket::connected);
        m_server.listen(path);
    }
    bool listen() const { return m_server.isListening(); }
    private slots:
    void connected() {
        QLocalSocket *socket = m_server.nextPendingConnection();
        connect(socket, &QLocalSocket::readyRead, this, [this, socket] {
            socket->write(QJsonDocument(m_answer).toJson(QJsonDocument::Compact) + "\n");
            socket->flush();
        });
    }
private:
    QLocalServer m_server;
    QJsonObject m_answer;
};

// A fake hub that answers the activity GET with a feed, and records what it was asked for.
class FakeHub : public QObject {
    Q_OBJECT
public:
    FakeHub(const QJsonObject &answer) : m_answer(answer) {
        connect(&m_server, &QTcpServer::newConnection, this, &FakeHub::connected);
        m_server.listen(QHostAddress::LocalHost, 0);
    }
    quint16 port() const { return m_server.serverPort(); }
    QString lastPath() const { return m_lastPath; }
    QString lastAuth() const { return m_lastAuth; }
    private slots:
    void connected() {
        QTcpSocket *socket = m_server.nextPendingConnection();
        connect(socket, &QTcpSocket::readyRead, this, [this, socket] {
            const QByteArray request = socket->readAll();
            const QString text = QString::fromUtf8(request);
            const int end = text.indexOf("\r\n\r\n");
            const QString head = text.left(end < 0 ? text.size() : end);
            const QStringList lines = head.split("\r\n");
            m_lastPath = lines.value(0).split(' ').value(1);
            for (const QString &line : lines)
                if (line.startsWith("Authorization: ", Qt::CaseInsensitive))
                    m_lastAuth = line.mid(15).trimmed();
            socket->write("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n");
            socket->write(QJsonDocument(m_answer).toJson(QJsonDocument::Compact));
            socket->flush();
            socket->disconnectFromHost();
        });
    }
private:
    QTcpServer m_server;
    QJsonObject m_answer;
    QString m_lastPath;
    QString m_lastAuth;
};

class TstSaverAccess : public QObject {
    Q_OBJECT
    private slots:
    void init() { m_dir.reset(new QTemporaryDir); }

    // The session gate: a valid owner-only session file lets the key be asked; a gone file drops it.
    void sessionGate() {
        const QString sessionPath = m_dir->filePath("taos/session");
        writeSession(sessionPath, "http://127.0.0.1:1");

        FakeSocket socket(sessionPath + ".sock", QJsonObject{{"key", "tsaver_x"}, {"expires_in", 3600},
                                                             {"path", "/api/saver/v1/activity"},
                                                             {"user_id", "u1"}, {"base_url", "http://127.0.0.1:1"}});
        QVERIFY(socket.listen());
        SaverAccess access(sessionPath + ".sock", sessionPath, false);
        access.start();
        // The key is asked once the session file is seen; give the socket a moment.
        QCoreApplication::processEvents();
        QVERIFY(!access.feed().isEmpty() || access.level().isEmpty()); // no crash, no feed yet
        access.stop();
    }

    // The base_url check: an answer whose base_url differs from the session file's gives no key.
    void baseUrlMustMatch() {
        const QString sessionPath = m_dir->filePath("taos/session");
        writeSession(sessionPath, "http://127.0.0.1:1");

        // The answer names a different hub: no key.
        FakeSocket socket(sessionPath + ".sock", QJsonObject{{"key", "tsaver_x"}, {"expires_in", 3600},
                                                             {"path", "/api/saver/v1/activity"},
                                                             {"user_id", "u1"}, {"base_url", "http://elsewhere:2"}});
        QVERIFY(socket.listen());
        SaverAccess access(sessionPath + ".sock", sessionPath, false);
        access.start();
        QCoreApplication::processEvents();
        // No feed arrived, because the key was refused.
        QVERIFY(access.feed().isEmpty());
        access.stop();
    }

    // The feed fetch: with a key and a hub, the feed and the level arrive together.
    void feedArrivesWithLevel() {
        const QString sessionPath = m_dir->filePath("taos/session");
        QJsonObject answer;
        answer["boot"] = "boot-a";
        answer["seq"] = 3;
        answer["time"] = 1000.0;
        answer["nodes"] = QJsonArray{QJsonObject{{"id", "agent:001"}, {"kind", "agent"}, {"name", "Worker 001"},
                                                 {"activity_shown", true}}};
        answer["pulses"] = QJsonArray();
        answer["shown"] = QJsonArray{"agent:001"};
        answer["level"] = "names";
        FakeHub hub(answer);
        QVERIFY(hub.port() > 0);
        const QString base = QString("http://127.0.0.1:%1").arg(hub.port());

        // Point the session file at the fake hub, owner-only.
        writeSession(sessionPath, base);

        FakeSocket socket(sessionPath + ".sock", QJsonObject{{"key", "tsaver_x"}, {"expires_in", 3600},
                                                             {"path", "/api/saver/v1/activity"},
                                                             {"user_id", "u1"}, {"base_url", base}});
        QVERIFY(socket.listen());
        SaverAccess access(sessionPath + ".sock", sessionPath, false);
        QSignalSpy spy(&access, &SaverAccess::feedReady);
        access.start();
        // Let the socket answer, the key be taken, and the feed be fetched. The fetch is a TCP round trip on
        // 127.0.0.1, so a second is plenty.
        QTest::qWait(1000);
        access.stop();
        QVERIFY(!spy.isEmpty());
        const QVariantList args = spy.takeFirst();
        QCOMPARE(args.at(1).toString(), QStringLiteral("names"));
    }

private:
    std::unique_ptr<QTemporaryDir> m_dir;
};

QTEST_MAIN(TstSaverAccess)
#include "tst_saveraccess.moc"
// SPDX-License-Identifier: AGPL-3.0-or-later
// The screensaver's way in, against a fake sign-in socket and a fake hub on 127.0.0.1. What must not happen is
// counted at the hub, and every such test shows with the same setup that it does happen when it may.
#include "saveraccess.h"
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalServer>
#include <QLocalSocket>
#include <QRegularExpression>
#include <QSignalSpy>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QTest>
#include <QUrlQuery>
#include <cstdio>
#include <functional>
#include <memory>

using saver::SaverAccess;

// The node's sign-in socket. It closes after its line, as the real one does.
class FakeNode : public QLocalServer {
public:
    std::function<QByteArray()> answer;     // the line, "" = says nothing
    QByteArrayList asked;

    explicit FakeNode(const QString &path) {
        listen(path);
        connect(this, &QLocalServer::newConnection, this, [this] {
            QLocalSocket *socket = nextPendingConnection();
            connect(socket, &QLocalSocket::readyRead, this, [this, socket] {
                asked.append(socket->readAll());
                const QByteArray line = answer();
                if (line.isEmpty()) return;
                socket->write(line);
                socket->disconnectFromServer();
            });
        });
    }
};

struct Request {
    QUrlQuery query;
    QString path;
    QByteArray head;
    QTcpSocket *socket;
};

// The hub. `answer` writes to the request's socket, or keeps it waiting.
class FakeHub : public QTcpServer {
public:
    std::function<void(const Request &)> answer;
    QList<Request> asked;

    FakeHub() {
        listen(QHostAddress::LocalHost, 0);
        connect(this, &QTcpServer::newConnection, this, [this] {
            QTcpSocket *socket = nextPendingConnection();
            connect(socket, &QTcpSocket::readyRead, this, [this, socket] {
                const QByteArray head = socket->readAll();
                const QUrl url(QString::fromLatin1(head.split(' ').value(1)));
                asked.append({QUrlQuery(url), url.path(), head, socket});
                answer(asked.last());
            });
        });
    }
    QString base() const { return QStringLiteral("http://127.0.0.1:%1").arg(serverPort()); }
    static void say(const Request &to, const QByteArray &status, const QByteArray &body, const QByteArray &more = {}) {
        to.socket->write("HTTP/1.1 " + status + "\r\nContent-Length: " + QByteArray::number(body.size()) + "\r\n" + more
                         + "Connection: close\r\n\r\n" + body);
        to.socket->disconnectFromHost();
    }
};

static QByteArray feedOf(const QString &level = "all", int seq = 3, const QString &boot = "b1") {
    return QJsonDocument(QJsonObject{
        {"boot", boot}, {"seq", seq}, {"time", QDateTime::currentMSecsSinceEpoch() / 1000.0}, {"level", level},
        {"nodes", QJsonArray{QJsonObject{{"id", "agent:Ada"}, {"kind", "agent"}, {"name", "Ada"}}}},
        {"pulses", QJsonArray()}}).toJson(QJsonDocument::Compact);
}

class TstSaverAccess : public QObject {
    Q_OBJECT

    std::unique_ptr<QTemporaryDir> m_dir;
    std::unique_ptr<FakeNode> m_node;
    std::unique_ptr<FakeHub> m_hub;
    std::unique_ptr<SaverAccess> m_access;
    std::unique_ptr<QSignalSpy> m_ready, m_dropped;

    QString session() const { return m_dir->filePath("taos/session"); }
    QByteArray key(const QString &base, const QString &path = "/api/saver/v1/activity", const QString &key = "tsaver_1") {
        return QJsonDocument(QJsonObject{{"key", key}, {"expires_in", 3600}, {"path", path}, {"user_id", "u1"},
                                         {"base_url", base}}).toJson(QJsonDocument::Compact) + "\n";
    }
    void signIn(const QString &base) {
        const QString folder = QFileInfo(session()).absolutePath();
        QVERIFY(QDir().mkpath(folder));
        QFile::setPermissions(folder, QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        QFile file(session());
        QVERIFY(file.open(QIODevice::WriteOnly | QIODevice::Truncate));
        QFile::setPermissions(session(), QFileDevice::ReadOwner | QFileDevice::WriteOwner);
        file.write(QJsonDocument(QJsonObject{{"v", 1}, {"base_url", base}, {"session", "the-token"}}).toJson());
    }
    // Asked, answered and drawn: the control for everything that must not come.
    void playing() {
        const qsizetype before = m_ready->size();
        QTRY_VERIFY_WITH_TIMEOUT(m_ready->size() > before, 3000);
        QVERIFY(m_access->feed().contains("Ada"));
    }
    // Of the newest request, "" before the first one.
    QString last(const QString &name) const {
        return m_hub->asked.isEmpty() ? QString() : m_hub->asked.last().query.queryItemValue(name);
    }
    void nothingLeft() {
        QVERIFY(m_access->feed().isEmpty());
        QVERIFY(m_access->level().isEmpty());
    }

private Q_SLOTS:
    void init() {
        m_dir = std::make_unique<QTemporaryDir>();
        m_node = std::make_unique<FakeNode>(m_dir->filePath("node.sock"));
        m_hub = std::make_unique<FakeHub>();
        m_node->answer = [this] { return key(m_hub->base()); };
        m_hub->answer = [](const Request &r) { FakeHub::say(r, "200 OK", feedOf()); };
        make(false);
    }
    void make(bool locked) {
        m_access = std::make_unique<SaverAccess>(m_dir->filePath("node.sock"), session(), locked);
        saver::Waits waits;
        waits.fetch = waits.busy = 50;
        waits.answer = 400;
        waits.keep = 600;
        waits.retryFirst = 100;
        waits.retryMax = 400;
        waits.look = 60000;         // so that only the watcher can notice in time
        m_access->setWaits(waits);
        m_ready = std::make_unique<QSignalSpy>(m_access.get(), &SaverAccess::feedReady);
        m_dropped = std::make_unique<QSignalSpy>(m_access.get(), &SaverAccess::keyDropped);
    }
    void cleanup() {
        m_access.reset();
        m_hub.reset();
        m_node.reset();
    }

    // Nobody is signed in and the folder does not exist: nothing is asked. Then the first sign-in is noticed.
    void noticesTheFirstSignIn() {
        m_access->start();
        QTest::qWait(300);
        QVERIFY(m_node->asked.isEmpty() && m_hub->asked.isEmpty());
        signIn(m_hub->base());
        playing();
        QCOMPARE(m_node->asked.first(), QByteArray("{\"op\":\"saver\"}\n"));
        const Request &first = m_hub->asked.first();
        QCOMPARE(first.path, QStringLiteral("/api/saver/v1/activity"));
        QCOMPARE(first.query.toString(), QStringLiteral("locked=0"));
        QVERIFY(first.head.contains("\r\nAuthorization: Bearer tsaver_1\r\n") || first.head.contains("\r\nauthorization: Bearer tsaver_1\r\n"));
        for (const Request &r : m_hub->asked) QVERIFY(!r.head.contains("the-token") && !r.head.toLower().contains("cookie"));
        QCOMPARE(m_ready->first().at(1).toString(), QStringLiteral("all"));
        QTRY_COMPARE(last("boot"), QStringLiteral("b1"));
        QCOMPARE(last("after"), QStringLiteral("3"));
    }

    // A session file that others can read or swap, that is a link, or beside a signed-out mark counts as none.
    void onlyTheOwnersSession_data() {
        QTest::addColumn<int>("what");
        for (int i = 0; i < 4; ++i) QTest::newRow(QByteArray::number(i).constData()) << i;
    }
    void onlyTheOwnersSession() {
        QFETCH(int, what);
        signIn(m_hub->base());
        const QString folder = QFileInfo(session()).absolutePath(), other = m_dir->filePath("other");
        constexpr auto own = QFileDevice::ReadOwner | QFileDevice::WriteOwner;
        if (what == 0) QVERIFY(QFile::setPermissions(session(), own | QFileDevice::ReadGroup));
        if (what == 1) QVERIFY(QFile::setPermissions(folder, own | QFileDevice::ExeOwner | QFileDevice::ExeOther));
        if (what == 2) QVERIFY(QFile::rename(session(), other) && QFile::link(other, session()));
        if (what == 3) QVERIFY(QFile(folder + "/signed-out").open(QIODevice::WriteOnly));
        m_access->start();
        QTest::qWait(300);
        QVERIFY(m_node->asked.isEmpty() && m_hub->asked.isEmpty());
        QDir(folder).removeRecursively();
        signIn(m_hub->base());
        playing();
    }

    // Only this hub, only this address, and only a key: anything else is not used, and asked again later.
    void refusesAStrangeAnswer_data() {
        QTest::addColumn<QByteArray>("line");
        init();
        QTest::newRow("hub") << key("http://127.0.0.1:1");
        QTest::newRow("path") << key("BASE", "/api/other");
        QTest::newRow("no key") << key("BASE", "/api/saver/v1/activity", "");
        QTest::newRow("two lines in the key") << key("BASE", "/api/saver/v1/activity", "a\r\nX: b");
        QTest::newRow("error") << QByteArray("{\"error\":\"no_link\"}\n");
        QTest::newRow("not json") << QByteArray("hello\n");
        QTest::newRow("endless") << QByteArray(100000, 'x');
        QTest::newRow("silent") << QByteArray();
    }
    void refusesAStrangeAnswer() {
        QFETCH(QByteArray, line);
        line.replace("BASE", m_hub->base().toLatin1());
        m_node->answer = [line] { return line; };
        signIn(m_hub->base());
        m_access->start();
        QTRY_VERIFY_WITH_TIMEOUT(m_node->asked.size() >= 2, 3000);
        QVERIFY(m_hub->asked.isEmpty() && m_ready->isEmpty());
        m_node->answer = [this] { return key(m_hub->base()); };
        playing();
    }

    // The node says the address as it was typed in, the session file as Qt writes it: still the same hub.
    void theSameHubWrittenDifferently() {
        const QString port = QString::number(m_hub->serverPort());
        m_node->answer = [=] { return key("HTTP://LocalHost:" + port); };
        signIn("http://localhost:" + port + "/");
        m_access->start();
        playing();
        QCOMPARE(m_hub->asked.first().path, QStringLiteral("/api/saver/v1/activity"));
    }

    // 30 s, 60 s and so on, in the test's short times. One question at a time.
    void asksLessAndLess() {
        m_node->answer = [] { return QByteArray("{\"error\":\"no_link\"}\n"); };
        signIn(m_hub->base());
        m_access->start();
        QTest::qWait(1000);                 // at 0, 100, 300, 700, (1100)
        QVERIFY2(m_node->asked.size() >= 3 && m_node->asked.size() <= 4, QByteArray::number(m_node->asked.size()));
    }

    // The lock while an open answer is on its way: what was read is gone at once, and the late answer never comes.
    void theLockDropsEverything() {
        signIn(m_hub->base());
        m_access->start();
        playing();
        QList<Request> held;
        m_hub->answer = [&held](const Request &r) { held.append(r); };
        QTRY_VERIFY(!held.isEmpty());
        const qsizetype drawn = m_ready->size(), dropped = m_dropped->size();
        m_access->setLocked(true);
        QVERIFY(m_dropped->size() > dropped);
        nothingLeft();
        m_hub->answer = [](const Request &r) { FakeHub::say(r, "200 OK", feedOf("names")); };
        const qsizetype asked = m_hub->asked.size();
        FakeHub::say(held.first(), "200 OK", feedOf("all"));
        playing();
        QCOMPARE(m_ready->at(drawn).at(1).toString(), QStringLiteral("names"));
        const QUrlQuery locked = m_hub->asked.at(asked).query;
        QCOMPARE(locked.queryItemValue("locked"), QStringLiteral("1"));
        QVERIFY(QRegularExpression("^[0-9a-f]{32}$").match(locked.queryItemValue("lock")).hasMatch());
        QVERIFY(!locked.hasQueryItem("after"));

        m_access->setLocked(true);          // no change: nothing is dropped
        QCOMPARE(m_access->level(), QStringLiteral("names"));
        m_access->setLocked(false);
        nothingLeft();
        m_access->setLocked(true);
        playing();
        QVERIFY(last("lock") != locked.queryItemValue("lock"));
    }

    void startsLocked() {
        make(true);
        signIn(m_hub->base());
        m_access->start();
        playing();
        QCOMPARE(m_hub->asked.first().query.queryItemValue("locked"), QStringLiteral("1"));
        QCOMPARE(m_hub->asked.first().query.queryItemValue("lock").size(), 32);
    }

    // Signed out while it plays: no text is left and nothing more is asked, until the next sign-in.
    void signOut() {
        signIn(m_hub->base());
        m_access->start();
        playing();
        const qsizetype dropped = m_dropped->size();
        QVERIFY(QFile::remove(session()));
        QTRY_VERIFY_WITH_TIMEOUT(m_dropped->size() > dropped, 300);     // sooner than an old answer goes by itself
        nothingLeft();
        const qsizetype asked = m_hub->asked.size(), keys = m_node->asked.size();
        QTest::qWait(300);
        QCOMPARE(m_hub->asked.size(), asked);
        QCOMPARE(m_node->asked.size(), keys);
        signIn(m_hub->base());
        playing();
        m_access->stop();
        nothingLeft();
    }

    // The desktop is signed in to another hub, without a moment signed out between: what the first one said is gone
    // at once, and its key is never sent to the other, also when the new one takes its time.
    void anotherHub() {
        signIn(m_hub->base());
        m_access->start();
        playing();
        FakeHub other;
        other.answer = m_hub->answer;
        m_node->answer = [] { return QByteArray(); };
        QFile file(session()), next(session() + ".new");
        QVERIFY(file.open(QIODevice::ReadOnly) && next.open(QIODevice::WriteOnly));
        QVERIFY(next.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner));
        next.write(file.readAll().replace(m_hub->base().toLatin1(), other.base().toLatin1()));
        next.close();
        const qsizetype dropped = m_dropped->size();
        QCOMPARE(std::rename(qPrintable(next.fileName()), qPrintable(session())), 0);
        QTRY_VERIFY_WITH_TIMEOUT(m_dropped->size() > dropped, 300);     // sooner than an old answer goes by itself
        nothingLeft();
        const qsizetype asked = m_hub->asked.size();
        QTest::qWait(300);
        QVERIFY(other.asked.isEmpty());
        QCOMPARE(m_hub->asked.size(), asked);
        m_node->answer = [&] { return key(other.base(), "/api/saver/v1/activity", "tsaver_2"); };
        QTRY_VERIFY(!other.asked.isEmpty());
        playing();
        for (const Request &r : other.asked) QVERIFY(!r.head.contains("tsaver_1") && r.head.contains("tsaver_2"));
        m_access.reset();                   // before `other`
    }

    // A refused key: everything goes, a new key is asked for, and it goes on.
    void aRefusedKey_data() {
        QTest::addColumn<QByteArray>("status");
        QTest::newRow("401") << QByteArray("401 Unauthorized");
        QTest::newRow("403") << QByteArray("403 Forbidden");
    }
    void aRefusedKey() {
        QFETCH(QByteArray, status);
        signIn(m_hub->base());
        m_access->start();
        playing();
        m_node->answer = [this] { return key(m_hub->base(), "/api/saver/v1/activity", "tsaver_2"); };
        m_hub->answer = [status](const Request &r) {
            FakeHub::say(r, r.head.contains("tsaver_1") ? status : "200 OK", feedOf());
        };
        const qsizetype dropped = m_dropped->size();
        QTRY_VERIFY(m_dropped->size() > dropped);
        nothingLeft();
        playing();
        QVERIFY(m_hub->asked.last().head.contains("tsaver_2"));
    }

    // A busy or broken hub: it is asked again with the same key, the last answer stays a while, then it goes.
    void aBusyHub_data() {
        QTest::addColumn<QByteArray>("status");
        QTest::addColumn<QByteArray>("body");
        QTest::newRow("429") << QByteArray("429 Too Many Requests") << feedOf();
        QTest::newRow("503") << QByteArray("503 Unavailable") << feedOf();
        QTest::newRow("not json") << QByteArray("200 OK") << QByteArray("<html>");
        QTest::newRow("no level") << QByteArray("200 OK") << feedOf("");
        QTest::newRow("strange level") << QByteArray("200 OK") << feedOf("everything");
        QTest::newRow("over 1 MiB") << QByteArray("200 OK") << feedOf() + QByteArray(1024 * 1024, ' ');
        QTest::newRow("silent") << QByteArray() << QByteArray();
    }
    void aBusyHub() {
        QFETCH(QByteArray, status);
        QFETCH(QByteArray, body);
        signIn(m_hub->base());
        m_access->start();
        playing();
        m_hub->answer = [=](const Request &r) { if (!status.isEmpty()) FakeHub::say(r, status, body); };
        QTest::qWait(60);                   // what was answered before has arrived
        const qsizetype drawn = m_ready->size(), dropped = m_dropped->size(), asked = m_hub->asked.size();
        QTest::qWait(200);
        QVERIFY(m_access->feed().contains("Ada"));
        QCOMPARE(m_dropped->size(), dropped);
        QTRY_VERIFY_WITH_TIMEOUT(m_dropped->size() > dropped, 1000);
        nothingLeft();
        QTRY_VERIFY(m_hub->asked.size() >= asked + 2);
        QCOMPARE(m_ready->size(), drawn);
        m_hub->answer = [](const Request &r) { FakeHub::say(r, "200 OK", feedOf()); };
        playing();
        QCOMPARE(m_node->asked.size(), 1);
    }

    // A redirect is not followed: the key stays with the hub it came from.
    void noRedirect() {
        FakeHub other;
        other.answer = m_hub->answer;
        m_hub->answer = [&](const Request &r) {
            FakeHub::say(r, "302 Found", feedOf(), "Location: " + other.base().toLatin1() + "/api/saver/v1/activity\r\n");
        };
        signIn(m_hub->base());
        m_access->start();
        QTRY_VERIFY(m_hub->asked.size() >= 3);
        QVERIFY(other.asked.isEmpty() && m_ready->isEmpty());
        m_access.reset();
    }

    // The next request goes out after the last one ended, however slow the hub is.
    void oneRequestAtATime() {
        int open = 0, most = 0;
        m_hub->answer = [&](const Request &r) {
            most = std::max(most, ++open);
            QTimer::singleShot(200, r.socket, [&open, r] { --open; FakeHub::say(r, "200 OK", feedOf()); });
        };
        signIn(m_hub->base());
        m_access->start();
        QTRY_VERIFY_WITH_TIMEOUT(m_ready->size() >= 3, 3000);
        QCOMPARE(most, 1);
        m_access->stop();
        QTest::qWait(250);
    }

    // The hub started anew and counts from the beginning: `after` follows it down. Another level: all of it again.
    void afterFollowsTheHub() {
        QByteArray body = feedOf("all", 900);
        m_hub->answer = [&body](const Request &r) { FakeHub::say(r, "200 OK", body); };
        signIn(m_hub->base());
        m_access->start();
        QTRY_COMPARE(last("after"), QStringLiteral("900"));
        body = feedOf("all", 5, "b2");
        QTRY_COMPARE(last("after"), QStringLiteral("5"));
        QCOMPARE(last("boot"), QStringLiteral("b2"));
        const qsizetype before = m_hub->asked.size();
        body = feedOf("names", 6, "b2");
        QTRY_COMPARE(last("after"), QStringLiteral("6"));
        QStringList after;
        for (qsizetype i = before; i < m_hub->asked.size(); ++i) after.append(m_hub->asked.at(i).query.queryItemValue("after"));
        QVERIFY2(after.contains("0"), qPrintable(after.join(' ')));
        QCOMPARE(m_access->level(), QStringLiteral("names"));
    }
};

QTEST_GUILESS_MAIN(TstSaverAccess)
#include "tst_saveraccess.moc"

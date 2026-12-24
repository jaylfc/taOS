// SPDX-License-Identifier: AGPL-3.0-or-later
// The number on the Decisions icon, from the source the dock attaches, against a stand-in controller on 127.0.0.1.
#include <QtTest>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTemporaryDir>

#include "decisioncount.h"
#include "desktopentry.h"
#include "dockmodel.h"

// Answers the three lists, and keeps the event stream open so that the test can push on it.
class Controller : public QObject {
public:
    QList<QTcpSocket *> streams;   // before the server: its sockets report "disconnected" while it is destroyed
    QTcpServer server;
    int decisions = 0, access = 0, scope = 0;
    bool fail = false;

    Controller() {
        server.listen(QHostAddress::LocalHost);
        connect(&server, &QTcpServer::newConnection, this, [this] {
            QTcpSocket *s = server.nextPendingConnection();
            connect(s, &QTcpSocket::readyRead, this, [this, s] { answer(s, s->readAll()); });
            connect(s, &QTcpSocket::disconnected, this, [this, s] { streams.removeAll(s); s->deleteLater(); });
        });
    }
    static QByteArray list(const char *key, int n) {
        QByteArray items;
        for (int i = 0; i < n; ++i) items += (i ? ",{\"id\":\"x\"}" : "{\"id\":\"x\"}");
        return QByteArray("{\"") + key + "\":[" + items + "]}";
    }
    void answer(QTcpSocket *s, const QByteArray &req) {
        const QByteArray path = req.split(' ').value(1);
        if (path == "/api/events/stream") {
            s->write("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n");
            streams << s;
            return;
        }
        QByteArray body;
        if (path.startsWith("/api/decisions?status=pending")) body = list("items", decisions);
        else if (path.startsWith("/api/agents/auth-requests?status=pending")) body = list("requests", access);
        else if (path.startsWith("/api/agents/scope-requests?status=pending")) body = list("requests", scope);
        const int status = fail ? 503 : body.isEmpty() ? 404 : 200;
        s->write("HTTP/1.1 " + QByteArray::number(status) + " X\r\nContent-Length: " + QByteArray::number(body.size())
                 + "\r\nConnection: close\r\n\r\n" + body);
        s->disconnectFromHost();
    }
    void push(const char *type) {
        for (QTcpSocket *s : streams) { s->write(QByteArray("data: {\"type\":\"") + type + "\"}\n\n"); s->flush(); }
    }
};

class DecisionCountTest : public QObject {
    Q_OBJECT
private slots:
    void theDecisionsIconCarriesWhatWaitsAndLosesItWhenAnswered() {
        Controller c;
        c.decisions = 1;   // the pairing request
        QTemporaryDir rt;
        QDir(rt.path()).mkpath(QStringLiteral("taos"));
        QFile f(rt.filePath(QStringLiteral("taos/session")));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.setPermissions(QFile::ReadOwner | QFile::WriteOwner);
        f.write(QJsonDocument(QJsonObject{{QStringLiteral("base_url"), QStringLiteral("http://127.0.0.1:%1").arg(c.server.serverPort())},
                                          {QStringLiteral("user_agent"), QStringLiteral("t")},
                                          {QStringLiteral("session"), QStringLiteral("s")}}).toJson());
        f.close();
        qputenv("XDG_RUNTIME_DIR", QFile::encodeName(rt.path()));

        DesktopIndex idx;
        DesktopEntry e;
        e.id = e.exec = e.icon = QStringLiteral("my.taos.decisions");
        e.name = QStringLiteral("Decisions");
        idx.add(e);
        DockModel m;
        m.setIndex(&idx);
        m.setPinned({QStringLiteral("my.taos.decisions")});
        const int row = m.rowForKey(QStringLiteral("my.taos.decisions"));
        auto badge = [&] { return m.data(m.index(row), DockModel::BadgeRole).toInt(); };
        auto said = [&] { return m.data(m.index(row), DockModel::AccessibleRole).toString(); };

        DecisionCountSource::attach(&m, this);
        QTRY_COMPARE(badge(), 1);
        QCOMPARE(m.data(m.index(row), m.roleNames().key("itemId")).toString(), QStringLiteral("decisions"));   // drawn with the badge
        QVERIFY2(said().endsWith(QStringLiteral(", 1 waiting")), qPrintable(said()));

        QTRY_COMPARE(c.streams.size(), 1);
        c.access = 1;
        c.scope = 2;
        c.push("notification.added");   // something arrived: no waiting for the 30 s poll
        QTRY_COMPARE(badge(), 4);

        c.decisions = c.access = c.scope = 0;   // answered on another screen
        c.push("decision.answered");
        QTRY_COMPARE(badge(), 0);
        QVERIFY2(said().endsWith(QStringLiteral(", nothing waiting")), qPrintable(said()));

        c.fail = true;
        c.push("decision.answered");
        QTRY_COMPARE(badge(), -1);   // unknown is never shown as none
    }
};

QTEST_GUILESS_MAIN(DecisionCountTest)
#include "test_decisioncount.moc"

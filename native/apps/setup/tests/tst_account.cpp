// SPDX-License-Identifier: AGPL-3.0-or-later
// The account step holds the password only until it is handed over. It also leaves on Back, Escape, hiding and closing,
// and the step still works when it is done again. The controller is a small local stand-in.
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTcpServer>
#include <QTcpSocket>
#include <QtQml/qqml.h>
#include <QtTest>

#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"

using namespace Qt::StringLiterals;

// Answers every request; remembers the body of each POST to .../complete.
class Fake : public QTcpServer
{
public:
    QList<QJsonObject> completed;
    int refuseNext = 0;
    Fake()
    {
        listen(QHostAddress::LocalHost);
        connect(this, &QTcpServer::newConnection, this, [this] {
            QTcpSocket *s = nextPendingConnection();
            auto buf = std::make_shared<QByteArray>();
            connect(s, &QTcpSocket::readyRead, s, [this, s, buf] {
                buf->append(s->readAll());
                const int head = buf->indexOf("\r\n\r\n");
                if (head < 0)
                    return;
                const QByteArray lower = buf->left(head).toLower();
                const int at = lower.indexOf("content-length:");
                const int length = at < 0 ? 0 : lower.mid(at + 15, lower.indexOf('\r', at) - at - 15).trimmed().toInt();
                if (buf->size() < head + 4 + length)
                    return;
                QByteArray status = "200 OK", reply = "{}";
                if (buf->startsWith("POST") && buf->left(buf->indexOf('\n')).contains("/complete")) {
                    completed << QJsonDocument::fromJson(buf->mid(head + 4, length)).object();
                    if (refuseNext > 0) {
                        --refuseNext;
                        status = "400 Bad Request";
                        reply = "{\"error\":\"password must be at least 8 characters\"}";
                    }
                }
                s->write("HTTP/1.1 " + status + "\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: "
                         + QByteArray::number(reply.size()) + "\r\n\r\n" + reply);
                buf->clear();
                s->disconnectFromHost();
            });
        });
    }
};

static QQuickItem *find(QQuickItem *from, const std::function<bool(QQuickItem *)> &pred)
{
    if (pred(from))
        return from;
    for (QQuickItem *c : from->childItems())
        if (QQuickItem *f = find(c, pred))
            return f;
    return nullptr;
}

class TstAccount : public QObject
{
    Q_OBJECT
    std::unique_ptr<Fake> m_fake;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<QQmlApplicationEngine> m_engine;
    QQuickWindow *m_win = nullptr;
    const QString m_password = u"hunter2-secret-pw"_s;

    QQuickItem *field(const QString &placeholder)
    {
        return find(m_win->contentItem(), [&](QQuickItem *i) { return i->property("placeholderText").toString().startsWith(placeholder); });
    }
    QQuickItem *pass() { return field(u"Choose a password"_s); }
    QQuickItem *repeat() { return field(u"Type it again"_s); }
    QString prop(const char *name) { return m_win->property(name).toString(); }
    void type(const QString &password, const QString &again)
    {
        QTRY_VERIFY(pass() && repeat());
        field(u"Choose a username"_s)->setProperty("text", u"alex"_s);
        pass()->setProperty("text", password);
        repeat()->setProperty("text", again);
        QCOMPARE(prop("password"), password);
    }
    void press(const QString &label)
    {
        QQuickItem *b = find(m_win->contentItem(), [&](QQuickItem *i) { return i->property("text").toString() == label && i->metaObject()->indexOfSignal("clicked()") >= 0; });
        QVERIFY2(b, qPrintable(label));
        QVERIFY(QMetaObject::invokeMethod(b, "clicked"));
    }
    void nothingHeld()
    {
        QCOMPARE(prop("password"), QString());
        QCOMPARE(prop("confirm"), QString());
        if (pass()) {
            QCOMPARE(pass()->property("text").toString(), QString());
            QCOMPARE(repeat()->property("text").toString(), QString());
        }
    }

private Q_SLOTS:
    void initTestCase() { Taos::registerQmlTypes(); }
    void init()
    {
        m_fake = std::make_unique<Fake>();
        QVERIFY(m_fake->isListening());
        Taos::ClientOptions o;
        o.baseUrl = QUrl(u"http://127.0.0.1:%1"_s.arg(m_fake->serverPort()));
        m_session = std::make_unique<Taos::Session>(o);
        Taos::setDefaultClient(m_session->client());
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.setup"_s);
        m_engine = std::make_unique<QQmlApplicationEngine>();
        m_context->setEngine(m_engine.get());
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", m_context.get());
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        m_engine->load(QUrl(u"qrc:/my.taos.setup/Main.qml"_s));
        QVERIFY(!m_engine->rootObjects().isEmpty());
        m_win = qobject_cast<QQuickWindow *>(m_engine->rootObjects().first());
        QVERIFY(m_win);
        m_win->show();
        QTest::qWait(200);
        m_win->setProperty("page", u"account"_s);
    }
    void cleanup()
    {
        m_engine.reset();
        m_context.reset();
        m_session.reset();
        m_fake.reset();
    }

    void the_password_leaves_once_handed_over()
    {
        type(m_password, m_password);
        press(u"Finish"_s);
        nothingHeld();
        QTRY_COMPARE(prop("page"), u"done"_s);
        QCOMPARE(m_fake->completed.size(), 1);
        QCOMPARE(m_fake->completed.first().value(u"password"_s).toString(), m_password);
        nothingHeld();
    }
    void a_refused_account_is_typed_again_and_works()
    {
        m_fake->refuseNext = 1;
        type(m_password, m_password);
        press(u"Finish"_s);
        nothingHeld();
        QTRY_VERIFY(prop("errorText").contains(u"at least 8"_s));
        nothingHeld();
        QCOMPARE(prop("username"), u"alex"_s);
        type(m_password, m_password);
        press(u"Finish"_s);
        QTRY_COMPARE(prop("page"), u"done"_s);
        QCOMPARE(m_fake->completed.size(), 2);
        QCOMPARE(m_fake->completed.last().value(u"password"_s).toString(), m_password);
    }
    void two_passwords_that_differ_are_both_dropped()
    {
        type(m_password, m_password + u"x"_s);
        press(u"Finish"_s);
        nothingHeld();
        QVERIFY(prop("errorText").contains(u"do not match"_s));
        QCOMPARE(m_fake->completed.size(), 0);
    }
    void back_drops_it_and_the_step_works_again()
    {
        type(m_password, m_password);
        press(u"Back"_s);
        nothingHeld();
        m_win->setProperty("page", u"account"_s);
        type(m_password, m_password);
        press(u"Finish"_s);
        QTRY_COMPARE(prop("page"), u"done"_s);
        QCOMPARE(m_fake->completed.size(), 1);
    }
    void escape_drops_it()
    {
        type(m_password, m_password);
        pass()->forceActiveFocus();
        QTest::keyClick(m_win, Qt::Key_Escape);
        nothingHeld();
    }
    void hiding_the_window_drops_it()
    {
        type(m_password, m_password);
        m_win->hide();
        nothingHeld();
    }
    void closing_the_window_drops_it()
    {
        type(m_password, m_password);
        m_win->close();
        nothingHeld();
    }
};

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    TstAccount t;
    return QTest::qExec(&t, argc, argv);
}

#include "tst_account.moc"

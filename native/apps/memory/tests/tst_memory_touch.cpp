// SPDX-License-Identifier: AGPL-3.0-or-later
// Memory: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "apphost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstMemoryTouch : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    QQuickItem *visible(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    bool shown(const QString &name)
    {
        return waitFor([&] { auto *i = visible(name); return i && i->height() > 0; });
    }
    void click(const QString &name)
    {
        QVERIFY2(shown(name), qPrintable(name));
        QVERIFY(waitFor([&] { auto *i = visible(name); return i && i->isEnabled(); }));
        QMetaObject::invokeMethod(visible(name), "clicked");
    }
    void open(const QString &seed = u"design"_s, const QJsonObject &config = {})
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"seed"_s, seed}, {u"member"_s, false}, {u"fail"_s, QJsonValue()}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.memory"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.memory/Main.qml"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
    }
    void page(const QString &id)
    {
        click(u"page_"_s + id);
        QVERIFY(shown(id + u"Page"_s));
        QTest::qWait(300);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        open();
        const QString error = touch::controls(qmlEngine(m_win));
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void list()
    {
        open();
        QVERIFY(shown(u"page_overview"_s));
        TOUCH_PAGE(m_win, "memory", u"list"_s);
    }
    void overview()
    {
        open();
        page(u"overview"_s);
        TOUCH_PAGE(m_win, "memory", u"overview"_s);
    }
    void sessions()
    {
        open();
        page(u"sessions"_s);
        TOUCH_PAGE(m_win, "memory", u"sessions"_s);
    }
    void reader()
    {
        open();
        page(u"sessions"_s);
        QObject *engine = m_win->findChild<QObject *>(u"memory"_s);
        QMetaObject::invokeMethod(engine, "openSession", Q_ARG(int, 41));
        QVERIFY(shown(u"event_0"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "memory", u"reader"_s);
    }
    void how()
    {
        open();
        page(u"how"_s);
        TOUCH_PAGE(m_win, "memory", u"how"_s);
    }
    void rebuild()
    {
        open();
        page(u"how"_s);
        click(u"rebuild"_s);
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "memory", u"rebuild"_s);
    }
    void agents()
    {
        open();
        page(u"agents"_s);
        TOUCH_PAGE(m_win, "memory", u"agents"_s);
    }
    void agent()
    {
        open();
        page(u"agents"_s);
        click(u"agent_mira"_s);
        QVERIFY(shown(u"layer_vector"_s));
        TOUCH_PAGE(m_win, "memory", u"agent"_s);
    }
    void settings()
    {
        open();
        page(u"settings"_s);
        QVERIFY(shown(u"save"_s));
        TOUCH_PAGE(m_win, "memory", u"settings"_s);
    }
    void model_sheet()
    {
        open();
        page(u"settings"_s);
        click(u"changeModel"_s);
        QVERIFY(shown(u"model_llama3.2"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "memory", u"model"_s);
    }
    void service_sheet()
    {
        open();
        page(u"settings"_s);
        click(u"changeService"_s);
        QVERIFY(shown(u"serviceAddress"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "memory", u"service"_s);
    }
    void signed_out()
    {
        open();
        m_host->session().signOut();
        QVERIFY(shown(u"signIn"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "memory", u"sign-in"_s);
    }
};

TOUCH_MAIN(TstMemoryTouch)
#include "tst_memory_touch.moc"

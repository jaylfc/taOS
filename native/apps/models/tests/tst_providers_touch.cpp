// SPDX-License-Identifier: AGPL-3.0-or-later
// Providers: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "apphost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstProvidersTouch : public QObject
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
        QVERIFY(waitFor([&] { return visible(name)->isEnabled(); }));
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
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.models"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.models/Main.qml"_s);
        if (m_win)
            m_win->setProperty("activePage", u"cloud"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
    }
    void page(const QString &name)
    {
        click(u"provider_"_s + name);
        QVERIFY(shown(u"providerName"_s));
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
        QVERIFY(shown(u"provider_OpenRouter"_s));
        TOUCH_PAGE(m_win, "providers", u"list"_s);
    }
    void detail()
    {
        open();
        page(u"OpenRouter"_s);
        TOUCH_PAGE(m_win, "providers", u"detail"_s);
    }
    void program()
    {
        open();
        m_win->setProperty("activePage", u"computers"_s);
        QVERIFY(shown(u"computerEngine_Ollama"_s));
        click(u"computerEngine_Ollama"_s);
        QVERIFY(shown(u"providerName"_s));
        TOUCH_PAGE(m_win, "providers", u"program"_s);
    }
    void add_pick()
    {
        open();
        click(u"sideAction"_s);
        QVERIFY(shown(u"service_openai"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "providers", u"add"_s);
    }
    void add_form()
    {
        open();
        click(u"sideAction"_s);
        click(u"service_openai"_s);
        QVERIFY(shown(u"addKey"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "providers", u"add-form"_s);
    }
    void replace_key()
    {
        open();
        page(u"OpenRouter"_s);
        click(u"replaceKey"_s);
        QVERIFY(shown(u"editField"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "providers", u"key"_s);
    }
    void remove_sheet()
    {
        open();
        page(u"OpenRouter"_s);
        click(u"removeProvider"_s);
        QVERIFY(shown(u"deleteKey"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "providers", u"remove"_s);
    }
    void empty()
    {
        open(u"empty"_s);
        QVERIFY(shown(u"emptyProviders"_s));
        TOUCH_PAGE(m_win, "providers", u"empty"_s);
    }
    void away()
    {
        open(u"design"_s, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/providers"_s}, {u"method"_s, u"GET"_s},
                                                  {u"status"_s, 500}, {u"times"_s, 99}}}});
        QVERIFY(shown(u"loadError"_s));
        TOUCH_PAGE(m_win, "providers", u"away"_s);
    }
    void signed_out()
    {
        open();
        m_host->session().signOut();
        QVERIFY(shown(u"signIn"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "providers", u"sign-in"_s);
    }
};

TOUCH_MAIN(TstProvidersTouch)
#include "tst_providers_touch.moc"

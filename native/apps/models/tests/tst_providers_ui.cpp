// SPDX-License-Identifier: AGPL-3.0-or-later
// The Providers window against the fake controller: what it shows in each state,
// that changes reach the controller from the real controls, and that a key is in
// no accessible text and leaves its field once sent. No check prints a key.
#include <QAccessible>
#include <QCryptographicHash>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
const QString KEY = u"sk-test-NOT-A-KEY-ui-9910"_s;

QString spoken(QQuickItem *root)
{
    QString out;
    findItem(root, [&](QQuickItem *i) {
        if (QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i)) {
            out += a->text(QAccessible::Name) + u'\n' + a->text(QAccessible::Description) + u'\n';
            out += a->text(QAccessible::Value) + u'\n';
        }
        return false;
    });
    return out;
}
} // namespace

class TstProvidersUi : public QObject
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
        QVERIFY2(visible(name)->isEnabled() || waitFor([&] { return visible(name)->isEnabled(); }), qPrintable(name));
        QMetaObject::invokeMethod(visible(name), "clicked");
    }
    void tap(const QString &name) // a real press, once the window is up and the control takes it
    {
        QVERIFY2(shown(name), qPrintable(name));
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        QVERIFY2(visible(name)->isEnabled() || waitFor([&] { return visible(name)->isEnabled(); }), qPrintable(name));
        QTest::qWait(400); // a sheet or a first layout settles
        QTest::mouseClick(m_win, Qt::LeftButton, {}, visible(name)->mapToScene(QPointF(22, 14)).toPoint());
    }
    QString textOf(const QString &name)
    {
        auto *i = visible(name);
        return i ? i->property("text").toString() : QString();
    }
    QObject *engine() { return m_win->findChild<QObject *>(u"providers"_s); }
    QJsonObject stats() { return QJsonDocument::fromJson(m_fake->get("/__fake/stats")).object(); }
    int changes()
    {
        int n = 0;
        for (const QJsonValue &v : QJsonDocument::fromJson(m_fake->get("/__fake/calls")).array())
            n += !v.toString().startsWith(u"GET "_s);
        return n;
    }

    void open(int w, int h, const QJsonObject &config = {}, const QString &seed = u"design"_s)
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"seed"_s, seed}, {u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.models"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.models/Main.qml"_s);
        QVERIFY(m_win);
        m_win->setProperty("activePage", u"cloud"_s);
        m_win->resize(w, h);
        QVERIFY(waitFor([&] { return m_win->width() == w; }));
    }
    void openList(int w = 1240, int h = 800, const QJsonObject &config = {})
    {
        open(w, h, config);
        QVERIFY(shown(u"provider_OpenRouter"_s));
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void a_wide_window_shows_the_list_and_the_first_page()
    {
        openList();
        QVERIFY(shown(u"providerName"_s));
        QCOMPARE(textOf(u"providerName"_s), u"OpenRouter"_s);
        QVERIFY(shown(u"replaceKey"_s));
        QVERIFY(shown(u"removeProvider"_s));
        QVERIFY(waitFor([&] { return spoken(m_win->contentItem()).contains(u"Used by: Mira, Pip, Scout"_s); }));
        const QString all = spoken(m_win->contentItem());
        for (const QString &want : {u"Nous Portal, Not answering"_s, u"OpenAI, Switched off"_s,
                                    u"OpenRouter, 312 models, answering"_s, u"Add a service"_s,
                                    u"Cloud services"_s})
            QVERIFY2(all.contains(want), qPrintable(want));
    }

    void slow_list_shows_skeleton()
    {
        open(1240, 800, {{u"delay_ms"_s, 1500}, {u"delay_path"_s, u"/api/providers"_s}});
        QVERIFY(shown(u"listSkeleton"_s));
        QVERIFY(!visible(u"loadError"_s));
        QVERIFY(!visible(u"emptyProviders"_s));
        QVERIFY(shown(u"provider_OpenRouter"_s));
        QVERIFY(!visible(u"listSkeleton"_s));
        QMetaObject::invokeMethod(engine(), "refresh");
        QVERIFY(shown(u"checking"_s));
        QVERIFY(visible(u"provider_OpenRouter"_s)); // never an empty page while it asks again
        QVERIFY(!visible(u"listSkeleton"_s));
    }

    void a_list_that_fails_says_so_and_can_be_retried()
    {
        open(1240, 800, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/providers"_s}, {u"method"_s, u"GET"_s},
                                                   {u"status"_s, 500}, {u"times"_s, 99}}}});
        QVERIFY(shown(u"loadError"_s));
        m_fake->config({{u"fail"_s, QJsonValue()}});
        click(u"retry"_s);
        QVERIFY(shown(u"provider_OpenRouter"_s));
    }

    void no_provider_yet()
    {
        open(1240, 800, {}, u"empty"_s);
        QVERIFY(shown(u"emptyProviders"_s));
        QVERIFY(visible(u"sideAction"_s));
    }

    void member_sees_no_changes()
    {
        openList(1240, 800, {{u"member"_s, true}});
        QVERIFY(shown(u"readOnly"_s));
        for (const QString &n : {u"sideAction"_s, u"useSwitch"_s, u"replaceKey"_s, u"changeAddress"_s,
                                 u"checkNow"_s, u"removeProvider"_s, u"programCard"_s})
            QVERIFY2(!visible(n), qPrintable(n));
        QVERIFY(!visible(u"loadError"_s));
        QTest::keyClick(m_win, Qt::Key_N, Qt::ControlModifier);
        QTest::qWait(200);
        QVERIFY(!visible(u"service_deepseek"_s));
    }

    void worker_providers_are_read_only()
    {
        openList();
        m_win->setProperty("activePage", u"computers"_s);
        click(u"computerEngine_studio/llama-cpp"_s);
        QVERIFY(waitFor([&] { return textOf(u"providerName"_s) == u"Studio PC"_s; }));
        QVERIFY(shown(u"readOnly"_s));
        for (const QString &n : {u"useSwitch"_s, u"replaceKey"_s, u"changeAddress"_s, u"checkNow"_s,
                                 u"removeProvider"_s, u"programCard"_s})
            QVERIFY2(!visible(n), qPrintable(n));
    }

    void the_switch_reaches_the_controller()
    {
        openList();
        tap(u"useSwitch"_s);
        QVERIFY(waitFor([&] {
            for (const QJsonValue &v : stats().value(u"providers"_s).toArray())
                if (v.toObject().value(u"name"_s).toString() == u"OpenRouter"_s)
                    return !v.toObject().value(u"enabled"_s).toBool(true);
            return false;
        }));
        QVERIFY(waitFor([&] { return textOf(u"statusLine"_s) == u"Switched off"_s; }));
    }

    void adding_a_service_clears_the_key_field_and_never_speaks_it()
    {
        openList();
        click(u"sideAction"_s);
        click(u"service_kilocode"_s);
        QVERIFY(shown(u"addKey"_s));
        auto *key = visible(u"addKey"_s);
        key->setProperty("text", KEY);
        QVERIFY(!spoken(m_win->contentItem()).contains(KEY));
        QCOMPARE(key->property("echoMode").toInt(), 2); // TextInput.Password
        click(u"addAccept"_s);
        QVERIFY(key->property("text").toString().isEmpty());
        QVERIFY(waitFor([&] { return textOf(u"providerName"_s) == u"Kilo"_s && !visible(u"addKey"_s); }));
        const QString want = QString::fromLatin1(
            QCryptographicHash::hash(KEY.toUtf8(), QCryptographicHash::Sha256).toHex());
        QVERIFY(stats().value(u"secrets"_s).toObject().value(u"provider-Kilo-key"_s).toString() == want);
        QVERIFY(!spoken(m_win->contentItem()).contains(KEY));
    }

    void replacing_a_key_from_the_sheet()
    {
        openList();
        click(u"replaceKey"_s);
        QVERIFY(shown(u"editField"_s));
        auto *field = visible(u"editField"_s);
        field->setProperty("text", KEY);
        QVERIFY(!spoken(m_win->contentItem()).contains(KEY));
        click(u"editAccept"_s);
        QVERIFY(field->property("text").toString().isEmpty());
        QVERIFY(waitFor([&] { return !visible(u"editField"_s); }));
        QVERIFY(shown(u"actionNotice"_s));
    }

    void removing_asks_first_and_names_the_agents()
    {
        openList();
        click(u"removeProvider"_s);
        QVERIFY(shown(u"confirmDetail"_s));
        // the agents may answer after the sheet is up
        const bool named = waitFor([&] { return textOf(u"confirmDetail"_s).startsWith(u"Mira, Pip and 1 more use it."_s); });
        QVERIFY2(named, qPrintable(u"sheet: "_s + textOf(u"confirmDetail"_s) + u" | engine: "_s
                                   + engine()->property("current").toMap().value(u"removeWords"_s).toString()));
        QVERIFY(shown(u"deleteKey"_s));
        QCOMPARE(visible(u"deleteKey"_s)->property("checked").toBool(), false);
        QCOMPARE(changes(), 0);
        click(u"confirmAccept"_s);
        QVERIFY(waitFor([&] { return !visible(u"confirmDetail"_s) && !visible(u"provider_OpenRouter"_s); }));
        QVERIFY(stats().value(u"secrets"_s).toObject().contains(u"provider-OpenRouter-key"_s));
    }

    void switching_on_delete_key_deletes_it()
    {
        openList();
        click(u"removeProvider"_s);
        tap(u"deleteKey"_s);
        click(u"confirmAccept"_s);
        QVERIFY(waitFor([&] {
            return QJsonDocument::fromJson(m_fake->get("/__fake/calls")).array()
                .contains(u"DELETE /api/secrets/provider-OpenRouter-key"_s);
        }));
    }

    void a_phone_shows_the_list_then_one_provider_and_back()
    {
        openList(360, 780);
        QVERIFY(!visible(u"providerName"_s));
        click(u"provider_DeepSeek"_s);
        QVERIFY(shown(u"providerName"_s));
        QVERIFY(shown(u"checkNowRound"_s));
        QVERIFY(!visible(u"provider_DeepSeek"_s));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(shown(u"provider_DeepSeek"_s));
    }

    void the_keyboard_opens_a_provider_and_the_add_sheet()
    {
        openList();
        visible(u"provider_DeepSeek"_s)->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([&] { return textOf(u"providerName"_s) == u"DeepSeek"_s; }));
        QTest::keyClick(m_win, Qt::Key_N, Qt::ControlModifier);
        QVERIFY(shown(u"service_openai"_s));
        QTest::qWait(400); // the sheet takes the keys once it has opened
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !visible(u"service_openai"_s); }));
    }

    void signed_out_shows_the_shared_sign_in()
    {
        openList();
        m_host->session().signOut();
        QVERIFY(shown(u"signIn"_s));
        QVERIFY(!visible(u"provider_OpenRouter"_s));
    }
};

QTEST_MAIN(TstProvidersUi)
#include "tst_providers_ui.moc"

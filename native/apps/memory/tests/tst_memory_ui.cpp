// SPDX-License-Identifier: AGPL-3.0-or-later
// The Memory window against the fake controller: what it shows in each state, that
// changes reach the controller from the real controls, that a secret is in no
// accessible text, and that no page raises a QML warning.
#include <QAccessible>
#include <QRegularExpression>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
const QString SECRET = u"sk-test-NOT-A-KEY-ui-5520"_s;
QStringList g_warnings;
QtMessageHandler g_previous = nullptr;

void collect(QtMsgType type, const QMessageLogContext &ctx, const QString &text)
{
    static const QRegularExpression qml(
        u"\\.qml:\\d+|ReferenceError|TypeError|Unable to assign|non-existent|Binding loop|no accessibleName"_s);
    if (type != QtDebugMsg && type != QtInfoMsg && qml.match(text).hasMatch())
        g_warnings << text;
    g_previous(type, ctx, text);
}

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

class TstMemoryUi : public QObject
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
        QVERIFY2(waitFor([&] { auto *i = visible(name); return i && i->isEnabled(); }), qPrintable(name));
        QMetaObject::invokeMethod(visible(name), "clicked");
    }
    QString textOf(const QString &name)
    {
        auto *i = visible(name);
        return i ? i->property("text").toString() : QString();
    }
    QObject *engine() { return m_win->findChild<QObject *>(u"memory"_s); }
    QStringList changes()
    {
        QStringList out;
        const QJsonObject s = QJsonDocument::fromJson(m_fake->get("/__fake/stats")).object();
        for (const QJsonValue &v : s.value(u"memory_calls"_s).toArray())
            if (!v.toString().startsWith(u"GET "_s))
                out << v.toString();
        return out;
    }
    void open(int w = 1240, int h = 800, const QJsonObject &config = {}, const QString &seed = u"design"_s)
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"seed"_s, seed}, {u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.memory"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.memory/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(w, h);
        QVERIFY(waitFor([&] { return m_win->width() == w; }));
        m_win->requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(m_win));
        QVERIFY(shown(u"overviewPage"_s) || shown(u"pageList"_s));
    }
    void page(const QString &id)
    {
        click(u"page_"_s + id);
        QVERIFY2(shown(id + u"Page"_s), qPrintable(id));
    }

private Q_SLOTS:
    void initTestCase()
    {
        g_previous = qInstallMessageHandler(collect);
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
        qInstallMessageHandler(g_previous);
    }
    void init() { g_warnings.clear(); }
    void cleanup() { QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u'\n'))); }

    void the_overview_says_whether_memory_works()
    {
        open();
        QVERIFY(waitFor([&] { return textOf(u"pageTitle"_s) == u"Memory is working"_s; }));
        QVERIFY(shown(u"figure_events"_s));
        QVERIFY(shown(u"who_mira"_s));
        const QString all = spoken(m_win->contentItem());
        for (const QString &want : {u"Events kept: 12,480"_s, u"Sessions: 326"_s, u"Search index: Not reported"_s})
            QVERIFY2(all.contains(want), qPrintable(want));
        QVERIFY(!all.contains(u"localhost"_s));
    }

    void every_page_opens_wide_and_narrow()
    {
        for (const QSize size : {QSize(1240, 800), QSize(1920, 1080), QSize(390, 844)}) {
            open(size.width(), size.height());
            for (const QString &id : {u"overview"_s, u"sessions"_s, u"how"_s, u"agents"_s, u"settings"_s}) {
                page(id);
                auto *title = visible(u"pageTitle"_s);
                QVERIFY2(title && title->width() > 40, qPrintable(id));
                if (size.width() < 600) {
                    QTest::keyClick(m_win, Qt::Key_Escape);
                    QVERIFY2(shown(u"pageList"_s), qPrintable(id));
                }
            }
        }
    }

    void a_session_is_found_opened_and_holds_no_secret()
    {
        const QJsonObject line{{u"timestamp"_s, 1790000000.0}, {u"event_type"_s, u"conversation"_s},
                               {u"data"_s, QJsonObject{{u"content"_s, u"the key is "_s + SECRET}}}};
        const QString raw = QString::fromUtf8(QJsonDocument(line).toJson(QJsonDocument::Compact));
        open(1920, 1080, {{u"memory"_s, QJsonObject{{u"lines"_s, QJsonArray{raw}}}}});
        page(u"sessions"_s);
        engine()->setProperty("page", u"sessions"_s);
        QMetaObject::invokeMethod(engine(), "search", Q_ARG(QString, u"backup"_s));
        click(u"session_41"_s);
        QVERIFY(shown(u"event_0"_s));
        const QString all = spoken(m_win->contentItem());
        QVERIFY(all.contains(u"[hidden]"_s));
        QVERIFY(!all.contains(SECRET));
        QVERIFY(!all.contains(u"fake-private"_s));
    }

    void a_day_without_sessions_says_so()
    {
        open(1240, 800, {}, u"empty"_s);
        page(u"sessions"_s);
        QVERIFY(shown(u"noSessions"_s));
        QVERIFY(shown(u"calendar"_s));
        page(u"agents"_s);
        QVERIFY(shown(u"noAgents"_s));
    }

    void the_calendar_is_worked_with_keys()
    {
        open();
        page(u"sessions"_s);
        QVERIFY(shown(u"calendar"_s));
        QQuickItem *month = visible(u"calendar"_s);
        month->forceActiveFocus(Qt::TabFocusReason);
        const QString today = QDateTime::currentDateTimeUtc().date().toString(Qt::ISODate);
        QCOMPARE(month->property("cursor").toString(), today);
        QTest::keyClick(m_win, Qt::Key_Left);
        QTest::keyClick(m_win, Qt::Key_Return);
        const QString before = QDateTime::currentDateTimeUtc().date().addDays(-1).toString(Qt::ISODate);
        QVERIFY(waitFor([&] { return engine()->property("sessionsView").toMap().value(u"date"_s).toString() == before; }));
    }

    void rebuild_asks_first()
    {
        open();
        page(u"how"_s);
        click(u"rebuild"_s);
        QVERIFY(shown(u"confirmButton"_s) || waitFor([&] {
            return m_win->findChild<QObject *>(u"rebuildSheet"_s)->property("opened").toBool();
        }));
        QVERIFY(changes().isEmpty()); // nothing is sent by asking
        QMetaObject::invokeMethod(m_win->findChild<QObject *>(u"rebuildSheet"_s), "accepted");
        QVERIFY(waitFor([&] { return changes() == QStringList{u"POST /api/memory/catalog/rebuild"_s}; }));
        QVERIFY(shown(u"run_0"_s));
    }

    void a_layer_and_a_setting_are_saved_from_their_controls()
    {
        open(1240, 900);
        page(u"agents"_s);
        QVERIFY(shown(u"layer_vector"_s));
        QMetaObject::invokeMethod(visible(u"layer_vector"_s), "flipped", Q_ARG(bool, true));
        QVERIFY(waitFor([&] { return changes() == QStringList{u"PUT /api/agents/mira/memory-config"_s}; }));
        page(u"settings"_s);
        QVERIFY(shown(u"set_crystallize_enabled"_s));
        QMetaObject::invokeMethod(visible(u"set_crystallize_enabled"_s), "flipped", Q_ARG(bool, false));
        click(u"save"_s);
        QVERIFY(waitFor([&] { return changes().contains(u"PUT /api/memory/settings"_s); }));
        QVERIFY(shown(u"actionNotice"_s));
    }

    void a_member_is_offered_no_change()
    {
        open(1240, 800, {{u"member"_s, true}});
        QVERIFY(waitFor([&] { return textOf(u"pageTitle"_s) == u"You can read the sessions"_s; }));
        page(u"how"_s);
        QVERIFY(shown(u"readOnly"_s));
        QVERIFY(!visible(u"sortYesterday"_s));
        QVERIFY(!visible(u"rebuild"_s));
        page(u"settings"_s);
        QVERIFY(!visible(u"save"_s));
        QVERIFY(!visible(u"changeService"_s));
        QVERIFY(!visible(u"changeModel"_s));
        QVERIFY(changes().isEmpty());
    }

    void a_controller_that_fails_says_so_and_can_be_retried()
    {
        open(1240, 800, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/memory/"_s}, {u"method"_s, u"GET"_s},
                                                   {u"status"_s, 500}, {u"times"_s, 99}}}});
        QVERIFY(waitFor([&] { return textOf(u"pageTitle"_s) == u"Memory could not be asked"_s; }));
        m_fake->config({{u"fail"_s, QJsonValue()}});
        click(u"refresh"_s);
        QVERIFY(waitFor([&] { return textOf(u"pageTitle"_s) == u"Memory is working"_s; }));
    }

    void signed_out_shows_the_sign_in()
    {
        open();
        m_host->session().signOut();
        QVERIFY(shown(u"signIn"_s));
        QVERIFY(!visible(u"overviewPage"_s));
    }
};

QTEST_MAIN(TstMemoryUi)
#include "tst_memory_ui.moc"

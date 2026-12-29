// SPDX-License-Identifier: AGPL-3.0-or-later
// The Routines window against the fake controller: what it shows in each state,
// that changes reach the controller from the real controls, and that neither the
// sign-in password nor the server's error text reaches accessible text.
// Routines have no secret field of their own, so that is what there is to check.
#include <QAccessible>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
const QString PASSWORD = u"hunter2-secret-pw"_s;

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

class TstRoutinesUi : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    QQuickItem *visible(const QString &name)
    {
        // sheets live in the overlay, which is a child of the content item
        return findItem(m_win->contentItem(),
                        [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    bool shown(const QString &name)
    {
        return waitFor([&] { auto *i = visible(name); return i && i->height() > 0; });
    }
    bool gone(const QString &name)
    {
        return waitFor([&] { return visible(name) == nullptr; });
    }
    void click(const QString &name)
    {
        QVERIFY2(shown(name), qPrintable(name));
        QVERIFY2(visible(name)->isEnabled() || waitFor([&] { return visible(name)->isEnabled(); }), qPrintable(name));
        QMetaObject::invokeMethod(visible(name), "clicked");
    }
    void type(const QString &name, const QString &text)
    {
        QVERIFY2(shown(name), qPrintable(name));
        auto *i = visible(name);
        i->setProperty("text", text);
        QMetaObject::invokeMethod(i, "textEdited"); // a TaosArea has no such signal and needs none
    }
    QString textOf(const QString &name)
    {
        auto *i = visible(name);
        return i ? i->property("text").toString() : QString();
    }
    QObject *engine() { return m_win->findChild<QObject *>(u"routines"_s); }
    QStringList changes()
    {
        QStringList out;
        for (const QJsonValue &v : QJsonDocument::fromJson(m_fake->get("/__fake/calls")).array())
            if (!v.toString().startsWith(u"GET "_s))
                out << v.toString();
        return out;
    }
    QJsonObject stored(const QString &name)
    {
        for (const QJsonValue &v : QJsonDocument::fromJson(m_fake->get("/__fake/rows")).array())
            if (v.toObject().value(u"name"_s).toString() == name)
                return v.toObject();
        return {};
    }
    void open(int w, int h, const QJsonObject &config = {})
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = new AppHost(m_fake->url(), u"alex"_s, PASSWORD, u"my.taos.routines"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.routines/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(w, h);
        QVERIFY(waitFor([&] { return m_win->width() == w; }));
        engine()->setProperty("utcOffset", 0);
    }
    void openList(int w = 1240, int h = 800)
    {
        open(w, h);
        QVERIFY(shown(u"routine_2"_s));
        // the agents are a second answer: until it is here a row has the agent's id for a name
        QVERIFY(waitFor([&] { return !engine()->property("agents").toList().isEmpty(); }));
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
        QVERIFY(shown(u"routineName"_s));
        const QString all = spoken(m_win->contentItem());
        QVERIFY(all.contains(u"Morning brief, Mira · Every weekday at 08:00, Next: "_s));
        QVERIFY(all.contains(u"Switched off"_s));
        QVERIFY(all.contains(u"not proof that it ran"_s));
        QVERIFY(!all.contains(PASSWORD));
    }

    void a_narrow_window_starts_on_the_list_and_opens_a_page()
    {
        openList(390, 844);
        QVERIFY(gone(u"routineName"_s)); // the window was wide until it got this size
        click(u"routine_2"_s);
        QVERIFY(shown(u"routineName"_s));
        QCOMPARE(textOf(u"routineName"_s), u"Morning brief"_s);
        click(u"backButton"_s);
        QVERIFY(gone(u"routineName"_s));
    }

    void the_switch_reaches_the_controller()
    {
        openList(390, 844);
        click(u"routine_2"_s);
        QVERIFY(shown(u"onSwitch"_s));
        QMetaObject::invokeMethod(visible(u"onSwitch"_s), "flipped", Q_ARG(bool, false));
        QVERIFY(waitFor([&] { return !stored(u"Morning brief"_s).value(u"enabled"_s).toBool(); }));
        QCOMPARE(changes(), QStringList{u"PUT /api/tasks/2"_s});
        QVERIFY(waitFor([&] { return !visible(u"onSwitch"_s)->property("checked").toBool(); }));
    }

    void an_empty_routine_is_made_from_the_sheet()
    {
        openList();
        click(u"sideAction"_s);
        click(u"startEmpty"_s);
        QVERIFY(shown(u"formSubmit"_s));
        QVERIFY(!visible(u"formSubmit"_s)->isEnabled()); // no name, no command
        type(u"name"_s, u"Tidy"_s);
        type(u"command"_s, u"create_backup"_s);
        QVERIFY(waitFor([&] { return visible(u"formSubmit"_s)->isEnabled(); }));
        QVERIFY(textOf(u"schedulePreview"_s).startsWith(u"Every day at 09:00. Next: "_s));
        click(u"formSubmit"_s);
        QVERIFY(gone(u"formSubmit"_s));
        QCOMPARE(stored(u"Tidy"_s).value(u"schedule"_s).toString(), u"0 9 * * *"_s);
    }

    void a_wrong_time_keeps_the_button_off()
    {
        openList();
        click(u"sideAction"_s);
        click(u"startEmpty"_s);
        type(u"name"_s, u"a"_s);
        type(u"command"_s, u"b"_s);
        type(u"time"_s, u"25:00"_s);
        QVERIFY(waitFor([&] { return !visible(u"formSubmit"_s)->isEnabled(); }));
        QCOMPARE(textOf(u"schedulePreview"_s), u"Write the time as 09:00."_s);
    }

    void edit_keeps_what_was_there()
    {
        openList(390, 844);
        click(u"routine_2"_s);
        click(u"editRound"_s);
        QVERIFY(shown(u"formSubmit"_s));
        QCOMPARE(textOf(u"name"_s), u"Morning brief"_s);
        QCOMPARE(textOf(u"time"_s), u"08:00"_s);
        QVERIFY(!visible(u"agent"_s));
        QCOMPARE(textOf(u"agentFixed"_s), u"Mira"_s);
        type(u"name"_s, u"Early brief"_s);
        click(u"formSubmit"_s);
        QVERIFY(gone(u"formSubmit"_s));
        QCOMPARE(stored(u"Early brief"_s).value(u"schedule"_s).toString(), u"0 8 * * 1-5"_s);
    }

    void delete_asks_first_and_names_it()
    {
        openList(390, 844);
        click(u"routine_2"_s);
        click(u"removeRoutine"_s);
        QVERIFY(shown(u"confirmAccept"_s));
        QCOMPARE(textOf(u"confirmTitle"_s), u"Delete Morning brief?"_s);
        QCOMPARE(changes(), QStringList());
        click(u"confirmAccept"_s);
        QVERIFY(gone(u"confirmAccept"_s));
        QCOMPARE(changes(), QStringList{u"DELETE /api/tasks/2"_s});
    }

    void a_preset_is_added_for_the_chosen_agent()
    {
        openList();
        click(u"sideAction"_s);
        click(u"preset_1"_s);
        QVERIFY(shown(u"presetAdd"_s));
        QVERIFY(!visible(u"presetAdd"_s)->isEnabled()); // no agent chosen
        QVERIFY(spoken(m_win->contentItem()).contains(u"Memory Cleanup"_s));
        visible(u"presetAgent"_s)->setProperty("currentIndex", 2);
        click(u"presetAdd"_s);
        QVERIFY(gone(u"presetAdd"_s));
        QCOMPARE(stored(u"Daily Embed"_s).value(u"agent_name"_s).toString(), u"pip"_s); // the list is by name
    }

    void the_states_are_drawn()
    {
        open(1240, 800, {{u"delay_ms"_s, 3000}, {u"delay_path"_s, u"/api/tasks"_s}});
        QVERIFY(shown(u"listSkeleton"_s));
        open(1240, 800, {{u"routines"_s, QJsonArray()}, {u"delay_path"_s, u"/"_s}});
        QVERIFY(shown(u"emptyRoutines"_s));
        QVERIFY(shown(u"emptyAdd"_s));
        open(1240, 800, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/tasks"_s}, {u"status"_s, 500}, {u"times"_s, 99},
                                                 {u"message"_s, u"SERVER-WORDS"_s}}}});
        QVERIFY(shown(u"loadError"_s));
        QVERIFY(shown(u"retry"_s));
        QVERIFY(!spoken(m_win->contentItem()).contains(u"SERVER-WORDS"_s));
        open(1240, 800, {{u"member"_s, true}});
        QVERIFY(shown(u"forbidden"_s));
        QVERIFY(!visible(u"sideAction"_s));
        QCOMPARE(changes(), QStringList());
        openList();
        m_host->session().signOut();
        QVERIFY(shown(u"signIn"_s));
        QVERIFY(!spoken(m_win->contentItem()).contains(u"Morning brief"_s));
    }
};

QTEST_MAIN(TstRoutinesUi)
#include "tst_routines_ui.moc"

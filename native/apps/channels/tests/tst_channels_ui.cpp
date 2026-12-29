// SPDX-License-Identifier: AGPL-3.0-or-later
// The Channels window against the fake controller: its states, changes made from
// the real controls, and that no token reaches accessible text or stays in a
// field. Checks that involve a token use QVERIFY, so a failure never prints it.
#include <QAccessible>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
const QString TOKEN = u"tok-NOT-A-TOKEN-5e1b77"_s;
const QString LEAKED = u"raw-NOT-A-TOKEN-91aa"_s;
const QString HOOKKEY = u"hook-NOT-A-KEY-33"_s;

QString spoken(QQuickItem *root)
{
    QString out;
    findItem(root, [&](QQuickItem *i) {
        if (QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i)) {
            out += a->text(QAccessible::Name) + u'\n' + a->text(QAccessible::Description) + u'\n';
            out += a->text(QAccessible::Value) + u'\n';
        }
        // and what is drawn, fields included
        if (i->isVisible() && i->property("echoMode").toInt() == 0)
            out += i->property("text").toString() + u'\n';
        return false;
    });
    return out;
}
} // namespace

class TstChannelsUi : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    QQuickItem *visible(const QString &name)
    {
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
        QVERIFY2(waitFor([&] { return visible(name) && visible(name)->isEnabled(); }), qPrintable(name));
        QMetaObject::invokeMethod(visible(name), "clicked");
    }
    void type(const QString &name, const QString &text)
    {
        QVERIFY2(shown(name), qPrintable(name));
        visible(name)->setProperty("text", text);
    }
    void choose(const QString &name, const QString &value)
    {
        QVERIFY2(shown(name), qPrintable(name));
        auto *i = visible(name);
        int index = -1;
        QVERIFY2(waitFor([&] {
            return QMetaObject::invokeMethod(i, "indexOfValue", Q_RETURN_ARG(int, index), Q_ARG(QVariant, value))
                   && index >= 0;
        }), qPrintable(value));
        i->setProperty("currentIndex", index);
    }
    QString textOf(const QString &name)
    {
        auto *i = visible(name);
        return i ? i->property("text").toString() : QString();
    }
    QString all() { return spoken(m_win->contentItem()); }
    QJsonObject stored(const QString &agent, const QString &type)
    {
        for (const QJsonValue &v : QJsonDocument::fromJson(m_fake->get("/__fake/rows")).array()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"agent_name"_s) == agent && o.value(u"type"_s) == type)
                return o;
        }
        return {};
    }
    void open(int w, int h, const QJsonObject &config = {})
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}, {u"delay_path"_s, u"/"_s}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.channels"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.channels/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(w, h);
        QVERIFY(waitFor([&] { return m_win->width() == w; }));
    }
    void openList(int w = 1240, int h = 800, const QJsonObject &config = {})
    {
        open(w, h, config);
        QVERIFY(shown(u"channel_1"_s));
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

    void a_wide_window_shows_the_list_and_a_page()
    {
        openList();
        QVERIFY(shown(u"channelName"_s));
        QVERIFY(waitFor([&] { return all().contains(u"Mira · "_s); }));
    }

    void a_narrow_window_opens_a_page_from_the_list()
    {
        openList(390, 844);
        QVERIFY(!visible(u"channelName"_s));
        click(u"channel_1"_s);
        QVERIFY(shown(u"channelName"_s));
    }

    void no_token_is_on_a_page_or_in_its_edit_form()
    {
        openList();
        for (const QString &row : {u"channel_3"_s, u"channel_4"_s}) {
            click(row);
            QVERIFY(shown(u"channelName"_s));
            QVERIFY(!all().contains(LEAKED) && !all().contains(HOOKKEY));
            click(u"edit"_s);
            QVERIFY(shown(u"formSubmit"_s));
            QVERIFY(!all().contains(LEAKED) && !all().contains(HOOKKEY));
            click(u"formCancel"_s);
            QVERIFY(gone(u"formSubmit"_s));
        }
    }

    void adding_goes_by_steps_and_the_typed_token_does_not_stay()
    {
        openList();
        click(u"sideAction"_s);
        click(u"kind_telegram"_s);
        QVERIFY(shown(u"formSubmit"_s));
        QVERIFY(!visible(u"formSubmit"_s)->isEnabled()); // no agent yet
        choose(u"agent"_s, u"pip"_s);
        type(u"token_bot_token_secret"_s, TOKEN);
        QVERIFY(!all().contains(TOKEN));
        click(u"formSubmit"_s);
        QVERIFY(gone(u"formSubmit"_s));
        QVERIFY(!stored(u"pip"_s, u"telegram"_s).isEmpty());
        QVERIFY(!all().contains(TOKEN));
        // opening it again starts with nothing typed
        click(u"sideAction"_s);
        click(u"kind_telegram"_s);
        QVERIFY(shown(u"token_bot_token_secret"_s));
        QVERIFY(textOf(u"token_bot_token_secret"_s).isEmpty());
    }

    void edit_keeps_the_saved_secret_unless_told_otherwise()
    {
        openList();
        click(u"channel_2"_s);
        click(u"edit"_s);
        type(u"field_smtp_host"_s, u"mail.example.com"_s);
        click(u"formSubmit"_s);
        QVERIFY(gone(u"formSubmit"_s));
        const QJsonObject row = stored(u"mira"_s, u"email"_s);
        QCOMPARE(row.value(u"config"_s).toObject().value(u"email_secret"_s).toString(), u"mail-mira"_s);
        QCOMPARE(row.value(u"enabled"_s), QJsonValue(false));
    }

    void remove_asks_first_and_names_it()
    {
        openList();
        click(u"channel_1"_s);
        click(u"removeChannel"_s);
        QVERIFY(shown(u"confirmAccept"_s));
        QVERIFY(waitFor([&] { return textOf(u"confirmTitle"_s) == u"Remove Telegram for Mira?"_s; }));
        QVERIFY(!stored(u"mira"_s, u"telegram"_s).isEmpty());
        click(u"confirmAccept"_s);
        QVERIFY(gone(u"confirmAccept"_s));
        QVERIFY(stored(u"mira"_s, u"telegram"_s).isEmpty());
    }

    void a_member_fills_no_secret_field()
    {
        openList(1240, 800, {{u"member"_s, true}});
        QVERIFY(!visible(u"channel_3"_s));
        click(u"sideAction"_s);
        click(u"kind_telegram"_s);
        QVERIFY(shown(u"adminOnly_bot_token_secret"_s));
        QVERIFY(!visible(u"field_bot_token_secret"_s));
        QVERIFY(!visible(u"token_bot_token_secret"_s));
        choose(u"agent"_s, u"mira"_s);
        QVERIFY(waitFor([&] { return !visible(u"formSubmit"_s)->isEnabled(); }));
    }

    void the_states_are_drawn()
    {
        open(1240, 800, {{u"delay_ms"_s, 3000}, {u"delay_path"_s, u"/api/channels"_s}});
        QVERIFY(shown(u"listSkeleton"_s));
        open(1240, 800, {{u"channels"_s, QJsonArray()}});
        QVERIFY(shown(u"emptyChannels"_s));
        QVERIFY(shown(u"emptyAdd"_s));
        // the empty words must not push the column's own buttons past its edge
        QQuickItem *plus = visible(u"sideAction"_s);
        QQuickItem *list = visible(u"channelList"_s);
        QVERIFY(plus && list);
        QVERIFY(waitFor([&] { return plus->mapToItem(list, QPointF(plus->width(), 0)).x() <= list->width(); }));
        open(1240, 800, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/channels"_s}, {u"status"_s, 500}, {u"times"_s, 99},
                                                 {u"message"_s, u"SERVER-WORDS"_s}}}});
        QVERIFY(shown(u"loadError"_s));
        QVERIFY(shown(u"retry"_s));
        QVERIFY(!all().contains(u"SERVER-WORDS"_s));
    }
};

QTEST_MAIN(TstChannelsUi)
#include "tst_channels_ui.moc"

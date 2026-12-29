// SPDX-License-Identifier: AGPL-3.0-or-later
// The Channels window against the fake controller: its states, changes made from
// the real controls, and that no token reaches accessible text or stays in a
// field. Checks that involve a token use QVERIFY, so a failure never prints it.
#include "channelsdriver.h"

namespace {
const QString TOKEN = u"tok-NOT-A-TOKEN-5e1b77"_s;
const QString LEAKED = u"raw-NOT-A-TOKEN-91aa"_s;
const QString HOOKKEY = u"hook-NOT-A-KEY-33"_s;
} // namespace

class TstChannelsUi : public QObject
{
    Q_OBJECT
    std::unique_ptr<ChannelsDriver> d;

    QQuickItem *visible(const QString &name) { return d->visible(name); }
    bool shown(const QString &name) { return d->shown(name); }
    bool gone(const QString &name) { return d->gone(name); }
    void click(const QString &name) { QVERIFY2(d->click(name), qPrintable(d->why)); }
    void type(const QString &name, const QString &text)
    {
        QVERIFY2(d->shown(name), qPrintable(d->why));
        d->visible(name)->setProperty("text", QString()); // what is there already is replaced
        QVERIFY2(d->type(name, text), qPrintable(d->why));
    }
    void choose(const QString &name, const QString &value) { QVERIFY2(d->choose(name, value), qPrintable(d->why)); }
    QString textOf(const QString &name) { return d->textOf(name); }
    QString all() { return d->spoken(); }
    QJsonObject stored(const QString &agent, const QString &type) { return d->stored(agent, type); }
    void open(int w, int h, const QJsonObject &config = {}) { QVERIFY2(d->open(w, h, config), qPrintable(d->why)); }
    void openList(int w = 1240, int h = 800, const QJsonObject &config = {})
    {
        QVERIFY2(d->openList(w, h, config), qPrintable(d->why));
    }

private Q_SLOTS:
    void initTestCase()
    {
        d = std::make_unique<ChannelsDriver>();
        QVERIFY(d->fake.ok());
    }
    void cleanupTestCase() { d.reset(); }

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

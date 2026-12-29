// SPDX-License-Identifier: AGPL-3.0-or-later
// What the Channels window says: a picture for each kind, each channel's state with an icon and a word, and
// words on the right side (or the whole of a narrow window) when there is no channel to show.
#include "channelsdriver.h"

class TstChannelsStates : public QObject
{
    Q_OBJECT
    std::unique_ptr<ChannelsDriver> d;

    static QJsonObject failing(const QString &path, int status = 500)
    {
        return {{u"fail"_s, QJsonObject{{u"path"_s, path}, {u"method"_s, u"GET"_s}, {u"status"_s, status},
                                        {u"times"_s, 99}, {u"message"_s, u"SERVER-WORDS"_s}}}};
    }
    static QJsonObject row(int id, const QString &type)
    {
        return {{u"id"_s, id}, {u"agent_name"_s, u"mira"_s}, {u"type"_s, type}, {u"config"_s, QJsonObject()},
                {u"enabled"_s, true}};
    }
    /// The name of the first glyph with this objectName inside the row.
    QString glyphIn(const QString &rowName, const QString &part)
    {
        QQuickItem *r = d->visible(rowName);
        QQuickItem *g = findItem(r, [&](QQuickItem *i) { return i->objectName() == part && i->isVisible(); });
        return g ? g->property(part == u"kindTile"_s ? "glyph" : "name").toString() : QString();
    }
    QString said(const QString &rowName)
    {
        return QAccessible::queryAccessibleInterface(d->visible(rowName))->text(QAccessible::Name);
    }
    static void sizes()
    {
        QTest::addColumn<int>("w");
        QTest::addColumn<int>("h");
        QTest::newRow("wide") << 1240 << 800;
        QTest::newRow("narrow") << 640 << 800;
        QTest::newRow("phone") << 390 << 844;
    }
    static bool compact(int w) { return w < 700; }
    /// The words stand in the pane that is read: the right one, or the only one.
    bool inThePane(const QString &name, int w)
    {
        QQuickItem *i = d->visible(name);
        return i && d->countOf(name) == 1
               && (compact(w) || i->mapToScene(QPointF(0, 0)).x() >= d->visible(u"detailPane"_s)->x());
    }

private Q_SLOTS:
    void initTestCase()
    {
        d = std::make_unique<ChannelsDriver>();
        QVERIFY(d->fake.ok());
    }
    void cleanupTestCase() { d.reset(); }

    void every_kind_has_its_own_picture()
    {
        const QStringList kinds{u"web-chat"_s, u"telegram"_s, u"email"_s, u"discord"_s, u"slack"_s,
                                u"signal"_s, u"matrix"_s, u"webhook"_s, u"made-up-later"_s};
        QJsonArray rows;
        for (int i = 0; i < kinds.size(); ++i)
            rows << row(i + 1, kinds.at(i));
        QVERIFY2(d->openList(1240, 800, {{u"channels"_s, rows}}), qPrintable(d->why));
        QHash<QString, QString> seen; // glyph -> kind
        for (int i = 0; i < kinds.size(); ++i) {
            const QString glyph = glyphIn(u"channel_%1"_s.arg(i + 1), u"kindTile"_s);
            QVERIFY2(!glyph.isEmpty(), qPrintable(kinds.at(i)));
            QVERIFY2(!seen.contains(glyph), qPrintable(kinds.at(i) + u" looks like "_s + seen.value(glyph)));
            seen.insert(glyph, kinds.at(i));
        }
        // the page and the list of kinds use the same picture
        QVERIFY2(d->click(u"channel_3"_s), qPrintable(d->why));
        QVERIFY(waitFor([&] { return d->textOf(u"channelName"_s) == u"Email"_s; }));
        QCOMPARE(glyphIn(u"channelPage"_s, u"kindTile"_s), seen.key(u"email"_s));
        QVERIFY2(d->click(u"sideAction"_s), qPrintable(d->why));
        QVERIFY2(d->shown(u"kind_email"_s), qPrintable(d->why));
        QCOMPARE(d->visible(u"kindRow_email"_s)->property("glyph").toString(), seen.key(u"email"_s));
    }

    void a_row_says_its_state_with_an_icon_and_a_word_data() { sizes(); }
    void a_row_says_its_state_with_an_icon_and_a_word()
    {
        QFETCH(int, w);
        QFETCH(int, h);
        QVERIFY2(d->openList(w, h), qPrintable(d->why));
        QVERIFY(waitFor([&] { return said(u"channel_1"_s).endsWith(u", On"_s); }));
        const QList<QPair<QString, QString>> want{{u"check-circle"_s, u"On"_s}, {u"pause"_s, u"Off"_s},
                                                  {u"circle-dashed"_s, u"Not known"_s},
                                                  {u"alert"_s, u"Needs attention: not running"_s}};
        for (int i = 0; i < want.size(); ++i) {
            const QString name = u"channel_%1"_s.arg(i + 1);
            QCOMPARE(glyphIn(name, u"stateGlyph"_s), want.at(i).first);
            QVERIFY2(said(name).endsWith(u", "_s + want.at(i).second), qPrintable(said(name)));
            QQuickItem *word = findItem(d->visible(name), [](QQuickItem *t) { return t->objectName() == u"stateWord"_s; });
            QVERIFY(word);
            QCOMPARE(word->property("text").toString(), want.at(i).second);
            QVERIFY2(!word->property("truncated").toBool(), qPrintable(want.at(i).second));
        }
    }

    void a_controller_that_does_not_say_is_not_known()
    {
        QVERIFY2(d->openList(1240, 800, {{u"live"_s, QJsonValue()}}), qPrintable(d->why));
        QVERIFY(waitFor([&] { return !d->engine()->property("loading").toBool(); }));
        QTest::qWait(300);
        QCOMPARE(glyphIn(u"channel_1"_s, u"stateGlyph"_s), u"circle-dashed"_s);
        QVERIFY(said(u"channel_1"_s).endsWith(u", Not known"_s));
        QCOMPARE(glyphIn(u"channel_2"_s, u"stateGlyph"_s), u"pause"_s); // switched off is known all the same
        QVERIFY(!d->spoken().contains(u"working"_s, Qt::CaseInsensitive));
    }

    void still_reading_is_said_data() { sizes(); }
    void still_reading_is_said()
    {
        QFETCH(int, w);
        QFETCH(int, h);
        QVERIFY(d->open(w, h, {{u"delay_ms"_s, 3000}, {u"delay_path"_s, u"/api/channels"_s}}));
        QVERIFY2(d->shown(u"paneLoading"_s), qPrintable(d->why));
        QVERIFY(inThePane(u"paneLoading"_s, w));
        QVERIFY(d->spoken().contains(u"Reading the channels"_s));
        QVERIFY2(d->shown(u"channel_1"_s), qPrintable(d->why));
        QVERIFY2(d->gone(u"paneLoading"_s), qPrintable(d->why));
    }

    void an_empty_list_says_what_to_do_data() { sizes(); }
    void an_empty_list_says_what_to_do()
    {
        QFETCH(int, w);
        QFETCH(int, h);
        QVERIFY(d->open(w, h, {{u"channels"_s, QJsonArray()}}));
        QVERIFY2(d->shown(u"emptyChannels"_s), qPrintable(d->why));
        QVERIFY(inThePane(u"emptyChannels"_s, w));
        QVERIFY2(d->click(u"emptyAdd"_s), qPrintable(d->why));
        QVERIFY2(d->shown(u"kind_telegram"_s), qPrintable(d->why));
    }

    void a_failed_read_can_be_tried_again_data() { sizes(); }
    void a_failed_read_can_be_tried_again()
    {
        QFETCH(int, w);
        QFETCH(int, h);
        QVERIFY(d->open(w, h, failing(u"/api/channels"_s)));
        QVERIFY2(d->shown(u"loadError"_s), qPrintable(d->why));
        QVERIFY(inThePane(u"loadError"_s, w));
        QVERIFY(!d->spoken().contains(u"SERVER-WORDS"_s));
        d->fake.config({{u"fail"_s, QJsonValue()}});
        QVERIFY2(d->click(u"retry"_s), qPrintable(d->why));
        QVERIFY2(d->shown(u"channel_1"_s), qPrintable(d->why));
        QVERIFY2(d->gone(u"loadError"_s), qPrintable(d->why));
    }

    void nothing_chosen_says_what_to_do()
    {
        QVERIFY2(d->openList(), qPrintable(d->why));
        // a search leaves the choice to the person
        d->engine()->setProperty("query", u"mira"_s);
        QMetaObject::invokeMethod(d->engine(), "select", Q_ARG(int, 0));
        QVERIFY2(d->shown(u"chooseChannel"_s), qPrintable(d->why));
        QVERIFY(inThePane(u"chooseChannel"_s, 1240));
        QVERIFY(d->spoken().contains(u"Pick one in the list"_s));
        d->engine()->setProperty("query", u"nobody"_s);
        QVERIFY(waitFor([&] { return d->spoken().contains(u"Nothing found"_s); }));
    }

    void a_channel_just_added_that_cannot_be_read_back_is_not_a_blank_page_data() { sizes(); }
    void a_channel_just_added_that_cannot_be_read_back_is_not_a_blank_page()
    {
        QFETCH(int, w);
        QFETCH(int, h);
        QVERIFY2(d->openList(w, h), qPrintable(d->why));
        QVERIFY2(d->click(u"sideAction"_s) && d->click(u"kind_web-chat"_s) && d->choose(u"agent"_s, u"pip"_s),
                 qPrintable(d->why));
        d->fake.config(failing(u"/api/channels"_s));
        QVERIFY2(d->click(u"formSubmit"_s) && d->gone(u"formSubmit"_s), qPrintable(d->why));
        QVERIFY2(d->shown(u"loadError"_s), qPrintable(d->why));
        d->fake.config({{u"fail"_s, QJsonValue()}});
        QVERIFY2(d->click(u"retry"_s), qPrintable(d->why));
        QVERIFY(waitFor([&] { return d->textOf(u"channelName"_s) == u"Web Chat"_s; }));
    }
};

QTEST_MAIN(TstChannelsStates)
#include "tst_channels_states.moc"

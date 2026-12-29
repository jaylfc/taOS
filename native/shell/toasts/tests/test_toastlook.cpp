// SPDX-License-Identifier: AGPL-3.0-or-later
// The look of a toast (one row, 440 wide) and the rules that come with it, on the real QML offscreen: the tick and
// cross only for the controller's own pair and only when the whole text is readable, Hide never answers, a reply
// opens in a second row, a phone-width screen, light and dark.
#include <QImage>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPainter>

#include "qmlrig.h"

class TestToastLook : public QObject
{
    Q_OBJECT
    QmlRig r;

    void show(const Toast &t)
    {
        r.model->add(t);
        QTRY_COMPARE(r.find(u"toast"_s).size(), 1);
        QTest::qWait(30); // polish: the text is laid out
    }

private Q_SLOTS:
    void initTestCase() { QVERIFY(r.start()); }
    void cleanup()
    {
        r.clear();
        QTRY_COMPARE(r.find(u"toast"_s).size(), 0);
        r.view->rootObject()->setProperty("screenWidth", 1920);
        r.launched.clear();
    }

    void a_card_is_440_wide_and_one_row_high()
    {
        show(QmlRig::mk(u"fd:1"_s, u"Build"_s, u"Kilo Build 2"_s, u"Tests finished, ready to look at"_s));
        QQuickItem *card = r.one(u"card"_s);
        QVERIFY(card);
        QCOMPARE(card->width(), 440.0);
        QCOMPARE(card->height(), 60.0);
        QCOMPARE(card->property("radius").toReal(), 30.0);
        QQuickItem *time = r.one(u"toastTime"_s);
        QVERIFY(time);
        QCOMPARE(time->property("text").toString(), u"now"_s);
    }

    void the_time_counts_up_and_gives_way_to_actions()
    {
        Toast t = QmlRig::mk(u"fd:1"_s, u"Build"_s, u"Done"_s);
        t.postedAt = r.now / 1000 - 125;
        show(t);
        QQuickItem *time = r.one(u"toastTime"_s);
        QVERIFY(time);
        QCOMPARE(time->property("text").toString(), u"2 min"_s);
        t.actions = {{u"open"_s, u"Open"_s, QString()}};
        r.model->add(t);
        QTRY_VERIFY(r.find(u"toastTime"_s).isEmpty());
        QQuickItem *b = r.one(u"toastButton"_s);
        QVERIFY(b);
        QCOMPARE(b->height(), 36.0);
    }

    void the_controller_pair_is_a_cross_and_a_tick_with_the_labels_as_names()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, {{u"allow"_s, u"Allow"_s}, {u"no"_s, u"Not now"_s}}));
        QQuickItem *yes = r.one(u"toastApprove"_s);
        QQuickItem *no = r.one(u"toastReject"_s);
        QVERIFY(yes && no);
        QVERIFY(r.find(u"toastButton"_s).isEmpty());
        QCOMPARE(yes->width(), 36.0);
        QCOMPARE(yes->height(), 36.0);
        QCOMPARE(no->width(), 36.0);
        QVERIFY(QmlRig::rectOf(no).right() < QmlRig::rectOf(yes).left()); // cross, then tick
        QCOMPARE(QmlRig::a11yName(yes), u"Allow"_s);
        QCOMPARE(QmlRig::a11yName(no), u"Not now"_s);
        r.hover(no);
        QTRY_COMPARE(r.find(u"toastTooltip"_s).size(), 1);
        QCOMPARE(r.one(u"toastTooltip"_s)->property("text").toString(), u"Not now"_s);
    }

    void the_order_the_controller_sends_them_in_does_not_matter()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, {{u"reject"_s, u"Reject"_s}, {u"approve"_s, u"Approve"_s}}));
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        QQuickItem *yes = r.one(u"toastApprove"_s);
        QVERIFY(yes);
        r.click(yes);
        QTRY_COMPARE(act.size(), 1);
        QCOMPARE(act[0][1].toString(), u"approve"_s);
    }

    void no_icons_for_an_app_or_for_anything_but_exactly_that_pair_data()
    {
        QTest::addColumn<QStringList>("keys");
        QTest::addColumn<bool>("controller");
        QTest::newRow("an app that names its keys approve") << QStringList{u"approve"_s, u"deny"_s} << false;
        QTest::newRow("three actions") << QStringList{u"approve"_s, u"deny"_s, u"later"_s} << true;
        QTest::newRow("two that approve") << QStringList{u"approve"_s, u"accept"_s} << true;
        QTest::newRow("options of its own") << QStringList{u"red"_s, u"blue"_s} << true;
    }
    void no_icons_for_an_app_or_for_anything_but_exactly_that_pair()
    {
        QFETCH(QStringList, keys);
        QFETCH(bool, controller);
        QList<std::pair<QString, QString>> a;
        for (const QString &k : keys)
            a.append({k, u"Approve"_s}); // the label never decides
        show(QmlRig::decision(1, u"Publish it?"_s, a, false, controller));
        QTRY_COMPARE(r.find(u"toastButton"_s).size(), keys.size());
        QVERIFY(r.find(u"toastApprove"_s).isEmpty());
        QVERIFY(r.find(u"toastReject"_s).isEmpty());
    }

    // has_default is on: a press on a button must not also be a click on the card, which would open instead.
    void a_press_on_the_cross_rejects_and_never_only_dismisses()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair()));
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        QSignalSpy gone(r.model, &ToastModel::dismissRequested);
        QQuickItem *no = r.one(u"toastReject"_s);
        QVERIFY(no);
        r.click(no);
        QTest::qWait(50);
        QCOMPARE(act.size(), 1);
        QCOMPARE(act[0][1].toString(), u"deny"_s);
        QCOMPARE(gone.size(), 0);
    }

    void a_press_on_hide_never_answers()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair()));
        QVERIFY(r.find(u"toastClose"_s).isEmpty()); // no close cross: it looked like Reject
        QQuickItem *hide = r.one(u"toastHide"_s);
        QVERIFY(hide);
        QCOMPARE(QmlRig::a11yName(hide), u"Hide"_s);
        QVERIFY(!hide->property("shown").toBool()); // only on hover or keyboard focus
        r.hover(r.one(u"card"_s));
        QTRY_VERIFY(hide->property("shown").toBool());
        QQuickItem *card = r.one(u"card"_s);
        QVERIFY(QmlRig::rectOf(hide).center().x() < QmlRig::rectOf(card).left() + 20); // the top left corner
        QVERIFY(QmlRig::rectOf(hide).center().y() < QmlRig::rectOf(card).top() + 20);
        r.hover(hide);
        QTRY_VERIFY(hide->property("shown").toBool());
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        QSignalSpy gone(r.model, &ToastModel::dismissRequested);
        r.click(hide);
        QTRY_COMPARE(gone.size(), 1);
        QCOMPARE(gone[0][1].toInt(), 2);
        QTest::qWait(50);
        QCOMPARE(act.size(), 0);
    }

    void the_keyboard_reaches_hide_cross_and_tick()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair()));
        QQuickItem *t = r.one(u"toast"_s);
        t->forceActiveFocus();
        QQuickItem *hide = r.one(u"toastHide"_s);
        QVERIFY(hide);
        QTRY_VERIFY(hide->property("shown").toBool());
        QStringList seen;
        for (int i = 0; i < 4; ++i) {
            QTest::keyClick(r.view, Qt::Key_Tab);
            if (QQuickItem *f = r.view->activeFocusItem())
                seen << f->objectName();
        }
        QVERIFY2(seen.contains(u"toastHide"_s), qPrintable(seen.join(u' ')));
        QVERIFY(seen.contains(u"toastReject"_s));
        QVERIFY(seen.contains(u"toastApprove"_s));
    }

    void text_that_does_not_fit_gets_only_open_data()
    {
        QTest::addColumn<QString>("body");
        QTest::addColumn<QString>("title");
        const QString ok = u"Decision needed"_s;
        QTest::newRow("a long question") << u"alpha needs a decision: delete every file in the shared folder "_s.repeated(8) << ok;
        QTest::newRow("hidden below empty lines") << u"Publish it?\n\n\n\n\nand delete the originals"_s << ok;
        QTest::newRow("one long word") << QString(600, u'x') << ok;
        QTest::newRow("a long title") << u"Publish it?"_s << u"Delete every file in the shared folder "_s.repeated(5);
    }
    void text_that_does_not_fit_gets_only_open()
    {
        QFETCH(QString, body);
        QFETCH(QString, title);
        Toast t = QmlRig::decision(1, body, QmlRig::pair(), true);
        t.summary = title;
        show(t);
        QTRY_COMPARE(r.find(u"toastOpen"_s).size(), 1);
        QVERIFY(r.find(u"toastApprove"_s).isEmpty());
        QVERIFY(r.find(u"toastReject"_s).isEmpty());
        QVERIFY(r.find(u"replyOpen"_s).isEmpty());
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        r.click(r.one(u"toastOpen"_s));
        QTRY_COMPARE(act.size(), 1);
        QCOMPARE(act[0][1].toString(), u"default"_s);
    }

    // Word buttons answer just as much as a tick: any answer of the controller's waits for the whole text.
    void other_answers_of_the_controller_wait_for_the_whole_text_too()
    {
        const QList<std::pair<QString, QString>> three{{u"approve"_s, u"Approve"_s}, {u"deny"_s, u"Deny"_s}, {u"later"_s, u"Later"_s}};
        show(QmlRig::decision(1, u"delete every file in the shared folder "_s.repeated(10), three));
        QTRY_COMPARE(r.find(u"toastOpen"_s).size(), 1);
        QVERIFY(r.find(u"toastButton"_s).isEmpty());
        show(QmlRig::decision(1, u"Publish it?"_s, three));
        QTRY_COMPARE(r.find(u"toastButton"_s).size(), 3);
        QVERIFY(r.find(u"toastOpen"_s).isEmpty());
    }

    void a_question_of_four_lines_keeps_the_tick_and_is_shown_whole()
    {
        show(QmlRig::decision(1, u"one\ntwo\nthree\nfour"_s, QmlRig::pair()));
        QVERIFY(r.one(u"toastApprove"_s));
        QQuickItem *body = r.one(u"toastBody"_s);
        QVERIFY(body);
        QVERIFY(!body->property("truncated").toBool());
        QCOMPARE(body->property("lineCount").toInt(), 4);
    }

    void a_question_with_a_note_has_no_send_button_and_keeps_its_tick_and_cross()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair(), true));
        QTRY_VERIFY(r.one(u"replyOpen"_s));
        QCOMPARE(r.one(u"replyOpen"_s)->property("text").toString(), u"Note"_s);
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        // no Send button on a question, the field takes the whole width
        QVERIFY(r.find(u"replySend"_s).isEmpty());
        QQuickItem *field = r.one(u"replyField"_s);
        QQuickItem *yes = r.one(u"toastApprove"_s);
        QQuickItem *no = r.one(u"toastReject"_s);
        QVERIFY(field && yes && no);
        QCOMPARE(QmlRig::a11yName(field), u"Add a note"_s);
        QCOMPARE(QmlRig::rectOf(field).width(), QmlRig::rectOf(r.one(u"card"_s)).width() - 2 * 10);
        QQuickItem *box = r.one(u"replyBox"_s);
        QVERIFY(box);
        QCOMPARE(box->width(), field->width());
        // tick and cross stay visible and clickable while the field is open
        QVERIFY(yes->isVisible() && no->isVisible());
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        r.click(yes);
        QTRY_COMPARE(act.size(), 1);
        QCOMPARE(act[0][1].toString(), u"approve"_s);
    }

    void pressing_the_tick_with_a_note_sends_one_answer_and_its_note()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair(), true));
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QTest::sendKeyEvent(QTest::Click, r.view, Qt::Key_unknown, u"the summary"_s, Qt::NoModifier);
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        QSignalSpy rep(r.model, &ToastModel::replyRequested);
        QQuickItem *yes = r.one(u"toastApprove"_s);
        QVERIFY(yes);
        r.click(yes);
        QTRY_COMPARE(rep.size(), 1);
        QCOMPARE(act.size(), 0);
        const QJsonObject answer = QJsonDocument::fromJson(rep[0][1].toString().toUtf8()).object();
        QCOMPARE(answer.value(u"value"_s).toString(), u"approve"_s);
        QCOMPARE(answer.value(u"note"_s).toString(), u"the summary"_s);
    }

    void enter_alone_on_a_question_sends_nothing_and_keeps_the_note()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair(), true));
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QTest::sendKeyEvent(QTest::Click, r.view, Qt::Key_unknown, u"the summary"_s, Qt::NoModifier);
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        QSignalSpy rep(r.model, &ToastModel::replyRequested);
        QTest::keyPress(r.view, Qt::Key_Return, Qt::NoModifier);
        QQuickItem *tick = r.one(u"toastApprove"_s);
        QVERIFY(tick);
        QTRY_VERIFY(tick->hasActiveFocus()); // the focus is on the tick, and the tick is not pressed
        // Enter held down repeats, and the repeats now reach the tick: they must not answer the question
        for (int i = 0; i < 3; ++i) {
            QKeyEvent again(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier, u"\r"_s, true);
            QCoreApplication::sendEvent(r.view, &again);
        }
        QTest::keyRelease(r.view, Qt::Key_Return, Qt::NoModifier);
        QTest::qWait(50);
        QCOMPARE(act.size(), 0);
        QCOMPARE(rep.size(), 0);
        QQuickItem *input = r.one(u"replyText"_s);
        QVERIFY(input);
        QCOMPARE(input->property("text").toString(), u"the summary"_s);
        // a second, separate Enter presses the tick, and the answer carries the note
        QSignalSpy once(r.model, &ToastModel::replyRequested);
        QTest::keyClick(r.view, Qt::Key_Return, Qt::NoModifier);
        QTRY_COMPARE(once.size(), 1);
        const QJsonObject answer = QJsonDocument::fromJson(once[0][1].toString().toUtf8()).object();
        QCOMPARE(answer.value(u"value"_s).toString(), u"approve"_s);
        QCOMPARE(answer.value(u"note"_s).toString(), u"the summary"_s);
    }

    void a_refused_question_shows_its_note_and_the_field_takes_the_keyboard_again()
    {
        const Toast question = QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair(), true);
        show(question);
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QTest::sendKeyEvent(QTest::Click, r.view, Qt::Key_unknown, u"the summary"_s, Qt::NoModifier);
        r.click(r.one(u"toastApprove"_s));
        QTRY_VERIFY(r.find(u"replyField"_s).isEmpty()); // on its way: nothing to type into
        QVERIFY(!r.ctl->keyboard());
        r.model->add(question); // refused: notifyd shows the question again
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QQuickItem *input = r.one(u"replyText"_s);
        QVERIFY(input);
        QCOMPARE(input->property("text").toString(), u"the summary"_s);
        QVERIFY(!r.ctl->keyboard()); // it does not take the keyboard from the window the person is in now
        r.click(input);
        QTRY_VERIFY(r.ctl->keyboard());
    }

    void a_tick_without_a_note_works_as_before()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair(), true));
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        r.click(r.one(u"toastApprove"_s));
        QTRY_COMPARE(act.size(), 1);
        QCOMPARE(act[0][1].toString(), u"approve"_s);
    }

    void a_message_still_has_its_send_button()
    {
        Toast t = QmlRig::mk(u"fd:1"_s, u"Mail"_s, u"New mail"_s, u"An invoice for you"_s);
        t.inlineReply = true;
        show(t);
        QCOMPARE(r.one(u"replyOpen"_s)->property("text").toString(), u"Reply"_s);
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QQuickItem *send = r.one(u"replySend"_s);
        QVERIFY(send);
        QCOMPARE(QmlRig::a11yName(send), u"Send"_s);
        QCOMPARE(send->width(), 40.0);
        QCOMPARE(send->height(), 40.0);
        // a message has a Send button the field's width does not take, and the tick is not there
        QVERIFY(r.find(u"toastApprove"_s).isEmpty());
        QVERIFY(r.find(u"toastReject"_s).isEmpty());
        // Send sends the text as it is and closes the field; nothing is kept
        QTest::sendKeyEvent(QTest::Click, r.view, Qt::Key_unknown, u"Thanks"_s, Qt::NoModifier);
        QSignalSpy rep(r.model, &ToastModel::replyRequested);
        r.click(send);
        QTRY_COMPARE(rep.size(), 1);
        QCOMPARE(rep[0][1].toString(), u"Thanks"_s);
        QTRY_VERIFY(r.find(u"replyField"_s).isEmpty());
        QVERIFY(r.model->draft(u"fd:1"_s).isEmpty());
    }

    void reply_opens_a_second_row_and_keeps_its_draft()
    {
        // A message has a Send button and a field in a second row. (A question has no Send: the tick and the cross answer it.)
        Toast t = QmlRig::mk(u"fd:1"_s, u"Mail"_s, u"New mail"_s, u"An invoice for you"_s);
        t.inlineReply = true;
        show(t);
        QQuickItem *reply = r.one(u"replyOpen"_s);
        QVERIFY(reply);
        const qreal closed = r.one(u"card"_s) ? r.one(u"card"_s)->height() : 0;
        QCOMPARE(closed, 60.0);
        r.click(reply);
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QTRY_VERIFY(r.find(u"replyOpen"_s).isEmpty()); // Reply goes while the field is open
        QQuickItem *field = r.one(u"replyField"_s);
        QVERIFY(field);
        QQuickItem *send = r.one(u"replySend"_s);
        QVERIFY(send);
        QCOMPARE(send->width(), 40.0);
        QCOMPARE(send->height(), 40.0);
        QCOMPARE(QmlRig::a11yName(send), u"Send"_s);
        QTest::sendKeyEvent(QTest::Click, r.view, Qt::Key_unknown, u"Yes, but wait"_s, Qt::NoModifier);
        r.model->setReplyOpen(u"fd:1"_s, false);
        QTRY_VERIFY(r.find(u"replyField"_s).isEmpty());
        QCOMPARE(r.model->draft(u"fd:1"_s), u"Yes, but wait"_s);
        r.model->setReplyOpen(u"fd:1"_s, true);
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QQuickItem *input = r.one(u"replyText"_s);
        QVERIFY(input);
        QCOMPARE(input->property("text").toString(), u"Yes, but wait"_s);
    }

    void on_a_phone_the_card_fits_and_the_actions_take_a_second_row()
    {
        QQuickItem *root = r.view->rootObject();
        root->setProperty("screenWidth", 360);
        show(QmlRig::decision(1, u"Can I merge the menu fix?"_s, QmlRig::pair(), true));
        QQuickItem *card = r.one(u"card"_s);
        QVERIFY(card);
        QTRY_COMPARE(card->width(), 336.0);
        QCOMPARE(root->implicitWidth() + 2 * root->property("edgeMargin").toReal(), 360.0);
        QCOMPARE(QmlRig::rectOf(card).left() + root->property("edgeMargin").toReal(), 12.0);
        QQuickItem *title = r.one(u"toastTitle"_s);
        QQuickItem *yes = r.one(u"toastApprove"_s);
        QQuickItem *body = r.one(u"toastBody"_s);
        QVERIFY(title && yes && body);
        QTRY_VERIFY(QmlRig::rectOf(yes).top() >= QmlRig::rectOf(body).bottom());
        QVERIFY(title->width() >= 150);
        QVERIFY(QmlRig::rectOf(yes).right() <= QmlRig::rectOf(card).right() - 9);
    }

    void three_word_buttons_never_squeeze_the_text_under_150()
    {
        Toast t = QmlRig::mk(u"fd:1"_s, u"Mail"_s, u"Invoice for November"_s);
        t.actions = {{u"a"_s, u"Open message"_s, QString()}, {u"b"_s, u"Archive it"_s, QString()}, {u"c"_s, u"Remind me"_s, QString()}};
        t.inlineReply = true;
        show(t);
        QQuickItem *title = r.one(u"toastTitle"_s);
        QQuickItem *card = r.one(u"card"_s);
        QVERIFY(title && card);
        QVERIFY(title->width() >= 150);
        for (QQuickItem *b : r.find(u"toastButton"_s)) {
            QVERIFY(QmlRig::rectOf(b).left() >= QmlRig::rectOf(card).left() + 9);
            QVERIFY(QmlRig::rectOf(b).right() <= QmlRig::rectOf(card).right() - 9);
        }
    }

    void several_from_one_app_are_a_second_circle_and_a_pill()
    {
        for (int i = 1; i <= 4; ++i)
            r.model->add(QmlRig::mk(u"fd:%1"_s.arg(i), u"Grok"_s, u"Grok Build 1"_s, u"Which folder?"_s));
        QTRY_COMPARE(r.find(u"toast"_s).size(), 1);
        QQuickItem *more = r.one(u"stackBadge"_s);
        QVERIFY(more);
        QCOMPARE(more->property("text").toString(), u"3 more"_s);
        QCOMPARE(more->height(), 36.0);
        QVERIFY(r.one(u"stackCircle"_s));
        r.click(more);
        QTRY_COMPARE(r.launched, QStringList{u"taos-notifications"_s});
    }

    void a_critical_one_has_a_danger_title_and_an_exclamation_circle()
    {
        Toast t = QmlRig::mk(u"fd:1"_s, u"Controller"_s, u"Can't reach the controller"_s);
        t.urgency = u"critical"_s;
        show(t);
        QQuickItem *title = r.one(u"toastTitle"_s);
        QVERIFY(title);
        QCOMPARE(title->property("color").value<QColor>(), r.theme->danger());
        QQuickItem *bang = r.one(u"toastBang"_s);
        QVERIFY(bang);
        QCOMPARE(bang->property("color").value<QColor>(), r.theme->danger());
    }

    void light_and_dark_take_their_colours_from_the_theme()
    {
        const QString dir = QStringLiteral(TAOS_TOASTS_QML_DIR "/../../common/resources/themes");
        for (const QString &variant : {u"light"_s, u"dark"_s}) {
            QVERIFY(r.theme->load(u"graphite"_s, variant, {dir}, dir + u"/graphite/theme.json"_s, true));
            show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair()));
            QQuickItem *card = r.one(u"cardFill"_s);
            QQuickItem *title = r.one(u"toastTitle"_s);
            QQuickItem *yes = r.one(u"toastApprove"_s);
            QVERIFY(card && title && yes);
            QColor want = variant == u"light"_s ? r.theme->raised() : r.theme->surface();
            QColor got = card->property("color").value<QColor>();
            QVERIFY(got.alphaF() > 0.95f);
            QCOMPARE(got.rgb(), want.rgb());
            QCOMPARE(title->property("color").value<QColor>(), r.theme->text());
            QCOMPARE(yes->property("color").value<QColor>(), r.theme->accent());
            r.clear();
            QTRY_COMPARE(r.find(u"toast"_s).size(), 0);
        }
    }

    // The card being answered moves to the top of the stack; the typing has to move with it.
    void reply_on_a_lower_card_takes_the_typing()
    {
        Toast older = QmlRig::mk(u"fd:1"_s, u"Chat"_s, u"Ana: lunch?"_s);
        older.inlineReply = true;
        r.model->add(older);
        r.model->add(QmlRig::mk(u"fd:2"_s, u"Mail"_s, u"newer"_s));
        QTRY_COMPARE(r.find(u"toast"_s).size(), 2);
        QTRY_VERIFY(r.one(u"replyOpen"_s));
        QTest::qWait(50);
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QTest::qWait(100);
        QVERIFY(r.view->activeFocusItem());
        QCOMPARE(r.view->activeFocusItem()->objectName(), u"replyText"_s);
    }

    // The same when the answered card is not the one the list calls current (the first that came), with another
    // card holding the keyboard.
    void reply_on_a_newer_card_takes_the_typing()
    {
        r.model->add(QmlRig::mk(u"fd:1"_s, u"Mail"_s, u"older"_s));
        Toast newer = QmlRig::mk(u"fd:2"_s, u"Chat"_s, u"Ana: lunch?"_s);
        newer.inlineReply = true;
        r.model->add(newer);
        QTRY_COMPARE(r.find(u"toast"_s).size(), 2);
        QTRY_VERIFY(r.one(u"replyOpen"_s));
        QTest::qWait(50);
        r.ctl->requestFocus();
        for (QQuickItem *t : r.find(u"toast"_s))
            if (t->property("key").toString() == u"fd:1"_s)
                t->forceActiveFocus();
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QTest::qWait(100);
        QVERIFY(r.view->activeFocusItem());
        QCOMPARE(r.view->activeFocusItem()->objectName(), u"replyText"_s);
    }

    void a_hovered_or_focused_tick_keeps_the_accent_under_its_mark()
    {
        const QString dir = QStringLiteral(TAOS_TOASTS_QML_DIR "/../../common/resources/themes");
        QVERIFY(r.theme->load(u"graphite"_s, u"light"_s, {dir}, dir + u"/graphite/theme.json"_s, true));
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair()));
        QQuickItem *yes = r.one(u"toastApprove"_s);
        QVERIFY(yes);
        yes->forceActiveFocus();
        QTest::qWait(30);
        const QColor got = yes->property("color").value<QColor>(), accent = r.theme->accent();
        QVERIFY2(qAbs(got.red() - accent.red()) + qAbs(got.green() - accent.green()) + qAbs(got.blue() - accent.blue()) < 90,
                 qPrintable(got.name()));
        QVERIFY(r.theme->load(u"graphite"_s, u"dark"_s, {dir}, dir + u"/graphite/theme.json"_s, true));
    }

    void a_swipe_hides_and_neither_answers_nor_opens()
    {
        show(QmlRig::decision(1, u"Publish it?"_s, QmlRig::pair()));
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        QSignalSpy gone(r.model, &ToastModel::dismissRequested);
        QQuickItem *body = r.one(u"toastBody"_s);
        QVERIFY(body);
        const QPoint from = QmlRig::rectOf(body).center().toPoint();
        QTest::mousePress(r.view, Qt::LeftButton, {}, from);
        for (int dx = 20; dx <= 220; dx += 20)
            QTest::mouseMove(r.view, from - QPoint(dx, 0));
        QTest::mouseRelease(r.view, Qt::LeftButton, {}, from - QPoint(220, 0));
        QTRY_COMPARE(gone.size(), 1);
        QCOMPARE(gone[0][1].toInt(), 2);
        QTest::qWait(50);
        QCOMPARE(act.size(), 0);
    }

    // The dimmed Send of an empty reply takes its own press: it must not fall through to the card and open it.
    void a_press_on_the_dimmed_send_does_not_open_the_source()
    {
        show(QmlRig::decision(1, u"Lunch?"_s, {}, true));
        QTRY_VERIFY(r.one(u"replyOpen"_s));
        r.click(r.one(u"replyOpen"_s));
        QTRY_COMPARE(r.find(u"replyField"_s).size(), 1);
        QTest::qWait(30);
        QSignalSpy act(r.model, &ToastModel::actionRequested);
        QSignalSpy rep(r.model, &ToastModel::replyRequested);
        QQuickItem *send = r.one(u"replySend"_s);
        QVERIFY(send);
        r.click(send);
        QTest::qWait(50);
        QCOMPARE(act.size(), 0);
        QCOMPARE(rep.size(), 0);
    }

    // A refused answer comes back with the reason. The reason stands on its own: it must not push the question out of
    // the room it is measured in and take the answers away with it.
    void a_refused_answer_shows_why_and_can_be_given_again()
    {
        const QString question = u"alpha needs a decision: Publish the summary of the three papers to the shared project?"_s;
        const QString why = u"Could not send your answer (the controller did not answer). Try again, or open Decisions."_s;
        const QJsonObject j{{u"id"_s, 1}, {u"app"_s, u"Decisions"_s}, {u"summary"_s, u"Decision needed"_s},
            {u"body"_s, question + u"\n\n"_s + why}, {u"error"_s, why}, {u"has_default"_s, true}, {u"awaits_answer"_s, true},
            {u"actions"_s, QJsonArray{QJsonObject{{u"key"_s, u"approve"_s}, {u"label"_s, u"Approve"_s}},
                                      QJsonObject{{u"key"_s, u"deny"_s}, {u"label"_s, u"Deny"_s}}}}};
        show(toastFromPresenter(j));
        QVERIFY(r.one(u"toastApprove"_s));
        QCOMPARE(r.one(u"toastBody"_s)->property("text").toString(), question);
        QQuickItem *note = r.one(u"toastError"_s);
        QVERIFY(note);
        QCOMPARE(note->property("text").toString(), why);
        QVERIFY(!note->property("truncated").toBool());
    }

    void a_tile_is_cut_round_and_a_shape_is_kept()
    {
        ToastIconProvider p;
        QImage square(64, 64, QImage::Format_ARGB32_Premultiplied);
        square.fill(Qt::red);
        QImage tile(64, 64, QImage::Format_ARGB32_Premultiplied); // as most app icons: rounded, with air around it
        tile.fill(Qt::transparent);
        QPainter g(&tile);
        g.setBrush(Qt::red);
        g.setPen(Qt::NoPen);
        g.drawRoundedRect(8, 8, 48, 48, 10, 10);
        g.end();
        QImage glyph(64, 64, QImage::Format_ARGB32_Premultiplied);
        glyph.fill(Qt::transparent);
        g.begin(&glyph);
        g.setBrush(Qt::red);
        g.setPen(Qt::NoPen);
        g.drawPolygon(QPolygonF{QPointF(8, 56), QPointF(56, 56), QPointF(32, 8)});
        g.end();
        QImage wide(64, 32, QImage::Format_ARGB32_Premultiplied);
        wide.fill(Qt::red);
        const auto through = [&](const QImage &in, const QString &name) {
            const QString path = r.tmp.path() + u'/' + name;
            in.save(path);
            QSize size;
            return p.requestPixmap(QString::fromLatin1(QUrl::toPercentEncoding(path)), &size, QSize(64, 64)).toImage();
        };
        const QImage a = through(square, u"square.png"_s);
        QCOMPARE(a.pixelColor(0, 0).alpha(), 0);
        QCOMPARE(a.pixelColor(32, 32).alpha(), 255);
        const QImage t = through(tile, u"tile.png"_s);
        QCOMPARE(t.pixelColor(2, 32).alpha(), 255); // the tile fills the whole circle, its air is gone
        QCOMPARE(t.pixelColor(6, 6).alpha(), 0); // outside the circle
        QCOMPARE(through(glyph, u"glyph.png"_s).pixelColor(10, 54).alpha(), 255); // its own shape is kept
        const QImage w = through(wide, u"wide.png"_s);
        QCOMPARE(w.width(), 2 * w.height()); // never stretched
        QCOMPARE(w.pixelColor(0, 0).alpha(), 255);
    }
};

QTEST_MAIN(TestToastLook)
#include "test_toastlook.moc"

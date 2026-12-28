// SPDX-License-Identifier: AGPL-3.0-or-later
// The toast model with a fake clock: Do Not Disturb, muted apps, how many at once, grouping per app, timeouts that
// stop under the pointer, critical toasts that stay, replacing in place, and what the person's answers emit.
#include <QJsonArray>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "toastmodel.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

class TestToastModel : public QObject
{
    Q_OBJECT
    QTemporaryDir m_dir;
    int m_n = 0;
    qint64 m_now = 1000;

    static Toast mk(const QString &key, const QString &app, const QString &summary, const QString &urgency = u"normal"_s,
                    int expireMs = -1)
    {
        Toast t;
        t.key = key;
        t.source = u"fd"_s;
        t.app = app;
        t.appKey = app.toLower();
        t.summary = summary;
        t.urgency = urgency;
        t.expireMs = expireMs;
        return t;
    }
    struct Rig
    {
        ToastSettings settings;
        ToastModel model;
        Rig(const QString &path, qint64 *now) : settings(path, false), model(&settings)
        {
            model.setClock([now] { return *now; });
        }
    };
    QString fresh() { return m_dir.path() + u"/s%1.json"_s.arg(++m_n); }
    static QString rowKey(const ToastModel &m, int row) { return m.data(m.index(row), ToastModel::KeyRole).toString(); }

private Q_SLOTS:
    void init() { m_now = 1000; }

    void a_toast_shows_with_its_buttons()
    {
        Rig r(fresh(), &m_now);
        Toast t = mk(u"fd:1"_s, u"Mail"_s, u"New mail"_s);
        for (int i = 0; i < 5; ++i)
            t.actions << ToastAction{u"k%1"_s.arg(i), u"Action %1"_s.arg(i), QString()};
        QCOMPARE(r.model.add(t), Verdict::Show);
        QCOMPARE(r.model.rowCount(), 1);
        const QVariantList acts = r.model.data(r.model.index(0), ToastModel::ActionsRole).toList();
        QCOMPARE(acts.size(), ToastModel::kMaxButtons); // never more than three buttons
        QCOMPARE(acts[0].toMap()[u"key"_s].toString(), u"k0"_s);
        QSignalSpy act(&r.model, &ToastModel::actionRequested);
        r.model.invoke(u"fd:1"_s, u"k1"_s);
        QCOMPARE(act.size(), 1);
        QCOMPARE(act[0][1].toString(), u"k1"_s);
        r.model.invoke(u"fd:1"_s, u"not-offered"_s); // a key the toast never offered goes nowhere
        QCOMPARE(act.size(), 1);
    }

    void do_not_disturb_holds_back_all_but_critical()
    {
        Rig r(fresh(), &m_now);
        QVERIFY(r.settings.set(u"dnd"_s, true));
        QCOMPARE(r.model.add(mk(u"fd:1"_s, u"Mail"_s, u"quiet"_s)), Verdict::DoNotDisturb);
        QCOMPARE(r.model.rowCount(), 0);
        QCOMPARE(r.model.suppressedCount(), 1);
        QCOMPARE(r.model.add(mk(u"fd:2"_s, u"Power"_s, u"Battery 3%"_s, u"critical"_s)), Verdict::Show);
        QCOMPARE(r.model.rowCount(), 1);
    }

    void a_muted_app_never_pops_up()
    {
        Rig r(fresh(), &m_now);
        QVERIFY(r.settings.setMuted(u"slack"_s, true));
        QCOMPARE(r.model.add(mk(u"fd:1"_s, u"Slack"_s, u"ping"_s)), Verdict::Muted);
        QCOMPARE(r.model.add(mk(u"fd:2"_s, u"Slack"_s, u"urgent ping"_s, u"critical"_s)), Verdict::Muted);
        QCOMPARE(r.model.add(mk(u"fd:3"_s, u"Mail"_s, u"mail"_s)), Verdict::Show);
        QCOMPARE(r.model.rowCount(), 1);
        QCOMPARE(r.model.suppressedCount(), 2);
    }

    void at_most_max_visible_and_the_rest_wait()
    {
        Rig r(fresh(), &m_now);
        QVERIFY(r.settings.set(u"maxVisible"_s, 2));
        r.model.add(mk(u"fd:1"_s, u"A"_s, u"a"_s));
        r.model.add(mk(u"fd:2"_s, u"B"_s, u"b"_s));
        r.model.add(mk(u"fd:3"_s, u"C"_s, u"c"_s));
        QCOMPARE(r.model.rowCount(), 2);
        QCOMPARE(r.model.hiddenCount(), 1);
        QCOMPARE(rowKey(r.model, 0), u"fd:3"_s); // newest on top
        r.model.dismiss(u"fd:3"_s);
        QCOMPARE(r.model.rowCount(), 2);
        QCOMPARE(r.model.hiddenCount(), 0);
        QCOMPARE(rowKey(r.model, 1), u"fd:1"_s); // the waiting one comes forward
    }

    void toasts_of_one_app_stack_into_one_row()
    {
        Rig r(fresh(), &m_now);
        r.model.add(mk(u"fd:1"_s, u"Chat"_s, u"one"_s));
        r.model.add(mk(u"fd:2"_s, u"Mail"_s, u"mail"_s));
        r.model.add(mk(u"fd:3"_s, u"Chat"_s, u"two"_s));
        QCOMPARE(r.model.rowCount(), 2);
        QCOMPARE(rowKey(r.model, 0), u"fd:3"_s);
        QCOMPARE(r.model.data(r.model.index(0), ToastModel::StackCountRole).toInt(), 2);
        r.model.dismiss(u"fd:3"_s);
        QCOMPARE(r.model.rowCount(), 2);
        QCOMPARE(r.model.data(r.model.index(1), ToastModel::KeyRole).toString(), u"fd:1"_s); // the next of the app
        QCOMPARE(r.model.data(r.model.index(1), ToastModel::StackCountRole).toInt(), 1);
    }

    void a_toast_expires_after_the_timeout_and_says_so()
    {
        Rig r(fresh(), &m_now);
        QVERIFY(r.settings.set(u"timeout"_s, 5));
        QSignalSpy gone(&r.model, &ToastModel::dismissRequested);
        r.model.add(mk(u"fd:1"_s, u"A"_s, u"a"_s));
        m_now += 4900;
        r.model.tick(m_now);
        QCOMPARE(r.model.rowCount(), 1);
        m_now += 200;
        r.model.tick(m_now);
        QCOMPARE(r.model.rowCount(), 0);
        QCOMPARE(gone.size(), 1);
        QCOMPARE(gone[0][1].toInt(), 1); // expired
    }

    void the_pointer_stops_the_clock()
    {
        Rig r(fresh(), &m_now);
        QVERIFY(r.settings.set(u"timeout"_s, 5));
        r.model.add(mk(u"fd:1"_s, u"A"_s, u"a"_s));
        m_now += 4000;
        r.model.setHovered(u"fd:1"_s, true);
        m_now += 60000;
        r.model.tick(m_now);
        QCOMPARE(r.model.rowCount(), 1); // never while hovered
        r.model.setHovered(u"fd:1"_s, false);
        m_now += 900;
        r.model.tick(m_now);
        QCOMPARE(r.model.rowCount(), 1); // the rest of its time (at least 1.5 s) runs from here
        m_now += 1000;
        r.model.tick(m_now);
        QCOMPARE(r.model.rowCount(), 0);
    }

    void critical_and_never_expiring_toasts_stay()
    {
        Rig r(fresh(), &m_now);
        r.model.add(mk(u"fd:1"_s, u"Power"_s, u"Battery 3%"_s, u"critical"_s, 5000)); // critical ignores a timeout
        r.model.add(mk(u"fd:2"_s, u"Mail"_s, u"keep"_s, u"normal"_s, 0));            // 0: until handled
        m_now += 3600 * 1000;
        r.model.tick(m_now);
        QCOMPARE(r.model.rowCount(), 2);
    }

    void the_app_timeout_wins_when_it_gives_one()
    {
        Rig r(fresh(), &m_now);
        QVERIFY(r.settings.set(u"timeout"_s, 30));
        r.model.add(mk(u"fd:1"_s, u"A"_s, u"a"_s, u"normal"_s, 3000));
        m_now += 3100;
        r.model.tick(m_now);
        QCOMPARE(r.model.rowCount(), 0);
    }

    void a_replace_updates_in_place()
    {
        Rig r(fresh(), &m_now);
        r.model.add(mk(u"fd:1"_s, u"Dl"_s, u"10%"_s));
        r.model.add(mk(u"fd:2"_s, u"Mail"_s, u"mail"_s));
        r.model.add(mk(u"fd:1"_s, u"Dl"_s, u"90%"_s));
        QCOMPARE(r.model.keys().size(), 2);
        QCOMPARE(r.model.toast(u"fd:1"_s).summary, u"90%"_s);
        QCOMPARE(rowKey(r.model, 0), u"fd:2"_s); // a replace keeps its place
    }

    void answers_come_out_as_signals_and_the_toast_goes()
    {
        Rig r(fresh(), &m_now);
        QSignalSpy rep(&r.model, &ToastModel::replyRequested);
        QSignalSpy gone(&r.model, &ToastModel::dismissRequested);
        QSignalSpy act(&r.model, &ToastModel::actionRequested);
        Toast t = mk(u"fd:1"_s, u"Chat"_s, u"lunch?"_s);
        t.inlineReply = true;
        r.model.add(t);
        r.model.reply(u"fd:1"_s, u"   "_s); // blank replies are not sent
        QCOMPARE(rep.size(), 0);
        r.model.reply(u"fd:1"_s, u"yes"_s);
        QCOMPARE(rep.size(), 1);
        QCOMPARE(rep[0][1].toString(), u"yes"_s);
        Toast d = mk(u"fd:2"_s, u"Mail"_s, u"m"_s);
        d.hasDefault = true;
        r.model.add(d);
        r.model.activate(u"fd:2"_s);
        QCOMPARE(act.size(), 1);
        QCOMPARE(act[0][1].toString(), u"default"_s);
        r.model.add(mk(u"fd:3"_s, u"X"_s, u"x"_s));
        r.model.dismiss(u"fd:3"_s);
        QCOMPARE(gone.size(), 1);
        QCOMPARE(gone[0][1].toInt(), 2);
        QVERIFY(!r.model.contains(u"fd:3"_s));
        // a source removing a toast sends nothing back
        r.model.add(mk(u"fd:4"_s, u"X"_s, u"x"_s));
        r.model.remove(u"fd:4"_s);
        QCOMPARE(gone.size(), 1);
    }

    // When the controller refuses an answer that carried a note, the question shows again with the note still
    // in its field: the person's text must not be thrown away.
    void a_refused_answer_keeps_the_note_in_the_field()
    {
        Rig r(fresh(), &m_now);
        Toast t = mk(u"fd:7"_s, u"Decisions"_s, u"Decision needed"_s);
        t.actions << ToastAction{u"approve"_s, u"Approve"_s} << ToastAction{u"deny"_s, u"Deny"_s};
        t.hasDefault = true;
        t.inlineReply = true;
        t.awaitsAnswer = true;
        r.model.add(t);
        r.model.setReplyOpen(u"fd:7"_s, true);
        r.model.setDraft(u"fd:7"_s, QString(u"the summary of the three papers"));
        r.model.reply(u"fd:7"_s, QString(u"the summary of the three papers"));
        // the answer is refused: notifyd shows the question again with the same key
        r.model.add(t);
        QVERIFY(r.model.contains(u"fd:7"_s));
        QCOMPARE(r.model.draft(u"fd:7"_s), QString(u"the summary of the three papers"));
        QVERIFY(r.model.replyOpen(u"fd:7"_s));
    }

    void an_answered_toast_takes_no_second_answer_until_it_is_shown_again()
    {
        Rig r(fresh(), &m_now);
        QSignalSpy act(&r.model, &ToastModel::actionRequested);
        QSignalSpy rep(&r.model, &ToastModel::replyRequested);
        const int busyRole = r.model.roleNames().key("busy", -1);
        Toast t = mk(u"fd:1073741825"_s, u"Decisions"_s, u"Decision needed"_s);
        t.actions << ToastAction{u"approve"_s, u"Approve"_s, u"primary"_s} << ToastAction{u"deny"_s, u"Deny"_s, u"danger"_s};
        t.hasDefault = true;
        t.inlineReply = true;
        t.awaitsAnswer = true;
        t.expireMs = 3000;
        r.model.add(t);
        QVERIFY(!r.model.data(r.model.index(0), busyRole).toBool());
        QSignalSpy gone(&r.model, &ToastModel::dismissRequested);
        QSignalSpy changed(&r.model, &ToastModel::dataChanged);
        r.model.invoke(t.key, u"approve"_s);
        QVERIFY(r.model.data(r.model.index(0), busyRole).toBool()); // the buttons go quiet while it is sent
        QVERIFY(!changed.isEmpty());
        r.model.invoke(t.key, u"deny"_s);                              // a second click sends nothing
        r.model.activate(t.key);
        r.model.reply(t.key, u"hm"_s);
        QCOMPARE(act.size(), 1);
        QCOMPARE(rep.size(), 0);
        m_now += 60000;                                                // its clock stopped: it waits for the answer
        r.model.tick(m_now);
        QCOMPARE(gone.size(), 0);
        QVERIFY(r.model.contains(t.key));
        r.model.add(t);                                                // shown again (the answer was refused)
        QVERIFY(!r.model.data(r.model.index(0), busyRole).toBool());
        r.model.invoke(t.key, u"deny"_s);
        QCOMPARE(act.size(), 2);
    }

    void an_apps_resident_toast_stays_answerable()
    {
        Rig r(fresh(), &m_now);
        QSignalSpy act(&r.model, &ToastModel::actionRequested);
        Toast t = mk(u"fd:7"_s, u"Player"_s, u"Now playing"_s);
        t.actions << ToastAction{u"next"_s, u"Next"_s, QString()};
        r.model.add(t);                                                // notifyd keeps a resident one: no Hide comes
        r.model.invoke(t.key, u"next"_s);
        r.model.invoke(t.key, u"next"_s);
        QCOMPARE(act.size(), 2);
        QVERIFY(!r.model.data(r.model.index(0), r.model.roleNames().key("busy", -1)).toBool());
    }

    void a_controller_item_says_where_it_is_from_and_keeps_its_button_styles()
    {
        const Toast t = toastFromPresenter(QJsonObject{{u"id"_s, 1073741825}, {u"app"_s, u"Decisions"_s},
            {u"location"_s, u"taOS controller"_s},
            {u"actions"_s, QJsonArray{QJsonObject{{u"key"_s, u"approve"_s}, {u"label"_s, u"Approve"_s}, {u"style"_s, u"primary"_s}},
                                      QJsonObject{{u"key"_s, u"deny"_s}, {u"label"_s, u"Deny"_s}, {u"style"_s, u"danger"_s}},
                                      QJsonObject{{u"key"_s, u"x"_s}, {u"label"_s, u"X"_s}, {u"style"_s, u"rainbow"_s}}}}});
        QCOMPARE(t.location, u"taOS controller"_s);
        QVERIFY(!t.awaitsAnswer);
        QVERIFY(toastFromPresenter(QJsonObject{{u"id"_s, 4}, {u"awaits_answer"_s, true}}).awaitsAnswer);
        QCOMPARE(t.actions.size(), 3);
        QCOMPARE(t.actions[0].style, u"primary"_s);
        QCOMPARE(t.actions[1].style, u"danger"_s);
        QCOMPARE(t.actions[2].style, QString()); // only the two styles there are
        QCOMPARE(toastFromPresenter(QJsonObject{{u"id"_s, 3}}).location, u"This computer"_s);
    }

    void settings_changes_apply_to_the_toasts_already_there()
    {
        Rig r(fresh(), &m_now);
        r.model.add(mk(u"fd:1"_s, u"A"_s, u"a"_s));
        r.model.add(mk(u"fd:2"_s, u"B"_s, u"b"_s));
        r.model.add(mk(u"fd:3"_s, u"C"_s, u"c"_s));
        QVERIFY(r.settings.set(u"maxVisible"_s, 1));
        QCOMPARE(r.model.rowCount(), 1);
        QCOMPARE(r.model.hiddenCount(), 2);
    }

    void a_new_app_is_remembered_for_settings()
    {
        Rig r(fresh(), &m_now);
        QSignalSpy seen(&r.model, &ToastModel::appSeen);
        r.model.add(mk(u"fd:1"_s, u"Mail"_s, u"a"_s));
        QCOMPARE(seen.size(), 1);
        QCOMPARE(seen[0][0].toString(), u"mail"_s);
        QCOMPARE(seen[0][1].toString(), u"Mail"_s);
    }

    // A toast whose reply field is open keeps its card on screen, and its group keeps that card as the head, so a
    // new toast of the same app cannot replace the one a person is typing into and the text is not lost.
    void a_draft_survives_a_new_toast_of_the_same_app()
    {
        Rig r(fresh(), &m_now);
        Toast a = mk(u"fd:1"_s, u"Chat"_s, u"Ana: lunch?"_s);
        a.inlineReply = true;
        r.model.add(a);
        r.model.setDraft(u"fd:1"_s, u"1pm works"_s);
        QCOMPARE(r.model.draft(u"fd:1"_s), u"1pm works"_s);
        Toast b = mk(u"fd:2"_s, u"Chat"_s, u"Ana: later?"_s);
        b.inlineReply = true;
        r.model.add(b);
        // the draft is still held for the toast it was typed into
        QCOMPARE(r.model.draft(u"fd:1"_s), u"1pm works"_s);
        // and the grouping keeps that toast as the head of its app, so the field stays on screen
        QCOMPARE(rowKey(r.model, 0), u"fd:1"_s);
        // sending the draft clears it
        r.model.reply(u"fd:1"_s, r.model.draft(u"fd:1"_s));
        QCOMPARE(r.model.draft(u"fd:1"_s), QString());
    }

    // An app with its reply field open stays visible when more apps arrive than fit: its group is placed first and
    // never pushed into the overflow line by newer toasts of other apps. Tested with maxVisible + 1 apps.
    void an_open_reply_stays_visible_when_more_apps_arrive()
    {
        Rig r(fresh(), &m_now);
        QVERIFY(r.settings.set(u"maxVisible"_s, 2));
        Toast a = mk(u"fd:1"_s, u"Chat"_s, u"Ana: lunch?"_s);
        a.inlineReply = true;
        r.model.add(a);
        r.model.setReplyOpen(u"fd:1"_s, true); // the field is open, nothing typed yet
        // three more apps arrive, one more than fit on screen (maxVisible is 2)
        r.model.add(mk(u"fd:2"_s, u"Mail"_s, u"m1"_s));
        r.model.add(mk(u"fd:3"_s, u"Dl"_s, u"d1"_s));
        r.model.add(mk(u"fd:4"_s, u"Cal"_s, u"c1"_s));
        QVERIFY2(r.model.contains(u"fd:1"_s), "the card with the open reply is still on screen");
        QVERIFY2(rowKey(r.model, 0) == u"fd:1"_s || rowKey(r.model, 1) == u"fd:1"_s,
                 "the open-reply card is one of the shown rows, not in the overflow");
        QCOMPARE(r.model.rowCount(), 2);
    }

    // A reply field that is open but still empty survives a new toast of the same app: the model keeps "reply is
    // open" on the toast, not only the typed text, so the card is not replaced by the newer one.
    void an_empty_open_reply_survives_a_new_toast_of_the_same_app()
    {
        Rig r(fresh(), &m_now);
        Toast a = mk(u"fd:1"_s, u"Chat"_s, u"Ana: lunch?"_s);
        a.inlineReply = true;
        r.model.add(a);
        r.model.setReplyOpen(u"fd:1"_s, true); // open, nothing typed
        QCOMPARE(r.model.draft(u"fd:1"_s), QString()); // empty, as yet
        Toast b = mk(u"fd:2"_s, u"Chat"_s, u"Ana: later?"_s);
        b.inlineReply = true;
        r.model.add(b);
        QVERIFY2(r.model.replyOpen(u"fd:1"_s), "the open field is still open on its toast");
        QCOMPARE(rowKey(r.model, 0), u"fd:1"_s); // that card still stands for the app
    }

    // reply() emits before it clears the draft, so a listener (the QML handler running in the row) can still read
    // the model as it was. Clearing first could take the row and the handler away mid-call.
    void reply_emits_before_it_clears_the_draft()
    {
        Rig r(fresh(), &m_now);
        Toast a = mk(u"fd:1"_s, u"Chat"_s, u"Ana: lunch?"_s);
        a.inlineReply = true;
        r.model.add(a);
        r.model.setDraft(u"fd:1"_s, u"1pm works"_s);
        QString draftAtEmit = u"<unset>"_s;
        bool sawRowAtEmit = false;
        connect(&r.model, &ToastModel::replyRequested, &r.model,
                [&](const QString &key, const QString &) {
                    draftAtEmit = r.model.draft(key);
                    sawRowAtEmit = r.model.contains(key);
                });
        r.model.reply(u"fd:1"_s, u"1pm works"_s);
        QCOMPARE(draftAtEmit, u"1pm works"_s); // still there when the signal went out
        QVERIFY(sawRowAtEmit);
        QCOMPARE(r.model.draft(u"fd:1"_s), QString()); // cleared afterwards
    }
};

QTEST_MAIN(TestToastModel)
#include "test_toastmodel.moc"

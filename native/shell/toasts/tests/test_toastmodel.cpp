// SPDX-License-Identifier: AGPL-3.0-or-later
// The toast model with a fake clock: Do Not Disturb, muted apps, how many at once, grouping per app, timeouts that
// stop under the pointer, critical toasts that stay, replacing in place, and what the person's answers emit.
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

    // Lead review of #4861 (2026-12-23), finding 4: a new toast from the same app replaced the toast a person
    // was typing a reply in and the text was lost. The draft lives on the model, keyed by the toast, and the
    // grouping keeps the replied-to toast as its app's head while the draft is there.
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
};

QTEST_MAIN(TestToastModel)
#include "test_toastmodel.moc"

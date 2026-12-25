// SPDX-License-Identifier: AGPL-3.0-or-later
#include "apphost.h"

#include <QQmlComponent>
#include <QQmlProperty>
#include <QQuickItem>
#include <QQuickWindow>
#include <QRegularExpression>
#include <QScopeGuard>
#include <QSignalSpy>
#include <QDateTime>
#include <QDebug>

using namespace Qt::StringLiterals;

namespace {
QQuickItem *byObjectName(QQuickItem *root, const QString &name)
{
    return findItem(root, [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *byObjectName(QQuickWindow *w, const QString &name)
{
    return byObjectName(w->contentItem(), name);
}
QQuickItem *buttonWithText(QQuickItem *root, const QString &text, bool enabledOnly = true)
{
    return findItem(root, [&](QQuickItem *i) {
        return i->property("text").toString() == text && i->metaObject()->indexOfSignal("clicked()") >= 0
            && (!enabledOnly || i->isEnabled()) && i->isVisible();
    });
}
QQuickItem *fieldNamed(QQuickItem *root, const QString &accessibleName)
{
    return findItem(root, [&](QQuickItem *i) { return i->property("accessibleName").toString() == accessibleName && i->property("text").isValid(); });
}
void click(QQuickItem *b) { QMetaObject::invokeMethod(b, "clicked"); }
QList<QQuickItem *> optionRows(QQuickItem *root)
{
    return findItems(root, [](QQuickItem *i) { return i->property("multi").isValid() && i->property("selected").isValid() && i->inherits("QQuickRectangle"); });
}
QQuickItem *cardOfType(QQuickWindow *w, const QString &type)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->property("noteBusy").isValid() && i->property("errorText").isValid() && i->property("type").toString() == type && i->isVisible();
    });
}
void choose(QQuickWindow *w, const QString &key)
{
    w->setProperty("selectedKey", key);
    QTest::qWait(50);
}
// Choose as a person would: marks the choice as deliberate so a narrow window
// keeps it open instead of falling back to the list.
void choosePerson(QQuickWindow *w, const QString &key)
{
    w->setProperty("selectedKey", key);
    w->setProperty("userSelected", true);
    QTest::qWait(50);
}
QJsonObject lastCallBody(FakeHost &h, const QString &path)
{
    const QJsonArray a = h.callsTo(path);
    return a.isEmpty() ? QJsonObject{{u"__none"_s, true}} : a.last().toObject().value(u"body"_s).toObject();
}
} // namespace

class TstDecisionsLook : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    void openApp(const QString &app)
    {
        m_fake->reseed();
        m_win = m_host->load(u"qrc:/my.taos.%1/Main.qml"_s.arg(app));
        QVERIFY(m_win);
    }

    int visibleDecisionCards(QQuickWindow *w)
    {
        return findItems(w->contentItem(), [](QQuickItem *i) {
            return i->isVisible() && i->objectName().startsWith(u"decision-"_s);
        }).size();
    }

    // Open the app as a phone window (390 x 844 with TAOS_PHONE_CHROME). The
    // caller sets TAOS_PHONE_CHROME and restores it when the guard leaves scope.
    void openPhone()
    {
        openApp(u"decisions"_s);
        m_win->resize(390, 844);
    }

    bool allLoaded() const
    {
        return m_win->property("pendingLoaded").toBool()
            && m_win->property("accessLoaded").toBool() && m_win->property("scopeLoaded").toBool();
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake controller did not start");
        m_fake->reseed();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.test"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        m_host->unload();
        delete m_host;
        delete m_fake;
    }
    void cleanup() { m_host->unload(); m_win = nullptr; }

    void nothing_is_chosen_and_send_is_off_at_first()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-1"_s);
        QQuickItem *single = nullptr;
        QVERIFY(waitFor([&] { return (single = cardOfType(m_win, u"single_select"_s)) != nullptr; }));
        QCOMPARE(single->property("selectedSingle").toString(), QString());
        QCOMPARE(single->property("canSubmit").toBool(), false);
        QQuickItem *send = byObjectName(single, u"sendAnswer"_s);
        QVERIFY(send);
        QVERIFY(send->isVisible());
        QVERIFY(!send->isEnabled());
        QCOMPARE(send->property("text").toString(), u"Send answer"_s);

        // one question is on screen: open the multi-select before reading it
        choose(m_win, u"decision:d-2"_s);
        QQuickItem *multi = nullptr;
        QVERIFY(waitFor([&] { return (multi = cardOfType(m_win, u"multi_select"_s)) != nullptr; }));
        QCOMPARE(multi->property("picked").toList().size(), 0);
        QVERIFY(!byObjectName(multi, u"sendAnswer"_s)->isEnabled());
    }

    void choosing_does_not_move_anything()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-1"_s);
        QQuickItem *single = nullptr;
        QVERIFY(waitFor([&] { return (single = cardOfType(m_win, u"single_select"_s)) != nullptr; }));
        QQuickItem *send = byObjectName(single, u"sendAnswer"_s);
        QVERIFY(send);
        const qreal yBefore = send->mapToItem(m_win->contentItem(), 0, 0).y();
        const qreal hBefore = single->height();
        // pick an option
        const auto opts = optionRows(single);
        QVERIFY(opts.size() >= 2);
        QVERIFY(QMetaObject::invokeMethod(opts.first(), "toggled"));
        QTRY_VERIFY(send->isEnabled());
        const qreal yAfter = send->mapToItem(m_win->contentItem(), 0, 0).y();
        QCOMPARE(yAfter, yBefore);
        QCOMPARE(single->height(), hBefore);
    }

    void square_marks_for_several_round_for_one()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-1"_s);
        QQuickItem *single = nullptr;
        QVERIFY(waitFor([&] { return (single = cardOfType(m_win, u"single_select"_s)) != nullptr; }));
        const auto sOpts = optionRows(single);
        QVERIFY(!sOpts.isEmpty());
        auto markOf = [](QQuickItem *row) -> QQuickItem * {
            // the mark is the first Rectangle child of the RowLayout's content row; easier: find by radius/size 24
            return findItem(row, [](QQuickItem *i) {
                return qFuzzyCompare(i->width() + 1, 25.0) && qFuzzyCompare(i->height() + 1, 25.0) && i->property("radius").isValid();
            });
        };
        QQuickItem *sMark = markOf(sOpts.first());
        QVERIFY2(sMark, "single mark not found");
        QCOMPARE(sMark->property("radius").toInt(), 12);
        // the other question is not on screen until it is chosen
        choose(m_win, u"decision:d-2"_s);
        QQuickItem *multi = nullptr;
        QVERIFY(waitFor([&] { return (multi = cardOfType(m_win, u"multi_select"_s)) != nullptr; }));
        const auto mOpts = optionRows(multi);
        QVERIFY(!mOpts.isEmpty());
        QQuickItem *mMark = markOf(mOpts.first());
        QVERIFY2(mMark, "multi mark not found");
        QCOMPARE(mMark->property("radius").toInt(), 7);
    }

    void one_note_field_and_its_text_goes_with_the_answer_for_all_four_kinds()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-1"_s);
        QVERIFY(waitFor([&] { return cardOfType(m_win, u"single_select"_s) != nullptr; }));
        // single_select
        {
            QQuickItem *card = cardOfType(m_win, u"single_select"_s);
            QVERIFY(card);
            QQuickItem *add = byObjectName(card, u"addNote"_s);
            QVERIFY(add);
            click(add);
            QQuickItem *note = byObjectName(card, u"noteField"_s);
            QVERIFY(note);
            note->setProperty("text", u"note-s"_s);
            card->setProperty("selectedSingle", u"pg"_s);
            click(byObjectName(card, u"sendAnswer"_s));
            QVERIFY(waitFor([&] { return !m_fake->callsTo(u"/api/decisions/d-1/answer"_s).isEmpty(); }));
            QCOMPARE(lastCallBody(*m_fake, u"/api/decisions/d-1/answer"_s).value(u"note"_s).toString(), u"note-s"_s);
        }
        // multi_select
        choose(m_win, u"decision:d-2"_s);
        {
            QQuickItem *card = cardOfType(m_win, u"multi_select"_s);
            QVERIFY(card);
            click(byObjectName(card, u"addNote"_s));
            QQuickItem *note = byObjectName(card, u"noteField"_s);
            QVERIFY(note);
            note->setProperty("text", u"note-m"_s);
            card->setProperty("picked", QVariantList{u"eu"_s});
            click(byObjectName(card, u"sendAnswer"_s));
            QVERIFY(waitFor([&] { return !m_fake->callsTo(u"/api/decisions/d-2/answer"_s).isEmpty(); }));
            QCOMPARE(lastCallBody(*m_fake, u"/api/decisions/d-2/answer"_s).value(u"note"_s).toString(), u"note-m"_s);
        }
        // approve_deny
        choose(m_win, u"decision:d-3"_s);
        {
            QQuickItem *card = cardOfType(m_win, u"approve_deny"_s);
            QVERIFY(card);
            click(byObjectName(card, u"addNote"_s));
            QQuickItem *note = byObjectName(card, u"noteField"_s);
            QVERIFY(note);
            note->setProperty("text", u"note-a"_s);
            click(byObjectName(card, u"approveButton"_s));
            QVERIFY(waitFor([&] { return !m_fake->callsTo(u"/api/decisions/d-3/answer"_s).isEmpty(); }));
            QCOMPARE(lastCallBody(*m_fake, u"/api/decisions/d-3/answer"_s).value(u"note"_s).toString(), u"note-a"_s);
        }
        // free_text
        choose(m_win, u"decision:d-4"_s);
        {
            QQuickItem *card = cardOfType(m_win, u"free_text"_s);
            QVERIFY(card);
            click(byObjectName(card, u"addNote"_s));
            QQuickItem *note = byObjectName(card, u"noteField"_s);
            QVERIFY(note);
            note->setProperty("text", u"note-f"_s);
            QQuickItem *area = fieldNamed(card, u"Answer"_s);
            QVERIFY(area);
            area->setProperty("text", u"ok"_s);
            click(byObjectName(card, u"sendAnswer"_s));
            QVERIFY(waitFor([&] { return !m_fake->callsTo(u"/api/decisions/d-4/answer"_s).isEmpty(); }));
            QCOMPARE(lastCallBody(*m_fake, u"/api/decisions/d-4/answer"_s).value(u"note"_s).toString(), u"note-f"_s);
        }
    }

    void add_note_alone_does_not_answer()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-4"_s);
        QQuickItem *card = nullptr;
        QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr; }));
        click(byObjectName(card, u"addNote"_s));
        QQuickItem *note = byObjectName(card, u"noteField"_s);
        QVERIFY(note);
        note->setProperty("text", u"just a note"_s);
        click(buttonWithText(card, u"Add note"_s));
        QVERIFY(waitFor([&] { return !m_fake->callsTo(u"/api/decisions/d-4/note"_s).isEmpty(); }));
        QVERIFY(m_fake->callsTo(u"/api/decisions/d-4/answer"_s).isEmpty());
    }

    void closing_the_note_keeps_its_text()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-4"_s);
        QQuickItem *card = nullptr;
        QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr; }));
        click(byObjectName(card, u"addNote"_s));
        QQuickItem *note = byObjectName(card, u"noteField"_s);
        QVERIFY(note);
        note->setProperty("text", u"keep me"_s);
        click(byObjectName(card, u"addNote"_s));
        QVERIFY(!note->isVisible());
        // reopen
        click(byObjectName(card, u"addNote"_s));
        note = byObjectName(card, u"noteField"_s);
        QVERIFY(note);
        QCOMPARE(note->property("text").toString(), u"keep me"_s);
    }

    void what_approving_grants_is_still_shown()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-3"_s);
        QQuickItem *ad = nullptr;
        QVERIFY(waitFor([&] { return (ad = cardOfType(m_win, u"approve_deny"_s)) != nullptr; }));
        QVERIFY(ad->property("gate").isValid());
        // the gate detail block renders; look for "What approving grants" accessible name
        QQuickItem *gate = findItem(ad, [](QQuickItem *i) { return qmlContext(i) && QQmlProperty(i, u"Accessible.name"_s, qmlContext(i)).read().toString() == u"What approving grants"_s; });
        QVERIFY(gate);
        QVERIFY(gate->isVisible());
    }

    void approve_and_deny_by_name_with_the_keyboard()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-3"_s);
        QQuickItem *ad = nullptr;
        QVERIFY(waitFor([&] { return (ad = cardOfType(m_win, u"approve_deny"_s)) != nullptr; }));
        QQuickItem *approve = byObjectName(ad, u"approveButton"_s);
        QQuickItem *deny = byObjectName(ad, u"denyButton"_s);
        QVERIFY(approve);
        QVERIFY(deny);
        QCOMPARE(approve->property("accessibleName").toString(), u"Approve"_s);
        QCOMPARE(deny->property("accessibleName").toString(), u"Deny"_s);
        // keyboard activate deny on a fresh card state via focus+Return
        deny->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(deny->hasActiveFocus());
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([&] { return !m_fake->callsTo(u"/api/decisions/d-3/answer"_s).isEmpty(); }));
        QCOMPARE(lastCallBody(*m_fake, u"/api/decisions/d-3/answer"_s).value(u"value"_s).toString(), u"deny"_s);

        // keyboard activate approve on a fresh card
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-3"_s);
        ad = nullptr;
        QVERIFY(waitFor([&] { return (ad = cardOfType(m_win, u"approve_deny"_s)) != nullptr; }));
        approve = byObjectName(ad, u"approveButton"_s);
        QVERIFY(approve);
        approve->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(approve->hasActiveFocus());
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([&] { return m_fake->callsTo(u"/api/decisions/d-3/answer"_s).size() >= 1; }));
        QCOMPARE(lastCallBody(*m_fake, u"/api/decisions/d-3/answer"_s).value(u"value"_s).toString(), u"approve"_s);
    }

    // after an answer the focus goes to the next card by itself: it must not land on Approve
    void the_focus_never_lands_on_approve_by_itself()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-3"_s);
        QQuickItem *ad = nullptr;
        QVERIFY(waitFor([&] { return (ad = cardOfType(m_win, u"approve_deny"_s)) != nullptr; }));
        QVERIFY(QMetaObject::invokeMethod(ad, "focusFirst"));
        QQuickItem *add = byObjectName(ad, u"addNote"_s);
        QVERIFY(add);
        QVERIFY(add->hasActiveFocus());
        QTest::keyClick(m_win, Qt::Key_Return);
        QTest::qWait(300);
        QVERIFY(m_fake->callsTo(u"/api/decisions/d-3/answer"_s).isEmpty());
        QVERIFY(byObjectName(ad, u"noteField"_s)->hasActiveFocus());   // it opened the note, and the cursor is in it
    }

    void recommended_stands_beside_the_label()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-1"_s);
        QQuickItem *row = nullptr;
        QVERIFY(waitFor([&] { return (row = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->property("recommended").toBool() && i->property("rationale").isValid() && i->isVisible(); })) != nullptr; }));
        QTest::qWait(200);
        const auto text = [row](const QString &t) { return findItem(row, [&](QQuickItem *i) { return i->property("text").toString() == t; }); };
        QQuickItem *label = text(row->property("label").toString());
        QQuickItem *rec = text(u"Recommended"_s);
        QVERIFY(label && rec);
        // and the row can be seen as a row: not in the colour of the card it lies on
        QQuickItem *card = cardOfType(m_win, u"single_select"_s);
        QVERIFY(card && row->property("color").value<QColor>() != card->property("color").value<QColor>());
        const qreal gap = rec->mapToItem(row, 0, 0).x() - (label->mapToItem(row, 0, 0).x() + label->property("contentWidth").toReal());
        QVERIFY2(gap >= 0 && gap <= 12, qPrintable(QString::number(gap)));
    }

    void later_sends_nothing()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-1"_s);
        QVERIFY(waitFor([&] { return cardOfType(m_win, u"single_select"_s) != nullptr; }));
        // create a DecisionCard in isolation with closable true
        QQmlEngine *engine = qmlEngine(m_win);
        QVERIFY(engine);
        QQmlComponent comp(engine);
        comp.setData(R"QML(
import QtQuick
import Taos 1.0
import Taos.Apps 1.0
import "qrc:/my.taos.decisions"
DecisionCard {
    closable: true
    model: ({ id: "d-x", from_agent: "@agent-x", question: "Q?", type: "free_text", options: [], context: "", priority: "normal", status: "pending", answer: null, created_at: 0, answered_at: null, notes: [], metadata: {}, project_id: "" })
}
)QML", QUrl(u"qrc:/tst_decisions_inline.qml"_s));
        QVERIFY2(comp.errors().isEmpty(), qPrintable(comp.errorString()));
        QObject *obj = comp.create(engine->rootContext());
        QVERIFY(obj);
        QQuickItem *card = qobject_cast<QQuickItem *>(obj);
        QVERIFY(card);
        QQuickItem *later = byObjectName(card, u"laterButton"_s);
        QVERIFY(later);
        QVERIFY(later->isVisible());
        QSignalSpy closed(card, SIGNAL(closed()));
        click(later);
        QCOMPARE(closed.count(), 1);
        QVERIFY(m_fake->callsTo(u"/api/decisions/d-x/answer"_s).isEmpty());
        delete obj;
    }

    void the_question_wraps_at_390()
    {
        m_fake->reseed();
        const QString longQ = QString(200, QLatin1Char('Q'));
        m_fake->config({{u"seed"_s, true}, {u"requests"_s, false}});
        m_fake->config({{u"mutate_decision"_s, QJsonObject{{u"id"_s, u"d-1"_s}, {u"question"_s, longQ}}}});
        m_win = m_host->load(u"qrc:/my.taos.decisions/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(390, 844);
        choose(m_win, u"decision:d-1"_s);
        QQuickItem *card = nullptr;
        QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"single_select"_s)) != nullptr; }));
        QVERIFY(waitFor([&] { return card->width() > 0 && card->width() < 390; }));
        QTest::qWait(200);
        QQuickItem *qItem = findItem(card, [&](QQuickItem *i) {
            return i->property("text").toString() == longQ;
        });
        QVERIFY2(qItem, "question text item not found");
        QVERIFY(qItem->width() <= card->width());
        const auto all = findItems(card, [](QQuickItem *i) { return i->isVisible() && i->width() > 0; });
        for (QQuickItem *it : all)
            QVERIFY2(it->width() <= card->width() + 2, qPrintable(u"item wider than card: %1 w=%2 card=%3"_s.arg(it->objectName()).arg(it->width()).arg(card->width())));
    }

    void no_qml_warnings_on_the_page()
    {
        QTest::failOnWarning(QRegularExpression(u"qrc:/my\\.taos\\.decisions"_s));
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-1"_s);
        QVERIFY(waitFor([&] { return cardOfType(m_win, u"single_select"_s) != nullptr; }));
        QTest::qWait(200);
        // a request chosen
        choose(m_win, u"access:req-1"_s);
        QVERIFY(waitFor([&] { return buttonWithText(m_win->contentItem(), u"Allow"_s) != nullptr; }));
        QTest::qWait(200);
        // the earlier page
        m_win->setProperty("tab", 1);
        QVERIFY(waitFor([&] { return m_win->property("showEarlier").toBool(); }));
        QTest::qWait(200);
        // 390 wide (narrow)
        m_win->resize(390, 844);
        QVERIFY(waitFor([&] { return m_win->property("narrow").toBool(); }));
        QTest::qWait(200);
    }

    // the choice survives while the lists load: ensureSelection() must not jump to the first row
    void the_choice_survives_loading()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool()
            && m_win->property("accessLoaded").toBool() && m_win->property("scopeLoaded").toBool(); }));
        // Empty the question list, then pretend the three lists have not settled, and choose d-3
        // before the access list loads again. A partial load must not replace that key.
        for (const QString &id : {u"d-1"_s, u"d-2"_s, u"d-3"_s, u"d-4"_s})
            m_fake->config({{u"mutate_decision"_s, QJsonObject{{u"id"_s, id}, {u"status"_s, u"answered"_s}}}});
        QObject *pq = m_win->findChild<QObject *>(u"pendingQuery"_s);
        QObject *aq = m_win->findChild<QObject *>(u"accessQuery"_s);
        QVERIFY(pq && aq);
        QMetaObject::invokeMethod(pq, "refresh");
        QVERIFY(waitFor([&] { return m_win->property("pendingCount").toInt() == 0; }));
        QTest::qWait(50);
        m_win->setProperty("pendingLoaded", false);
        m_win->setProperty("accessLoaded", false);
        m_win->setProperty("scopeLoaded", false);
        m_win->setProperty("selectedKey", u"decision:d-3"_s);
        QMetaObject::invokeMethod(aq, "refresh");
        QVERIFY(waitFor([&] { return m_win->property("accessLoaded").toBool(); }));
        QTest::qWait(50);
        m_fake->config({{u"add_decision"_s, QJsonObject{{u"id"_s, u"d-3"_s}, {u"from_agent"_s, u"agent-gamma"_s},
            {u"question"_s, u"Run the migration?"_s}, {u"type"_s, u"approve_deny"_s}, {u"options"_s, QJsonArray{}},
            {u"context"_s, QJsonValue()}, {u"priority"_s, u"normal"_s}, {u"status"_s, u"pending"_s},
            {u"answer"_s, QJsonValue()}, {u"created_at"_s, 0}, {u"notes"_s, QJsonArray{}},
            {u"metadata"_s, QJsonObject{}}, {u"parent_decision_id"_s, QJsonValue()}}}});
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool()
            && m_win->property("accessLoaded").toBool() && m_win->property("scopeLoaded").toBool()
            && m_win->property("pendingCount").toInt() > 0; }));
        QCOMPARE(m_win->property("selectedKey").toString(), u"decision:d-3"_s);
        QQuickItem *card = nullptr;
        QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"approve_deny"_s)) != nullptr && card->isVisible(); }));
    }

    // one question leaves and another arrives in the same load: rev makes the list show the new one
    void one_goes_another_comes()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool()
            && m_win->property("accessLoaded").toBool() && m_win->property("scopeLoaded").toBool(); }));
        const auto decisionRows = [&] {
            return findItems(m_win->contentItem(), [](QQuickItem *i) {
                return i->isVisible() && i->objectName().startsWith(u"row_decision:"_s);
            }).size();
        };
        const int before = decisionRows();
        QVERIFY(before > 0);
        QVERIFY(byObjectName(m_win, u"row_decision:d-1"_s));
        m_fake->config({{u"mutate_decision"_s, QJsonObject{{u"id"_s, u"d-1"_s}, {u"status"_s, u"answered"_s}}}});
        m_fake->config({{u"add_decision"_s, QJsonObject{{u"id"_s, u"d-9"_s}, {u"from_agent"_s, u"agent-x"_s},
            {u"question"_s, u"Brand new?"_s}, {u"type"_s, u"free_text"_s}, {u"options"_s, QJsonArray{}},
            {u"context"_s, QJsonValue()}, {u"priority"_s, u"normal"_s}, {u"status"_s, u"pending"_s},
            {u"answer"_s, QJsonValue()}, {u"created_at"_s, 0}, {u"notes"_s, QJsonArray{}},
            {u"metadata"_s, QJsonObject{}}, {u"parent_decision_id"_s, QJsonValue()}}}});
        QObject *pq = m_win->findChild<QObject *>(u"pendingQuery"_s);
        QVERIFY(pq);
        QMetaObject::invokeMethod(pq, "refresh");
        QVERIFY(waitFor([&] { return byObjectName(m_win, u"row_decision:d-9"_s) != nullptr; }));
        QCOMPARE(decisionRows(), before);      // same number of rows
        QCOMPARE(byObjectName(m_win, u"row_decision:d-9"_s)->property("status").toString(), u"Brand new?"_s);
        QVERIFY(!byObjectName(m_win, u"row_decision:d-1"_s));
    }

    // Up and Down in the answer field move the cursor, not the choice
    void typing_up_and_down_stays_in_the_text_field()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-4"_s);
        QQuickItem *card = nullptr;
        QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr; }));
        QQuickItem *area = fieldNamed(card, u"Answer"_s);
        QVERIFY(area);
        area->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(waitFor([&] { return area->hasActiveFocus(); }));
        QTest::keyClick(m_win, Qt::Key_Up);
        QTest::keyClick(m_win, Qt::Key_Down);
        QCOMPARE(m_win->property("selectedKey").toString(), u"decision:d-4"_s);
        QVERIFY(area->hasActiveFocus());
    }

    // a second launch with --tab=pending leaves the earlier page instead of keeping it open
    void a_second_launch_with_tab_pending_leaves_the_earlier_page()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool(); }));
        m_win->setProperty("tab", 1);
        QVERIFY(waitFor([&] { return m_win->property("showEarlier").toBool(); }));
        g_currentContext->announceActivation({u"--tab=pending"_s});
        QCOMPARE(m_win->property("tab").toInt(), 0);
        QCOMPARE(m_win->property("showEarlier").toBool(), false);
    }

    // Up and Down in the list choose the neighbour and leave the focus on a row
    void up_and_down_in_the_list_keeps_the_focus_there()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool()
            && m_win->property("accessLoaded").toBool() && m_win->property("scopeLoaded").toBool(); }));
        QVERIFY(!m_win->property("narrow").toBool());
        QQuickItem *row = nullptr;
        QVERIFY(waitFor([&] { return (row = byObjectName(m_win, u"row_access:req-1"_s)) != nullptr && row->isVisible(); }));
        const QString first = m_win->property("selectedKey").toString();
        row->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(row->hasActiveFocus());
        QTest::keyClick(m_win, Qt::Key_Down);
        QVERIFY(m_win->property("selectedKey").toString() != first);
        QQuickItem *focused = m_win->activeFocusItem();
        QVERIFY(focused);
        QVERIFY(focused->objectName().startsWith(u"row_"_s));
    }

    // the waiting header is the pending count, not a badge dropped into the layout
    void the_waiting_header_carries_the_pending_count()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool()
            && m_win->property("accessLoaded").toBool() && m_win->property("scopeLoaded").toBool(); }));
        const int n = m_win->property("accessCount").toInt() + m_win->property("scopeCount").toInt()
            + m_win->property("pendingCount").toInt();
        QVERIFY(n > 0);
        QQuickItem *badge = nullptr;
        QVERIFY(waitFor([&] { return (badge = byObjectName(m_win, u"pendingBadge"_s)) != nullptr && badge->isVisible(); }));
        QCOMPARE(badge->property("title").toString(), u"Waiting for you"_s);
        QCOMPARE(badge->property("count").toInt(), n);
    }

    // each question starts at the top of the detail scroller
    void a_new_question_starts_at_the_top()
    {
        openApp(u"decisions"_s);
        choose(m_win, u"decision:d-1"_s);
        QQuickItem *flick = nullptr;
        QVERIFY(waitFor([&] { return (flick = byObjectName(m_win, u"detailFlick"_s)) != nullptr && flick->isVisible(); }));
        flick->setProperty("contentY", 120);
        QCOMPARE(flick->property("contentY").toReal(), 120);
        choose(m_win, u"decision:d-2"_s);
        QCOMPARE(flick->property("contentY").toReal(), 0);
    }

    // 36 beside the column, 20 on a phone, one property
    void the_side_gap_is_one_number()
    {
        openApp(u"decisions"_s);
        QCOMPARE(m_win->property("sideMargin").toInt(), 36);
        m_host->unload();
        m_win = nullptr;
        qputenv("TAOS_PHONE_CHROME", "1");
        const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
        openApp(u"decisions"_s);
        m_win->resize(390, 844);
        QVERIFY(waitFor([&] { return m_win->property("sideMargin").toInt() == 20; }));
    }

    // the earlier list does not cover the Segmented
    void earlier_segmented_has_room_under_it()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool(); }));
        m_win->setProperty("tab", 1);
        QQuickItem *seg = nullptr;
        QVERIFY(waitFor([&] { return (seg = byObjectName(m_win, u"earlierSegmented"_s)) != nullptr && seg->isVisible(); }));
        const qreal gap = QQmlProperty::read(seg->parentItem(), u"Layout.bottomMargin"_s, qmlContext(seg->parentItem())).toReal();
        QVERIFY(gap >= 8);
    }

    // answering an access request chooses the next waiting row, not only a decision
    void an_access_answer_chooses_the_next()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("accessLoaded").toBool() && m_win->property("accessCount").toInt() >= 2
            && m_win->property("scopeLoaded").toBool() && m_win->property("pendingLoaded").toBool(); }));
        choose(m_win, u"access:req-2"_s);
        QQuickItem *allow = nullptr;
        QVERIFY(waitFor([&] {
            allow = buttonWithText(m_win->contentItem(), u"Allow"_s);
            return allow && allow->isEnabled();
        }));
        click(allow);
        // req-2 stood second; the row now at that place is the scope request
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"scope:sreq-1"_s; }));
    }

    // 1. exactly one card is visible in pendingColumn; all 7 are loaded
    void one_question_at_a_time()
    {
        // default size: one question card is open, all seven loaded
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return allLoaded(); }));
        QCOMPARE(m_win->property("waitingCount").toInt(), 7);
        choosePerson(m_win, u"decision:d-1"_s);
        QVERIFY(waitFor([&] { return visibleDecisionCards(m_win) == 1; }));
        QCOMPARE(visibleDecisionCards(m_win), 1);
        // (n) 390 x 844 with the phone rule: choosing a row still shows exactly one card, all seven loaded
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qputenv("TAOS_PHONE_CHROME", "1");
            openPhone();
            QVERIFY(waitFor([&] { return m_win->property("narrow").toBool() && allLoaded(); }));
            QCOMPARE(m_win->property("waitingCount").toInt(), 7);
            choosePerson(m_win, u"decision:d-1"_s);
            QVERIFY(waitFor([&] { return visibleDecisionCards(m_win) == 1; }));
            QCOMPARE(visibleDecisionCards(m_win), 1);
        }
    }

    // 2. a half typed answer survives looking at another question
    void a_half_typed_answer_survives_looking_at_another()
    {
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qunsetenv("TAOS_PHONE_CHROME");
            openApp(u"decisions"_s);
            QVERIFY(waitFor([&] { return allLoaded(); }));
            choosePerson(m_win, u"decision:d-4"_s);
            QQuickItem *card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr && card->isVisible(); }));
            QQuickItem *area = fieldNamed(card, u"Answer"_s);
            QVERIFY(area);
            area->setProperty("text", u"half typed"_s);
            choosePerson(m_win, u"decision:d-1"_s);
            QVERIFY(waitFor([&] { return cardOfType(m_win, u"single_select"_s) != nullptr; }));
            choosePerson(m_win, u"decision:d-4"_s);
            card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr && card->isVisible(); }));
            area = fieldNamed(card, u"Answer"_s);
            QVERIFY(area);
            QCOMPARE(area->property("text").toString(), u"half typed"_s);
        }
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qputenv("TAOS_PHONE_CHROME", "1");
            openPhone();
            QVERIFY(waitFor([&] { return m_win->property("narrow").toBool() && allLoaded(); }));
            choosePerson(m_win, u"decision:d-4"_s);
            QQuickItem *card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr && card->isVisible(); }));
            QQuickItem *area = fieldNamed(card, u"Answer"_s);
            QVERIFY(area);
            area->setProperty("text", u"half typed"_s);
            choosePerson(m_win, u"decision:d-1"_s);
            QVERIFY(waitFor([&] { return cardOfType(m_win, u"single_select"_s) != nullptr; }));
            choosePerson(m_win, u"decision:d-4"_s);
            card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr && card->isVisible(); }));
            area = fieldNamed(card, u"Answer"_s);
            QVERIFY(area);
            QCOMPARE(area->property("text").toString(), u"half typed"_s);
        }
    }

    // 3. the head of "Waiting for you" says 7
    void the_count_has_requests_in_it()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return allLoaded(); }));
        QQuickItem *badge = nullptr;
        QVERIFY(waitFor([&] { return (badge = byObjectName(m_win, u"pendingBadge"_s)) != nullptr && badge->isVisible(); }));
        QCOMPARE(badge->property("title").toString(), u"Waiting for you"_s);
        QCOMPARE(badge->property("count").toInt(), 7);
    }

    // 4. a row opens its question with a click and with return
    void a_row_opens_its_question_with_a_click_and_with_return()
    {
        // default size: click opens, Return opens
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return allLoaded(); }));
        QQuickItem *row1 = byObjectName(m_win, u"row_decision:d-1"_s);
        QQuickItem *row2 = byObjectName(m_win, u"row_decision:d-2"_s);
        QVERIFY(row1 && row1->isVisible() && row2 && row2->isVisible());
        click(row2);
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-2"_s; }));
        row1->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(row1->hasActiveFocus());
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
        // (n) phone: the list is shown first, a click opens its question
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qputenv("TAOS_PHONE_CHROME", "1");
            openPhone();
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u""_s; }));
            QQuickItem *r = nullptr;
            QVERIFY(waitFor([&] { return (r = byObjectName(m_win, u"row_decision:d-1"_s)) != nullptr && r->isVisible(); }));
            click(r);
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
        }
    }

    // 5. the next one after an answer
    void the_next_one_after_an_answer()
    {
        auto answerD1 = [this]() {
            QQuickItem *card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"single_select"_s)) != nullptr && card->isVisible(); }));
            const auto opts = optionRows(card);
            QVERIFY(opts.size() >= 1);
            QVERIFY(QMetaObject::invokeMethod(opts.first(), "toggled"));
            QTRY_VERIFY(buttonWithText(card, u"Send answer"_s)->isEnabled());
            click(buttonWithText(card, u"Send answer"_s));
            QVERIFY(waitFor([&] { return !m_fake->callsTo(u"/api/decisions/d-1/answer"_s).isEmpty(); }));
        };
        // wide: the next row is chosen
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return allLoaded(); }));
        choosePerson(m_win, u"decision:d-1"_s);
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
        answerD1();
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-2"_s; }));
        // narrow, no phone: the list
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qunsetenv("TAOS_PHONE_CHROME");
            openApp(u"decisions"_s);
            m_win->resize(390, 844);
            QVERIFY(waitFor([&] { return m_win->property("narrow").toBool() && allLoaded(); }));
            choosePerson(m_win, u"decision:d-1"_s);
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
            answerD1();
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u""_s; }));
        }
        // narrow, phone: the next question
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qputenv("TAOS_PHONE_CHROME", "1");
            openPhone();
            QVERIFY(waitFor([&] { return m_win->property("narrow").toBool() && allLoaded(); }));
            choosePerson(m_win, u"decision:d-1"_s);
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
            answerD1();
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-2"_s; }));
        }
    }

    // 6. a reload keeps the choice
    void a_reload_keeps_the_choice()
    {
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qunsetenv("TAOS_PHONE_CHROME");
            openApp(u"decisions"_s);
            QVERIFY(waitFor([&] { return allLoaded(); }));
            choosePerson(m_win, u"decision:d-1"_s);
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
            QVERIFY(QMetaObject::invokeMethod(m_win, "refreshAll"));
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
            QQuickItem *card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"single_select"_s)) != nullptr && card->isVisible(); }));
        }
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qputenv("TAOS_PHONE_CHROME", "1");
            openPhone();
            QVERIFY(waitFor([&] { return m_win->property("narrow").toBool() && allLoaded(); }));
            choosePerson(m_win, u"decision:d-1"_s);
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
            QVERIFY(QMetaObject::invokeMethod(m_win, "refreshAll"));
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
            QQuickItem *card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"single_select"_s)) != nullptr && card->isVisible(); }));
        }
    }

    // 7. a launch for an item opens it: d-4, and one that arrives 2 seconds later
    void a_launch_for_an_item_opens_it()
    {
        // d-4 via --item
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qunsetenv("TAOS_PHONE_CHROME");
            openApp(u"decisions"_s);
            QVERIFY(waitFor([&] { return allLoaded(); }));
            g_currentContext->announceActivation({u"--item=d-4"_s});
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-4"_s; }));
            QQuickItem *card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr && card->isVisible(); }));
        }
        // (n) one that arrives 2 seconds later (add_decision of the stand-in server)
        {
            const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
            qputenv("TAOS_PHONE_CHROME", "1");
            openPhone();
            QVERIFY(waitFor([&] { return m_win->property("narrow").toBool() && allLoaded(); }));
            // the phone starts with the list: nothing chosen yet
            QCOMPARE(m_win->property("selectedKey").toString(), u""_s);
            // launch --item=d-8 before it exists; it arrives a moment later
            g_currentContext->announceActivation({u"--item=d-8"_s});
            m_fake->config({{u"add_decision"_s, QJsonObject{
                {u"id"_s, u"d-8"_s}, {u"from_agent"_s, u"agent-late"_s},
                {u"question"_s, u"Late arrival?"_s}, {u"type"_s, u"free_text"_s},
                {u"options"_s, QJsonArray{}}, {u"context"_s, QJsonValue()},
                {u"priority"_s, u"normal"_s}, {u"status"_s, u"pending"_s},
                {u"answer"_s, QJsonValue()}, {u"created_at"_s, QJsonValue(0.0)},
                {u"notes"_s, QJsonArray{}}, {u"metadata"_s, QJsonObject{}},
                {u"parent_decision_id"_s, QJsonValue()}
            } } });
            QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-8"_s; }));
            QQuickItem *card = nullptr;
            QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"free_text"_s)) != nullptr && card->isVisible(); }));
        }
    }

    // 8. the clock shows answered and withdrawn; tab argument still works for all three values
    void the_clock_shows_answered_and_withdrawn_tab_argument_still_works()
    {
        const qint64 now = QDateTime::currentSecsSinceEpoch();
        // d-5 answered four minutes ago; d-6 withdrawn two hours ago
        QJsonObject d5;
        d5[u"id"_s] = u"d-5"_s;
        d5[u"answered_at"_s] = QJsonValue((double)(now - 240));
        m_fake->config({{u"mutate_decision"_s, d5}});
        QJsonObject d6;
        d6[u"id"_s] = u"d-6"_s;
        d6[u"withdrawn_at"_s] = QJsonValue((double)(now - 7200));
        m_fake->config({{u"mutate_decision"_s, d6}});
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return allLoaded(); }));
        // --tab=archive: answered d-5, clock shortened ("N min", not "4m ago")
        g_currentContext->announceActivation({u"--tab=archive"_s});
        QVERIFY(waitFor([&] { return m_win->property("tab").toInt() == 1; }));
        QQuickItem *d5Row = nullptr;
        QVERIFY(waitFor([&] { return (d5Row = byObjectName(m_win, u"row_decision:d-5"_s)) != nullptr && d5Row->isVisible(); }));
        const QString t5 = d5Row->property("time").toString();
        QVERIFY(!t5.isEmpty());
        QVERIFY(!t5.endsWith(u" ago"_s));
        QVERIFY(t5.endsWith(u" min"_s) || t5.endsWith(u" h"_s) || t5 == u"just now"_s);
        // --tab=withdrawn: withdrawn d-6, clock shortened ("N h", not "2h ago")
        g_currentContext->announceActivation({u"--tab=withdrawn"_s});
        QVERIFY(waitFor([&] { return m_win->property("tab").toInt() == 2; }));
        QQuickItem *d6Row = nullptr;
        QVERIFY(waitFor([&] { return (d6Row = byObjectName(m_win, u"row_decision:d-6"_s)) != nullptr && d6Row->isVisible(); }));
        const QString t6 = d6Row->property("time").toString();
        QVERIFY(!t6.isEmpty() && !t6.endsWith(u" ago"_s));
        QVERIFY(t6.endsWith(u" h"_s) || t6.endsWith(u" min"_s));
        // --tab=pending: back to the waiting list
        g_currentContext->announceActivation({u"--tab=pending"_s});
        QCOMPARE(m_win->property("tab").toInt(), 0);
        QCOMPARE(m_win->property("showEarlier").toBool(), false);
    }

    // 9. searching by the question: upper and lower case alike; nothing found shows "Nothing found"; Escape brings all back
    void searching_by_the_question()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return allLoaded(); }));
        QQuickItem *search = byObjectName(m_win, u"sideSearch"_s);
        QVERIFY(search);
        search->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(search->hasActiveFocus());
        search->setProperty("text", u"DATABASE"_s);
        QVERIFY(waitFor([&] { return m_win->property("hasSearch").toBool(); }));
        QQuickItem *nothingFound = byObjectName(m_win, u"nothingFound"_s);
        QVERIFY(nothingFound);
        QVERIFY(!nothingFound->isVisible());
        QQuickItem *d1 = byObjectName(m_win, u"row_decision:d-1"_s);
        QVERIFY(d1 && d1->isVisible());
        // clear, then lower case matches alike
        search->setProperty("text", u""_s);
        QVERIFY(waitFor([&] { return !m_win->property("hasSearch").toBool(); }));
        search->setProperty("text", u"database"_s);
        QTest::qWait(50);
        QVERIFY(m_win->property("hasSearch").toBool());
        QVERIFY(d1->isVisible());
        QVERIFY(!nothingFound->isVisible());
        // clear, then nothing found
        search->setProperty("text", u""_s);
        QTest::qWait(50);
        search->setProperty("text", u"zzznope"_s);
        QTest::qWait(50);
        QVERIFY(waitFor([&] { return nothingFound->isVisible(); }));
        QVERIFY(!d1->isVisible());
        // Escape brings all back
        QTest::keyClick(m_win, Qt::Key_Escape);
        QTest::qWait(50);
        QVERIFY(!nothingFound->isVisible());
        QVERIFY(d1->isVisible());
        QCOMPARE(search->property("text").toString(), u""_s);
    }

    // 10. back and counter on a phone: "3 of 7" for the third row, back shows the list
    void back_and_counter_on_a_phone()
    {
        const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
        qputenv("TAOS_PHONE_CHROME", "1");
        openPhone();
        QVERIFY(waitFor([&] { return m_win->property("narrow").toBool() && m_win->property("waitingCount").toInt() == 7; }));
        QCOMPARE(m_win->property("selectedKey").toString(), u""_s);
        // the third waiting row: access req-1, access req-2, scope sreq-1
        choosePerson(m_win, u"scope:sreq-1"_s);
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"scope:sreq-1"_s; }));
        QQuickItem *counter = byObjectName(m_win, u"counter"_s);
        QVERIFY(counter && counter->isVisible());
        QCOMPARE(counter->property("text").toString(), u"3 of 7"_s);
        QQuickItem *back = byObjectName(m_win, u"backButton"_s);
        QVERIFY(back && back->isVisible());
        click(back);
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u""_s; }));
        QVERIFY(!counter->isVisible());
    }

    // 11. later goes back and the question is still there on a narrow window
    void later_goes_back_and_the_question_is_still_there()
    {
        const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
        qputenv("TAOS_PHONE_CHROME", "1");
        openPhone();
        QVERIFY(waitFor([&] { return m_win->property("narrow").toBool() && allLoaded(); }));
        QCOMPARE(m_win->property("selectedKey").toString(), u""_s);
        choosePerson(m_win, u"decision:d-1"_s);
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
        QQuickItem *card = nullptr;
        QVERIFY(waitFor([&] { return (card = cardOfType(m_win, u"single_select"_s)) != nullptr && card->isVisible(); }));
        QQuickItem *later = byObjectName(card, u"laterButton"_s);
        QVERIFY(later && later->isVisible());
        click(later);
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u""_s; }));
        // the question is still in the list: choosing it opens it again
        choosePerson(m_win, u"decision:d-1"_s);
        QVERIFY(waitFor([&] { return m_win->property("selectedKey").toString() == u"decision:d-1"_s; }));
        QVERIFY(waitFor([&] {
            return cardOfType(m_win, u"single_select"_s) != nullptr && cardOfType(m_win, u"single_select"_s)->isVisible();
        }));
    }

    // 12. arrows reach the last row with 40 questions: the last row is inside the visible part of the list
    void arrows_reach_the_last_row_with_40_questions()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return allLoaded(); }));
        for (int i = 0; i < 36; ++i) {
            m_fake->config({{u"add_decision"_s, QJsonObject{
                {u"id"_s, QString(u"d-10%1"_s).arg(i)}, {u"from_agent"_s, u"agent-x"_s},
                {u"question"_s, QString(u"Added question %1"_s).arg(i)}, {u"type"_s, u"free_text"_s},
                {u"options"_s, QJsonArray{}}, {u"context"_s, QJsonValue()},
                {u"priority"_s, u"normal"_s}, {u"status"_s, u"pending"_s},
                {u"answer"_s, QJsonValue()}, {u"created_at"_s, QJsonValue(0.0)},
                {u"notes"_s, QJsonArray{}}, {u"metadata"_s, QJsonObject{}},
                {u"parent_decision_id"_s, QJsonValue()}}}});
        }
        QVERIFY(waitFor([&] { return m_win->property("pendingCount").toInt() == 40; }));
        QVERIFY(m_win->property("waitingCount").toInt() >= 40);
        // walk from the first row down to the last
        QQuickItem *first = byObjectName(m_win, u"row_access:req-1"_s);
        QVERIFY(first && first->isVisible());
        first->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(first->hasActiveFocus());
        const int total = m_win->property("waitingCount").toInt();
        for (int i = 0; i < total - 1; ++i)
            QTest::keyClick(m_win, Qt::Key_Down);
        QTest::qWait(200);
        // the last row (d-4, last in pending model order) is inside the visible part
        QQuickItem *last = byObjectName(m_win, u"row_decision:d-4"_s);
        QVERIFY(last && last->isVisible());
        QQuickItem *flick = byObjectName(m_win, u"sideFlick"_s);
        QVERIFY(flick);
        const QPointF p = last->mapToItem(flick, 0, 0);
        const qreal contentY = flick->property("contentY").toReal();
        QVERIFY2(p.y() >= contentY - 1 && p.y() + last->height() <= contentY + flick->height() + 1,
                 qPrintable(QString(u"last row not in view: y=%1 contentY=%2 height=%3"_s)
                            .arg(p.y()).arg(contentY).arg(flick->height())));
    }

    // 13. try again after an error: after the error is cleared, one press brings the list
    void try_again_after_an_error()
    {
        openApp(u"decisions"_s);   // QML loads; the list fetches start (delayed below)
        // delay every /api fetch so it cannot land before we inject the failure
        m_fake->config({{u"delay_ms"_s, 3000}, {u"delay_path"_s, u"/api"_s}});
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/"_s}, {u"status"_s, 500},
            {u"message"_s, u"injected failure"_s}, {u"times"_s, 10}, {u"method"_s, u"GET"_s}}}});
        QObject *pq = m_win->findChild<QObject *>(u"pendingQuery"_s);
        QVERIFY(pq);
        QVERIFY(waitFor([&] { return pq->property("errorText").toString() != u""_s; }, 15000));
        QCOMPARE(m_win->property("waitingCount").toInt(), 0);
        QQuickItem *again = buttonWithText(m_win->contentItem(), u"Try again"_s);
        QVERIFY(again && again->isEnabled() && again->isVisible());
        // clear the failure and the delay: one press brings the list back
        m_fake->config({{u"delay_ms"_s, 0}});
        m_fake->config({{u"fail"_s, QJsonArray()}});
        click(again);
        QVERIFY(waitFor([&] { return m_win->property("waitingCount").toInt() == 7; }, 15000));
        QCOMPARE(m_win->property("waitingCount").toInt(), 7);
    }
};

QTEST_MAIN(TstDecisionsLook)
#include "tst_decisions_look.moc"

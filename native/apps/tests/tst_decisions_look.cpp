// SPDX-License-Identifier: AGPL-3.0-or-later
#include "apphost.h"

#include <QQmlComponent>
#include <QQmlProperty>
#include <QQuickItem>
#include <QQuickWindow>
#include <QRegularExpression>
#include <QScopeGuard>
#include <QSignalSpy>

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

    // tsk-5denph (1): 12 answered -> count says 12, newest 5 shown, "Show all (12)" opens full list
    void answered_section_counts_all_and_offers_show_all()
    {
        m_fake->reseed();
        QJsonArray extra;
        const double base = 1700000000.0;
        for (int i = 1; i <= 11; ++i) {
            extra.append(QJsonObject{
                {u"id"_s, u"ans-%1"_s.arg(i)},
                {u"from_agent"_s, u"agent-alpha"_s},
                {u"question"_s, u"Answered question %1"_s.arg(i)},
                {u"type"_s, u"free_text"_s},
                {u"options"_s, QJsonArray{}},
                {u"priority"_s, u"normal"_s},
                {u"status"_s, u"answered"_s},
                {u"created_at"_s, base + i * 10},
                {u"answered_at"_s, base + i * 10 + 5},
                {u"answer"_s, QJsonObject{{u"value"_s, u"ok"_s}, {u"answered_by"_s, u"alex"_s}, {u"answered_at"_s, base + i * 10 + 5}}},
                {u"notes"_s, QJsonArray{}},
                {u"metadata"_s, QJsonObject{}},
            });
        }
        m_fake->config({{u"add_decisions"_s, extra}});
        m_win = m_host->load(u"qrc:/my.taos.decisions/Main.qml"_s);
        QVERIFY(m_win);
        QQuickItem *hdr = nullptr;
        QVERIFY(waitFor([&] { return (hdr = byObjectName(m_win, u"answeredHeader"_s)) != nullptr && hdr->isVisible(); }));
        QCOMPARE(hdr->property("count").toInt(), 12);
        QQuickItem *showAll = byObjectName(m_win, u"showAllAnswered"_s);
        QVERIFY2(showAll && showAll->isVisible(), "Show all (12) row missing");
        QCOMPARE(showAll->property("text").toString(), u"Show all (12)"_s);
        click(showAll);
        QVERIFY(waitFor([&] { return m_win->property("tab").toInt() == 1; }));
        QQuickItem *list = byObjectName(m_win, u"answeredList"_s);
        QVERIFY(list && list->isVisible());
        QCOMPARE(list->property("count").toInt(), 12);
    }

    // tsk-5denph (2): search looks through all loaded answered and withdrawn decisions
    void search_finds_the_oldest_answered_and_withdrawn()
    {
        m_fake->reseed();
        QJsonArray extra;
        const double base = 1700000000.0;
        for (int i = 1; i <= 11; ++i) {
            extra.append(QJsonObject{
                {u"id"_s, u"ans-%1"_s.arg(i)},
                {u"from_agent"_s, u"agent-alpha"_s},
                {u"question"_s, i == 1 ? u"Very oldest needle question"_s : u"Recent answered %1"_s.arg(i)},
                {u"type"_s, u"free_text"_s},
                {u"options"_s, QJsonArray{}},
                {u"priority"_s, u"normal"_s},
                {u"status"_s, u"answered"_s},
                {u"created_at"_s, base + i * 10},
                {u"answered_at"_s, base + i * 10 + 5},
                {u"answer"_s, QJsonObject{{u"value"_s, u"ok"_s}, {u"answered_by"_s, u"alex"_s}, {u"answered_at"_s, base + i * 10 + 5}}},
                {u"notes"_s, QJsonArray{}},
                {u"metadata"_s, QJsonObject{}},
            });
        }
        m_fake->config({{u"add_decisions"_s, extra}});
        m_win = m_host->load(u"qrc:/my.taos.decisions/Main.qml"_s);
        QVERIFY(m_win);
        QQuickItem *side = nullptr;
        QVERIFY(waitFor([&] { return (side = byObjectName(m_win, u"decisionSide"_s)) != nullptr && m_win->property("pendingLoaded").toBool(); }));
        side->setProperty("query", u"oldest needle"_s);
        QVERIFY2(waitFor([&] {
            QQuickItem *r = byObjectName(m_win, u"row_answered:ans-1"_s);
            return r && r->isVisible();
        }), "search did not find the oldest answered decision");
        side->setProperty("query", u"Withdrawn question"_s);
        QVERIFY2(waitFor([&] {
            QQuickItem *r = byObjectName(m_win, u"row_withdrawn:d-6"_s);
            return r && r->isVisible();
        }), "search did not find the withdrawn decision");
    }

    // tsk-5denph (3): answered on another device appears in Answered at once via decision.answered SSE
    void answer_on_another_device_appears_in_answered_at_once()
    {
        openApp(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool(); }));
        QVERIFY(!byObjectName(m_win, u"row_answered:d-1"_s));
        m_fake->config({{u"answer_elsewhere"_s, QJsonObject{{u"id"_s, u"d-1"_s}, {u"value"_s, u"pg"_s}}}});
        QVERIFY2(waitFor([&] {
            QQuickItem *r = byObjectName(m_win, u"row_answered:d-1"_s);
            return r && r->isVisible();
        }, 5000), "decision answered on another device did not appear in Answered via SSE");
    }

    // tsk-5denph (4): more than 200 answered -> scrolling loads further pages so #201 is reached
    void more_than_200_answered_loads_further_pages_on_scroll()
    {
        m_fake->reseed();
        QJsonArray extra;
        const double base = 1700000000.0;
        for (int i = 1; i <= 200; ++i) {
            extra.append(QJsonObject{
                {u"id"_s, u"bulk-%1"_s.arg(i)},
                {u"from_agent"_s, u"agent-alpha"_s},
                {u"question"_s, i == 1 ? u"Oldest 201st decision"_s : u"Bulk answered %1"_s.arg(i)},
                {u"type"_s, u"free_text"_s},
                {u"options"_s, QJsonArray{}},
                {u"priority"_s, u"normal"_s},
                {u"status"_s, u"answered"_s},
                {u"created_at"_s, base + i * 10},
                {u"answered_at"_s, base + i * 10 + 5},
                {u"answer"_s, QJsonObject{{u"value"_s, u"ok"_s}, {u"answered_by"_s, u"alex"_s}, {u"answered_at"_s, base + i * 10 + 5}}},
                {u"notes"_s, QJsonArray{}},
                {u"metadata"_s, QJsonObject{}},
            });
        }
        m_fake->config({{u"add_decisions"_s, extra}});
        m_win = m_host->load(u"qrc:/my.taos.decisions/Main.qml"_s);
        QVERIFY(m_win);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool() && m_win->property("answeredHasMore").toBool(); }));
        // While more exist beyond 200, header, button and accessible names say "200+"
        QQuickItem *hdr = byObjectName(m_win, u"answeredHeader"_s);
        QQuickItem *showAll = byObjectName(m_win, u"showAllAnswered"_s);
        QVERIFY(hdr && showAll);
        QCOMPARE(hdr->property("displayedCount").toString(), u"200+"_s);
        QCOMPARE(QQmlProperty::read(hdr, u"Accessible.name"_s, qmlContext(hdr)).toString(), u"Answered, 200+"_s);
        QCOMPARE(showAll->property("text").toString(), u"Show all (200+)"_s);
        QCOMPARE(QQmlProperty::read(showAll, u"Accessible.name"_s, qmlContext(showAll)).toString(), u"Show all 200+ answered decisions"_s);
        m_win->setProperty("tab", 1);
        QQuickItem *list = nullptr;
        QVERIFY(waitFor([&] {
            list = byObjectName(m_win, u"answeredList"_s);
            return list && list->isVisible() && list->property("count").toInt() == 200
                && list->property("contentHeight").toReal() > list->height()
                && m_win->property("answeredHasMore").toBool();
        }));
        // Scroll to the bottom of answeredList -> triggers loading the next page past 200
        const qreal bottomY = list->property("contentHeight").toReal() - list->height();
        list->setProperty("contentY", bottomY);
        QVERIFY2(waitFor([&] { return list->property("count").toInt() == 201; }, 5000),
                 qPrintable(QStringLiteral("expected 201 answered after scroll, got %1").arg(list->property("count").toInt())));
        QVERIFY(!m_win->property("answeredHasMore").toBool());
        QCOMPARE(hdr->property("displayedCount").toString(), u"201"_s);
        QCOMPARE(showAll->property("text").toString(), u"Show all (201)"_s);
    }

    // tsk-5denph (5): 501 answered and 501 withdrawn stop cleanly at 500 with a plain note, never asking > 500
    void cap_at_500_shows_end_note_and_never_asks_above_500()
    {
        // The count changes before the longer list has its new height: on a busy machine one single scroll lands short
        // of the end, and nothing more is asked for. So scroll again at every look, as a person at the end would.
        const auto scrollUntil = [](QQuickItem *list, int wanted) {
            return waitFor([&] {
                if (list->property("count").toInt() >= wanted)
                    return true;
                list->setProperty("contentY", qMax(0.0, list->property("contentHeight").toReal() - list->height()));
                return false;
            }, 15000);
        };
        m_fake->reseed();
        QJsonArray extra;
        const double base = 1700000000.0;
        for (int i = 1; i <= 500; ++i) {
            extra.append(QJsonObject{
                {u"id"_s, u"cap-a-%1"_s.arg(i)},
                {u"from_agent"_s, u"agent-alpha"_s},
                {u"question"_s, u"Capped answered %1"_s.arg(i)},
                {u"type"_s, u"free_text"_s},
                {u"options"_s, QJsonArray{}},
                {u"priority"_s, u"normal"_s},
                {u"status"_s, u"answered"_s},
                {u"created_at"_s, base + i * 10},
                {u"answered_at"_s, base + i * 10 + 5},
                {u"answer"_s, QJsonObject{{u"value"_s, u"ok"_s}, {u"answered_by"_s, u"alex"_s}, {u"answered_at"_s, base + i * 10 + 5}}},
                {u"notes"_s, QJsonArray{}},
                {u"metadata"_s, QJsonObject{}},
            });
            extra.append(QJsonObject{
                {u"id"_s, u"cap-w-%1"_s.arg(i)},
                {u"from_agent"_s, u"agent-alpha"_s},
                {u"question"_s, u"Capped withdrawn %1"_s.arg(i)},
                {u"type"_s, u"free_text"_s},
                {u"options"_s, QJsonArray{}},
                {u"priority"_s, u"normal"_s},
                {u"status"_s, u"withdrawn"_s},
                {u"created_at"_s, base + i * 10},
                {u"withdrawn_at"_s, base + i * 10 + 5},
                {u"withdraw_reason"_s, u"superseded"_s},
                {u"notes"_s, QJsonArray{}},
                {u"metadata"_s, QJsonObject{}},
            });
        }
        m_fake->config({{u"add_decisions"_s, extra}});
        m_win = m_host->load(u"qrc:/my.taos.decisions/Main.qml"_s);
        QVERIFY(m_win);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool(); }));

        // Answered: 200 -> 400 -> 500, then plain end note and no Load more button
        m_win->setProperty("tab", 1);
        QQuickItem *aList = nullptr;
        QVERIFY(waitFor([&] {
            aList = byObjectName(m_win, u"answeredList"_s);
            return aList && aList->isVisible() && aList->property("count").toInt() == 200
                && aList->property("contentHeight").toReal() > aList->height()
                && m_win->property("answeredHasMore").toBool();
        }));
        QVERIFY(scrollUntil(aList, 400));
        QVERIFY(scrollUntil(aList, 500));
        QQuickItem *aNote = byObjectName(m_win, u"answeredCapNote"_s);
        QVERIFY2(aNote && aNote->isVisible(), "answeredCapNote missing at 500");
        QCOMPARE(aNote->property("text").toString(), u"Older decisions are not shown yet."_s);
        QQuickItem *aMore = byObjectName(m_win, u"loadMoreAnswered"_s);
        QVERIFY(!aMore || !aMore->isVisible());

        // Withdrawn: 200 -> 400 -> 500, then plain end note and no Load more button
        m_win->setProperty("tab", 2);
        QQuickItem *wList = nullptr;
        QVERIFY(waitFor([&] {
            wList = byObjectName(m_win, u"withdrawnList"_s);
            return wList && wList->isVisible() && wList->property("count").toInt() == 200
                && wList->property("contentHeight").toReal() > wList->height()
                && m_win->property("withdrawnHasMore").toBool();
        }, 5000));
        QVERIFY2(scrollUntil(wList, 400),
                 qPrintable(QStringLiteral("wList count=%1 limit=%2 hasMore=%3 ch=%4 h=%5 cy=%6")
                     .arg(wList->property("count").toInt())
                     .arg(m_win->property("withdrawnLimit").toInt())
                     .arg(m_win->property("withdrawnHasMore").toBool())
                     .arg(wList->property("contentHeight").toReal())
                     .arg(wList->height())
                     .arg(wList->property("contentY").toReal())));
        QVERIFY(scrollUntil(wList, 500));
        QQuickItem *wNote = byObjectName(m_win, u"withdrawnCapNote"_s);
        QVERIFY2(wNote && wNote->isVisible(), "withdrawnCapNote missing at 500");
        QCOMPARE(wNote->property("text").toString(), u"Older decisions are not shown yet."_s);
        QQuickItem *wMore = byObjectName(m_win, u"loadMoreWithdrawn"_s);
        QVERIFY(!wMore || !wMore->isVisible());

        // Verify the app never requested limit > 500
        const QJsonArray calls = m_fake->callsTo(u"/api/decisions"_s);
        QVERIFY(!calls.isEmpty());
        QSet<int> asked;
        for (const QJsonValue &v : calls) {
            const int lim = v.toObject().value(u"body"_s).toObject().value(u"limit"_s).toString().toInt();
            QVERIFY2(lim <= 500, qPrintable(QStringLiteral("requested limit %1 > 500").arg(lim)));
            asked.insert(lim);
        }
        QVERIFY2(asked.contains(400) && asked.contains(500), "the list did not grow in steps of 200 up to the cap");
    }
};

QTEST_MAIN(TstDecisionsLook)
#include "tst_decisions_look.moc"

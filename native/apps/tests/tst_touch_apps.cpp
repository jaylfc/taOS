// SPDX-License-Identifier: AGPL-3.0-or-later
// Notifications and Decisions: every pressable must have a 44 px touch reach in a phone window (touchwalk.h).
#include <QQmlContext>
#include <QPointingDevice>
#include <QQmlProperty>
#include <QHash>
#include <QAbstractItemModel>
#include <cmath>
#include <QScopeGuard>
#include <QRegularExpression>

#include "apphost.h"
#include "kitprobe.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstTouchApps : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    void open(const QString &app)
    {
        m_win = m_host->load(u"qrc:/my.taos.%1/Main.qml"_s.arg(app));
        QVERIFY(m_win);
        touch::toPhone(m_win);
    }
    /// The first visible control of a consent card that is spoken or labelled as `name`.
    QQuickItem *consent(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) {
            return i->isVisible() && i->property("accessibleName").isValid()
                   && (i->property("accessibleName").toString() == name || i->property("text").toString() == name);
        });
    }
    bool shows(const QString &name)
    {
        return waitFor([&] {
            return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); }) != nullptr;
        });
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake controller did not start");
        m_fake->reseed();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.test"_s);
        QVERIFY(m_host->waitSignedIn());
        open(u"notifications"_s);
        const QString error = touch::controls(qmlEngine(m_win));
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init() { m_fake->reseed(); }
    void cleanup()
    {
        m_host->unload();
        m_win = nullptr;
    }

    void notifications()
    {
        open(u"notifications"_s);
        QObject *feed = m_win->findChild<QObject *>(u"feed"_s);
        QVERIFY(feed);
        QVERIFY(waitFor([&] { return feed->property("totalCount").toInt() > 0; }));
        QVERIFY(shows(u"notificationList"_s));
        TOUCH_PAGE(m_win, "notifications", u"main"_s);
        // the second page: the filter menu, a sheet on a phone
        QQuickItem *button = nullptr;
        QVERIFY(waitFor([&] {
            button = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"filterButton"_s && i->isVisible(); });
            return button != nullptr;
        }));
        QMetaObject::invokeMethod(button, "clicked");
        QObject *menu = m_win->findChild<QObject *>(u"filterMenu"_s);
        QVERIFY(menu && waitFor([&] { return menu->property("opened").toBool(); }));
        TOUCH_SHEET_PAGE(m_win, "notifications", u"filter-menu"_s);
        // the third page: the history
        QMetaObject::invokeMethod(menu, "close");
        QVERIFY(waitFor([&] { return !menu->property("visible").toBool(); }));
        QQuickItem *clock = nullptr;
        QVERIFY(waitFor([&] {
            clock = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"earlierButton"_s && i->isVisible(); });
            return clock != nullptr;
        }));
        QMetaObject::invokeMethod(clock, "clicked");
        QVERIFY(waitFor([&] { return shows(u"historyList"_s); }));
        TOUCH_PAGE(m_win, "notifications", u"history"_s);
    }

    void decisions_data()
    {
        QTest::addColumn<int>("tab");
        QTest::addColumn<bool>("requests");
        QTest::newRow("pending") << 0 << true;
        QTest::newRow("questions") << 0 << false;
        QTest::newRow("archive") << 1 << true;
        QTest::newRow("withdrawn") << 2 << true;
        QTest::newRow("one question") << 0 << false;
    }
    void decisions()
    {
        QFETCH(int, tab);
        QFETCH(bool, requests);
        if (!requests)
            m_fake->config({{u"seed"_s, true}, {u"requests"_s, false}});
        open(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool() && m_win->property("pendingCount").toInt() > 0; }));
        const QString tag = QString::fromLatin1(QTest::currentDataTag());
        if (tag == u"one question"_s) {
            m_win->setProperty("selectedKey", u"decision:d-1"_s);
        } else {
            m_win->setProperty("tab", tab);
            if (tab == 0) m_win->setProperty("selectedKey", u""_s);
        }
        QTest::qWait(400);
        TOUCH_PAGE(m_win, "decisions", tag);
    }

    // the question cards answered as far as Send answer, which is off until then: the note field stands above it
    void decisions_answered()
    {
        m_fake->config({{u"seed"_s, true}, {u"requests"_s, false}});
        open(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool() && m_win->property("pendingCount").toInt() > 0; }));
        QTest::qWait(400);
        QList<QQuickItem *> answered;
        for (QQuickItem *option : findItems(m_win->contentItem(), [](QQuickItem *i) { return isType(i, "OptionRow") && i->isVisible(); })) {
            QQuickItem *card = option->parentItem();
            while (card && !card->property("canSubmit").isValid())
                card = card->parentItem();
            if (card && !answered.contains(card)) {
                answered << card;
                QVERIFY(QMetaObject::invokeMethod(option, "toggled"));
            }
        }
        QVERIFY(!answered.isEmpty());
        QTest::qWait(400);
        for (QQuickItem *card : std::as_const(answered))
            QVERIFY(card->property("canSubmit").toBool());
        TOUCH_PAGE(m_win, "decisions", u"questions-answered"_s);
    }

    // "Other" picked on every question card: its answer box is in view, and typed into, so Submit is on
    void decisions_other_answer()
    {
        m_fake->config({{u"seed"_s, true}, {u"requests"_s, false}});
        open(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool() && m_win->property("pendingCount").toInt() > 0; }));
        QTest::qWait(400);
        const auto others = findItems(m_win->contentItem(), [](QQuickItem *i) {
            return isType(i, "OptionRow") && i->isVisible() && i->property("label").toString() == u"Other"_s;
        });
        QVERIFY(!others.isEmpty());
        for (QQuickItem *other : others)
            QVERIFY(QMetaObject::invokeMethod(other, "toggled"));
        QTest::qWait(400);
        const auto boxes = findItems(m_win->contentItem(), [](QQuickItem *i) {
            return i->isVisible() && i->inherits("QQuickTextArea") && i->property("placeholderText").toString() == u"Type your answer..."_s;
        });
        QVERIFY2(!boxes.isEmpty(), "no Other answer box opened");
        for (QQuickItem *box : boxes)
            box->setProperty("text", u"Something else"_s);
        QTest::qWait(400);
        TOUCH_PAGE(m_win, "decisions", u"questions-other"_s);
    }

    // Off a phone (no TAOS_PHONE_CHROME) these two open narrower than 720 on the desktop, and look there as they
    // did before the touch fix: the reach is invisible, the room it needs is the phone's. The numbers are those of
    // the items before the fix; none depends on a font.
    void aNarrowDesktopWindowLooksAsItDid_data()
    {
        QTest::addColumn<QString>("app");
        QTest::addColumn<bool>("requests");
        QTest::newRow("notifications") << u"notifications"_s << true;
        QTest::newRow("decisions") << u"decisions"_s << true;
        QTest::newRow("decisions questions") << u"decisions"_s << false;
    }
    void aNarrowDesktopWindowLooksAsItDid()
    {
        QFETCH(QString, app);
        QFETCH(bool, requests);
        const auto restore = qScopeGuard([] { qputenv("TAOS_PHONE_CHROME", "1"); });
        qunsetenv("TAOS_PHONE_CHROME");
        if (!requests)
            m_fake->config({{u"seed"_s, true}, {u"requests"_s, false}});
        m_win = m_host->load(u"qrc:/my.taos.%1/Main.qml"_s.arg(app));
        QVERIFY(m_win);
        if (app == u"notifications"_s)
            m_win->resize(480, m_win->height());
        else
            QCOMPARE(m_win->width(), app == u"decisions"_s ? 1240 : 480);
        const auto all = [this](const std::function<bool(QQuickItem *)> &which) { return findItems(m_win->contentItem(), which); };
        const auto margin = [](QQuickItem *i) { return QQmlProperty::read(i, u"Layout.bottomMargin"_s, qmlContext(i)).toReal(); };
        const auto lead = [](QQuickItem *i) { return i->property("text").toString() == u"Make project lead"_s && i->isVisible(); };
        QStringList grew;
        const auto same = [&grew](const QString &what, qreal now, qreal before) {
            if (!qFuzzyCompare(now + 1, before + 1))
                grew << u"%1 %2 was %3"_s.arg(what).arg(now).arg(before);
        };

        if (app == u"notifications"_s) {
            QObject *feed = m_win->findChild<QObject *>(u"feed"_s);
            QVERIFY(feed && waitFor([&] { return feed->property("totalCount").toInt() > 0; }));
            QVERIFY(shows(u"notificationList"_s));
            QTest::qWait(300);
            const auto open = all([](QQuickItem *i) { return isType(i, "TaosButton") && i->property("text").toString() == u"Open"_s && i->isVisible(); });
            QVERIFY2(!open.isEmpty(), "no sign-in card");
            same(u"sign-in Open margin"_s, margin(open.first()), 0);
            const auto checks = all(lead);
            QVERIFY2(!checks.isEmpty(), "no access request card");
            same(u"lead check margin"_s, margin(checks.first()), 0);
        } else {
            QVERIFY(waitFor([&] { return m_win->property("pendingLoaded").toBool() && m_win->property("pendingCount").toInt() > 0; }));
            QTest::qWait(400);
            // the TabBar is gone: earlier decisions live in a Segmented
            m_win->setProperty("tab", 1);
            QTest::qWait(50);
            QQuickItem *seg = itemNamed(m_win->contentItem(), u"earlierSegmented"_s);
            QVERIFY(seg);
            int segButtons = 0;
            // Basic style AbstractButton is a QML type; its C++ class is further up the chain
            for (QQuickItem *btn : findItems(seg, [](QQuickItem *i) {
                    if (!i->isVisible())
                        return false;
                    for (const QMetaObject *m = i->metaObject(); m; m = m->superClass())
                        if (QByteArray(m->className()).startsWith("QQuickAbstractButton"))
                            return true;
                    return false;
                })) {
                same(u"segmented button height"_s, btn->height(), 28);
                segButtons++;
            }
            QCOMPARE(segButtons, 2);
            m_win->setProperty("tab", 0);
            if (requests) {
                // choose the first access request before measuring its card
                QObject *aq = m_win->findChild<QObject *>(u"accessQuery"_s);
                QVERIFY(aq);
                auto *am = aq->property("model").value<QAbstractItemModel *>();
                QVERIFY(am);
                QVERIFY(waitFor([&] { return am->rowCount() > 0; }));
                QHash<int, QByteArray> ar = am->roleNames();
                int idRole = -1;
                for (auto it = ar.cbegin(); it != ar.cend(); ++it)
                    if (it.value() == "id") { idRole = it.key(); break; }
                QVERIFY2(idRole >= 0, "access model has no id role");
                m_win->setProperty("selectedKey", u"access:%1"_s.arg(am->index(0, 0).data(idRole).toString()));
                QTest::qWait(400);
                const auto checks = all(lead);
                QVERIFY2(!checks.isEmpty(), "no access request card");
                same(u"lead check margin"_s, margin(checks.first()), 0);
            } else {
                // choose a question before measuring its options
                m_win->setProperty("selectedKey", u"decision:d-1"_s);
                QTest::qWait(400);
                const auto options = all([](QQuickItem *i) { return isType(i, "OptionRow") && i->isVisible(); });
                QVERIFY2(!options.isEmpty(), "no question with options");
                for (QQuickItem *o : options) {
                    qreal content = 0;
                    for (QQuickItem *c : o->childItems())
                        content = qMax(content, c->implicitHeight());
                    same(o->property("label").toString() + u" option height"_s, o->height(), content + 28);   // the new look: 14 px above and below
                }
            }
        }
        QVERIFY2(grew.isEmpty(), qPrintable(u"a narrow desktop window moved: "_s + grew.join(u"; "_s)));
    }

    void combo_list_open()
    {
        QTest::failOnWarning(QRegularExpression(u"Unable to assign"_s));
        open(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("accessCount").toInt() > 0; }));
        QTest::qWait(400);
        QQuickItem *combo = consent(u"Grant project access for"_s);
        QVERIFY(combo);
        QTRY_VERIFY(combo->isEnabled());
        auto *popup = combo->property("popup").value<QObject *>();
        QMetaObject::invokeMethod(popup, "open");
        QTest::qWait(500);
        // the open list names the projects: this is where a person chooses which one access is granted to
        auto *list = popup->property("contentItem").value<QQuickItem *>();
        QStringList rows;
        for (int i = 0; i < list->property("count").toInt(); ++i) {
            QQuickItem *row = nullptr;
            QMetaObject::invokeMethod(list, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, row), Q_ARG(int, i));
            if (row)
                rows << row->property("contentItem").value<QQuickItem *>()->property("text").toString();
        }
        QCOMPARE(rows, (QStringList{u"Select a project"_s, u"Alpha"_s, u"Beta"_s}));
        TOUCH_PAGE(m_win, "decisions", u"combo-open"_s);
        QMetaObject::invokeMethod(popup, "close");
    }

    // "Make project lead" grants rights: a finger on the bottom pixels of the control above must never tick it
    void a_touch_above_make_project_lead_does_not_tick_it_data()
    {
        QTest::addColumn<bool>("newName");
        QTest::addColumn<bool>("room");   // false: a compact window that is not a phone (no visible room, reach on)
        QTest::newRow("under the project list") << false << true;
        QTest::newRow("under the new project name") << true << true;
        QTest::newRow("under the project list, no phone room") << false << false;
        QTest::newRow("under the new project name, no phone room") << true << false;
    }
    void a_touch_above_make_project_lead_does_not_tick_it()
    {
        QFETCH(bool, newName);
        QFETCH(bool, room);
        if (!room)
            qunsetenv("TAOS_PHONE_CHROME");
        const auto restore = qScopeGuard([] { qputenv("TAOS_PHONE_CHROME", "1"); });
        const std::unique_ptr<QPointingDevice> finger(QTest::createTouchDevice());
        open(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("accessCount").toInt() > 0; }));
        QTest::qWait(400);
        QQuickItem *check = consent(u"Make project lead"_s);
        QVERIFY(check);
        QQuickItem *card = check->parentItem();
        while (card && !card->property("makeLead").isValid())
            card = card->parentItem();
        QVERIFY(card);
        if (newName) {
            card->setProperty("creating", true);
            QTest::qWait(400);
        }
        QQuickItem *above = consent(newName ? u"New project name"_s : u"Grant project access for"_s);
        QVERIFY(above);
        QTRY_VERIFY(above->isEnabled() && check->isEnabled());
        const auto tap = [&](const QPointF &p) {
            QTest::touchEvent(m_win, finger.get()).press(0, p.toPoint(), m_win);
            QTest::touchEvent(m_win, finger.get()).release(0, p.toPoint(), m_win);
            QTest::qWait(150);
        };
        const QRectF a = touch::sceneRect(above), c = touch::sceneRect(check);
        QVERIFY2(QRectF(0, 0, m_win->width(), m_win->height()).contains(c), "the check box is not on screen");
        QVERIFY2(!card->property("makeLead").toBool(), "ticked before any touch");
        QVERIFY2(room == (c.top() - a.bottom() > 7), qPrintable(u"the phone room setting did not take: gap %1"_s.arg(c.top() - a.bottom())));
        // every whole pixel of the last three rows of the control above, over the box and over its label
        for (const qreal x : {c.left() + 8, c.left() + 60})
            for (int up = 1; up <= 3; ++up) {
                tap(QPointF(x, std::floor(a.bottom()) - up));
                QVERIFY2(!card->property("makeLead").toBool(),
                         qPrintable(u"a touch %1 px above the bottom of the control above ticked it (control %2..%3, box %4..%5)"_s
                                        .arg(up).arg(a.top()).arg(a.bottom()).arg(c.top()).arg(c.bottom())));
                QTest::keyClick(m_win, Qt::Key_Escape);   // the list the touch opened
                QTest::qWait(150);
            }
        // and the two reaches share no point at all
        // (between whole half pixels: two reaches may meet on a line)
        for (qreal y = a.bottom() - 3.75; y < c.top() + 4; y += 0.5) {
            const QPointF p(c.left() + 8, y);
            QVERIFY2(!(above->contains(above->mapFromScene(p)) && check->contains(check->mapFromScene(p))),
                     qPrintable(u"both reaches hold y=%1 (control ends %2, box starts %3)"_s.arg(y).arg(a.bottom()).arg(c.top())));
        }
        tap(c.center());
        QVERIFY2(card->property("makeLead").toBool(), "control: a touch on the box itself does not tick it");
    }

    // Allow grants access and Deny refuses it: a finger on the bottom pixels of the control above must send neither
    void a_touch_above_the_decision_buttons_sends_nothing_data()
    {
        QTest::addColumn<QString>("over");   // what stands right above Allow and Deny
        QTest::addColumn<bool>("room");
        for (const bool room : {true, false})
            for (const char *over : {"Make project lead", "Grant project access for", "New project name", "Scopes to grant",
                                 "Scopes to grant, none ticked", "Scopes to grant, vocabulary unread"})
                QTest::addRow("under %s%s", over, room ? "" : ", no phone room") << QString::fromLatin1(over) << room;
    }
    void a_touch_above_the_decision_buttons_sends_nothing()
    {
        QFETCH(QString, over);
        QFETCH(bool, room);
        if (!room)
            qunsetenv("TAOS_PHONE_CHROME");
        const auto restore = qScopeGuard([] { qputenv("TAOS_PHONE_CHROME", "1"); });
        const std::unique_ptr<QPointingDevice> finger(QTest::createTouchDevice());
        open(u"decisions"_s);
        QVERIFY(waitFor([&] { return m_win->property("accessCount").toInt() > 0; }));
        QTest::qWait(400);
        // choose the request the test is about before looking for its card
        const bool ticks = over.startsWith(u"Scopes to grant"_s);   // a scope request with no project: its tick boxes
        QObject *aq = m_win->findChild<QObject *>(u"accessQuery"_s);
        QObject *sq = m_win->findChild<QObject *>(u"scopeQuery"_s);
        QVERIFY(aq && sq);
        auto *am = aq->property("model").value<QAbstractItemModel *>();
        auto *sm = sq->property("model").value<QAbstractItemModel *>();
        QVERIFY(am && sm);
        QVERIFY(waitFor([&] { return am->rowCount() > 0 && sm->rowCount() > 0; }));
        auto idRoleOf = [](QAbstractItemModel *m) -> int {
            QHash<int, QByteArray> rn = m->roleNames();
            for (auto it = rn.cbegin(); it != rn.cend(); ++it)
                if (it.value() == "id") return it.key();
            return -1;
        };
        int aid = idRoleOf(am), sid = idRoleOf(sm);
        QVERIFY2(aid >= 0 && sid >= 0, "request model has no id role");
        QString key = ticks ? u"scope:%1"_s.arg(sm->index(0, 0).data(sid).toString())
                            : u"access:%1"_s.arg(am->index(0, 0).data(aid).toString());
        m_win->setProperty("selectedKey", key);
        QTest::qWait(400);
        // With nothing ticked, or the vocabulary not read, the "Grants OS-wide" line is gone and the tick boxes stand
        // right above the buttons. Allow is off then, so only Deny can send.
        const bool none = over.endsWith(u"none ticked"_s), unread = over.endsWith(u"unread"_s);
        QQuickItem *card = ticks ? findItem(m_win->contentItem(), [](QQuickItem *i) {
                                       return i->property("makeLead").isValid() && i->property("selectable").toBool() && i->isVisible();
                                   })
                                 : consent(u"Make project lead"_s);
        while (card && !card->property("makeLead").isValid())
            card = card->parentItem();
        QVERIFY(card);
        const auto within = [&](const QString &name) {
            return findItem(card, [&](QQuickItem *i) {
                return i->isVisible() && i->property("accessibleName").isValid()
                       && (i->property("accessibleName").toString() == name || i->property("text").toString() == name);
            });
        };
        const QStringList asked = ticks ? QStringList{u"memory_read"_s, u"cluster_read"_s}
                                        : QStringList{u"files_write"_s, u"memory_read"_s};
        if (over != u"Make project lead"_s)   // a project scope that cannot lead: no check box under the rows
            card->setProperty("scopes", asked);
        card->setProperty("selectedProjectId", u"p1"_s);
        if (over == u"New project name"_s) {
            card->setProperty("creating", true);
            card->setProperty("newName", u"Second floor"_s);
        }
        QTest::qWait(500);
        QCOMPARE(within(u"Make project lead"_s) != nullptr, over == u"Make project lead"_s);
        QQuickItem *allow = within(u"Allow"_s), *deny = within(u"Deny"_s);
        if (none)
            card->setProperty("ticked", QStringList());
        if (unread)
            card->setProperty("projectScopes", QVariant::fromValue(nullptr));
        QTest::qWait(300);
        QCOMPARE(allow->isEnabled(), !none && !unread);
        QQuickItem *above = ticks ? within(u"Grant memory_read"_s) : within(over);
        QVERIFY(above && allow && deny);
        QList<QQuickItem *> boxes;
        if (ticks)
            boxes = {above, within(u"Grant cluster_read"_s)};
        QTRY_VERIFY(above->isEnabled() && deny->isEnabled());
        for (QQuickItem *p = card->parentItem(); p; p = p->parentItem()) {   // scroll the buttons into view
            const qreal past = touch::sceneRect(allow).bottom() + 40 - m_win->height();
            if (p->inherits("QQuickFlickable") && past > 0) {
                p->setProperty("contentY", p->property("contentY").toReal() + past);
                QTest::qWait(300);
                break;
            }
        }
        const auto sent = [&] {
            QStringList out;
            for (const QJsonValue &v : m_fake->calls()) {
                const QString path = v.toObject().value(u"path"_s).toString();
                if (path.endsWith(u"/approve"_s) || path.endsWith(u"/deny"_s) || path == u"/api/projects"_s)
                    out << path;
            }
            return out;
        };
        const auto tap = [&](const QPointF &p) {
            QTest::touchEvent(m_win, finger.get()).press(0, p.toPoint(), m_win);
            QTest::touchEvent(m_win, finger.get()).release(0, p.toPoint(), m_win);
            QTest::qWait(250);
        };
        QVERIFY2(QRectF(0, 0, m_win->width(), m_win->height()).contains(touch::sceneRect(allow)), "Allow is not on screen");
        QVERIFY2(sent().isEmpty(), "sent before any touch");
        const QList<QQuickItem *> live = none || unread ? QList<QQuickItem *>{deny} : QList<QQuickItem *>{allow, deny};
        for (QQuickItem *button : live) {
            const QString which = button->property("text").toString();
            const QRectF b = touch::sceneRect(button);
            if (ticks) {   // the tick box the button reaches furthest under
                qreal best = -1e9;
                for (QQuickItem *box : boxes) {
                    const QRectF r = touch::sceneRect(box);
                    const qreal shared = qMin(r.right(), b.right()) - qMax(r.left(), b.left());
                    if (shared > best) {
                        best = shared;
                        above = box;
                    }
                }
                QVERIFY2(best > 0, "no tick box stands above the button");
            }
            const QRectF a = touch::sceneRect(above);
            const qreal x = ticks ? (qMax(a.left(), b.left()) + qMin(a.right(), b.right())) / 2 : b.center().x();
            QVERIFY2(x >= a.left() && x <= a.right(), "the button is not under the control above");
            for (int up = 1; up <= 3; ++up) {
                const QRectF now = touch::sceneRect(above);   // a tap on a tick can move the card's rows
                tap(QPointF(x, std::floor(now.bottom()) - up));
                const QString got = u"a touch %1 px above the bottom of the control above, meant for %2: sent [%3], busy %4, denying %5; control %6..%7, button %8..%9"_s
                                        .arg(up).arg(which, sent().join(u' ')).arg(card->property("busy").toBool())
                                        .arg(card->property("denying").toBool()).arg(now.top()).arg(now.bottom())
                                        .arg(touch::sceneRect(button).top()).arg(touch::sceneRect(button).bottom());
                QVERIFY2(sent().isEmpty() && !card->property("busy").toBool() && !card->property("denying").toBool(), qPrintable(got));
                QTest::keyClick(m_win, Qt::Key_Escape);
                if (ticks)   // the touch ticked or unticked the box itself: put the ticks back
                    card->setProperty("ticked", none ? QStringList() : asked);
                QTest::qWait(250);
            }
            // on a phone the two reaches also share no point
            for (qreal y = a.bottom() - 3.75; room && y < b.top() + 4; y += 0.5) {
                const QPointF p(x, y);
                QVERIFY2(!(above->contains(above->mapFromScene(p)) && button->contains(button->mapFromScene(p))),
                         qPrintable(u"the reaches of the control above and of %1 both hold y=%2"_s.arg(which).arg(y)));
            }
        }
        tap(touch::sceneRect(live.first()).center());   // Deny may ask for a reason before it sends
        QTRY_VERIFY2(!sent().isEmpty() || card->property("denying").toBool(),
                     "control: a touch on the button itself does nothing");
    }

    // last: it ends the session
    void signed_out_data()
    {
        QTest::addColumn<QString>("app");
        QTest::newRow("notifications") << u"notifications"_s;
        QTest::newRow("decisions") << u"decisions"_s;
    }
    void signed_out()
    {
        QFETCH(QString, app);
        m_host->session().signOut();
        QVERIFY(waitFor([this] { return m_host->session().state() == Taos::Session::SignedOut; }));
        open(app);
        const touch::Result r = touch::walk(m_win, app, u"sign-in"_s);
        QVERIFY2(r.error.isEmpty() && r.phone.pressables > 0, qPrintable(u"sign-in page not walked "_s + r.error));
        QVERIFY2(r.phone.rows.isEmpty() && r.desktopBad.isEmpty(), qPrintable(u"%1 under reach"_s.arg(r.phone.rows.size())));
    }

    // after signed_out, the session is over
    void theSignInFormOfANarrowDesktopWindowIsAsItWas()
    {
        const auto restore = qScopeGuard([] { qputenv("TAOS_PHONE_CHROME", "1"); });
        qunsetenv("TAOS_PHONE_CHROME");
        m_win = m_host->load(u"qrc:/my.taos.notifications/Main.qml"_s);
        QVERIFY(m_win);
        QQuickItem *form = nullptr;
        QVERIFY(waitFor([&] {
            const auto fields = findItems(m_win->contentItem(), [](QQuickItem *i) {
                return i->property("placeholderText").toString() == u"Password"_s && i->isVisible();
            });
            form = fields.isEmpty() ? nullptr : fields.first()->parentItem();
            return form != nullptr;
        }));
        QCOMPARE(form->property("spacing").toReal(), 10.0);
    }
};

TOUCH_MAIN(TstTouchApps)
#include "tst_touch_apps.moc"

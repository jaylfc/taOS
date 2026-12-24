// SPDX-License-Identifier: AGPL-3.0-or-later
// Projects: every pressable must have a 44 px touch reach in a phone window (../../tests/touchwalk.h).
#include <QTemporaryDir>

#include "shellhelpers.h"
#include "touchwalk.h"

class TstProjectsTouch : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QTemporaryDir m_cache;

    QObject *engine() { return m_win->findChild<QObject *>(u"engine"_s); }
    QObject *named(const QString &name) { return m_win->findChild<QObject *>(name); }
    QQuickItem *phone() { return shown(m_win, u"phoneLayout"_s); }
    void open()
    {
        m_fake->post("/__fake/projects", {{u"seed"_s, true}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
        m_win = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
        QVERIFY(waitFor([this] {
            QObject *e = engine();
            return e && e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0 && phone();
        }, 15000));
        QTest::qWait(900);   // the layout's startup flags run 700 ms after the board is ready
    }
    QString firstReady()
    {
        QObject *m = engine()->property("readyModel").value<QObject *>();
        QString id;
        QMetaObject::invokeMethod(m, "idAt", Q_RETURN_ARG(QString, id), Q_ARG(int, 0));
        return id;
    }
    /// The names of the controls outside `sheet` (or the one named `only`) that a touch over their box presses.
    QStringList pressedBy(const QQuickItem *sheet, const QString &only)
    {
        static QPointingDevice *finger = QTest::createTouchDevice();
        QStringList hit;
        int tried = 0;
        QList<QQuickItem *> q{m_win->contentItem()};
        while (!q.isEmpty()) {
            QQuickItem *i = q.takeFirst();
            if (i == sheet || !i->isVisible())
                continue;
            q += i->childItems();
            if (!i->isEnabled() || !i->property("pressed").isValid() || (!only.isEmpty() && i->objectName() != only))
                continue;
            const QRectF r = touch::sceneRect(i) & QRectF(0, 0, m_win->width(), m_win->height());
            if (r.width() < 2 || r.height() < 2)
                continue;
            ++tried;
            bool pressed = false;
            for (int x = 1; x <= 5 && !pressed; ++x) {
                for (int y = 1; y <= 5 && !pressed; ++y) {
                    const QPoint at(qRound(r.left() + r.width() * x / 6), qRound(r.top() + r.height() * y / 6));
                    QTest::touchEvent(m_win, finger).press(0, at, m_win);
                    pressed = i->property("pressed").toBool();
                    QTest::touchEvent(m_win, finger).move(0, QPoint(-10, -10), m_win);
                    QTest::touchEvent(m_win, finger).release(0, QPoint(-10, -10), m_win);
                    QTest::qWait(10);
                }
            }
            if (pressed)
                hit << (i->objectName().isEmpty() ? touch::describeType(i) + u' ' + touch::whereDeclared(i) : i->objectName());
        }
        if (tried == 0)
            hit << u"(nothing to try)"_s;
        return hit;
    }
    void call(QObject *o, const char *method)
    {
        QVERIFY(o);
        QVERIFY(QMetaObject::invokeMethod(o, method));
        QTest::qWait(600);
    }
    void select(const QString &project)
    {
        QMetaObject::invokeMethod(engine(), "selectProject", Q_ARG(QString, project));
        QTest::qWait(1200);
    }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
        open();
        const QString error = touch::controls(qmlEngine(m_win));
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void cleanup() { m_host->unload(); }

    void board_data()
    {
        QTest::addColumn<int>("seg");
        QTest::newRow("ready") << 0;
        QTest::newRow("inprogress") << 1;
        QTest::newRow("done") << 2;
    }
    void board()
    {
        QFETCH(int, seg);
        open();
        phone()->setProperty("seg", seg);
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "projects", u"board-"_s + QString::fromLatin1(QTest::currentDataTag()));
    }
    void card()
    {
        open();
        QMetaObject::invokeMethod(engine(), "selectCard", Q_ARG(QString, firstReady()));
        QVERIFY(waitFor([this] { return shown(m_win, u"cardSheet"_s) != nullptr; }));
        QTest::qWait(900);
        TOUCH_SHEET_PAGE(m_win, "projects", u"card"_s);
    }
    // The card sheet covers the whole board: nothing under it may take a press. A real touch goes down on a grid of
    // points over each control outside the sheet, and leaves before it lifts, so nothing is clicked.
    void nothingUnderTheCardSheetTakesAPress()
    {
        open();
        QStringList before = pressedBy(nullptr, u"phoneMembersButton"_s);
        QCOMPARE(before, QStringList{u"phoneMembersButton"_s});   // the probe does see a press
        QMetaObject::invokeMethod(engine(), "selectCard", Q_ARG(QString, firstReady()));
        QQuickItem *sheet = nullptr;
        QVERIFY(waitFor([&] { sheet = shown(m_win, u"cardSheet"_s); return sheet != nullptr; }));
        QTest::qWait(900);
        const QStringList under = pressedBy(sheet, QString());
        QVERIFY2(under.isEmpty(), qPrintable(u"pressed through the card sheet: "_s + under.join(u", "_s)));
    }

    void card_edit()
    {
        open();
        QMetaObject::invokeMethod(engine(), "selectCard", Q_ARG(QString, firstReady()));
        QQuickItem *edit = nullptr;
        QVERIFY(waitFor([&] { edit = shown(m_win, u"editButton"_s); return edit != nullptr; }));
        QTest::qWait(600);
        QMetaObject::invokeMethod(edit, "clicked");
        QVERIFY(waitFor([this] { return shown(m_win, u"titleEdit"_s) != nullptr; }));
        TOUCH_SHEET_PAGE(m_win, "projects", u"card-edit"_s);
    }
    void popups_data()
    {
        QTest::addColumn<QString>("name");
        QTest::newRow("new-card") << u"newCardPopup"_s;
        QTest::newRow("filters") << u"filterSheet"_s;
        QTest::newRow("tray") << u"trayPanel"_s;
        QTest::newRow("project-list") << u"projectSheet"_s;
        QTest::newRow("members") << u"membersPanel"_s;
    }
    void popups()
    {
        QFETCH(QString, name);
        open();
        call(named(name), "open");
        TOUCH_PAGE(m_win, "projects", QString::fromLatin1(QTest::currentDataTag()));
    }
    // the labels field and the buttons under it keep their reaches apart, whatever the font
    void new_card_reaches_apart()
    {
        open();
        call(named(u"newCardPopup"_s), "open");
        QTest::qWait(600);
        const auto spoken = [&](const QString &name) {
            QQuickItem *found = nullptr;
            QList<QQuickItem *> q{m_win->contentItem()};
            while (!q.isEmpty() && !found) {
                QQuickItem *i = q.takeFirst();
                if (i->isVisible() && i->property("accessibleName").isValid()
                    && (i->property("accessibleName").toString() == name || i->property("text").toString() == name))
                    found = i;
                q << i->childItems();
            }
            return found;
        };
        QQuickItem *labels = spoken(u"Labels"_s), *cancel = spoken(u"Cancel"_s);
        QVERIFY(labels && cancel);
        const QRectF a = touch::sceneRect(labels), b = touch::sceneRect(cancel);
        const qreal x = b.center().x();
        QVERIFY2(x >= a.left() && x <= a.right(), "Cancel is not under the labels field");
        for (qreal y = a.bottom() - 3.75; y < b.top() + 4; y += 0.5) {
            const QPointF p(x, y);
            QVERIFY2(!(labels->contains(labels->mapFromScene(p)) && cancel->contains(cancel->mapFromScene(p))),
                     qPrintable(u"both reaches hold y=%1 (field ends %2, button starts %3)"_s.arg(y).arg(a.bottom()).arg(b.top())));
        }
    }
    // the name and count of a filter chip stand inside its round ends
    void filter_chips_hold_their_text()
    {
        open();
        call(named(u"filterSheet"_s), "open");
        QTest::qWait(600);
        const auto chips = [&] {
            QList<QQuickItem *> picks, q{m_win->contentItem()};
            while (!q.isEmpty()) {
                QQuickItem *i = q.takeFirst();
                if (i->isVisible() && i->property("note").isValid() && i->property("label").isValid() && i->property("on").isValid())
                    picks << i;
                q << i->childItems();
            }
            return picks;
        };
        QStringList bad;
        const auto check = [&](const QString &when) {
            const QList<QQuickItem *> picks = chips();
            QVERIFY(picks.size() > 5);
            for (QQuickItem *pick : picks) {
                auto *chip = pick->property("background").value<QQuickItem *>();
                auto *row = pick->property("contentItem").value<QQuickItem *>();
                const QRectF c = touch::sceneRect(chip);
                QRectF held;
                for (QQuickItem *part : row->childItems())
                    if (part->isVisible())
                        held |= touch::sceneRect(part);
                const qreal left = held.left() - c.left(), right = c.right() - held.right();
                if (left < 8 || right < 8 || qAbs(left - right) > 2)
                    bad << u"%1 %2: %3 px before the text, %4 after (chip %5, row %6 wants %7, parts %8)"_s
                               .arg(when, pick->property("label").toString()).arg(left).arg(right).arg(c.width())
                               .arg(row->width()).arg(row->implicitWidth()).arg(held.width());
            }
        };
        check(u"at first"_s);
        QMetaObject::invokeMethod(chips().constFirst(), "clicked");   // one with its tick, too
        QTest::qWait(500);
        check(u"after a choice"_s);
        QVERIFY2(bad.isEmpty(), qPrintable(u"%1 chips: "_s.arg(bad.size()) + bad.mid(0, 4).join(u"; "_s)));
    }
    void invite()
    {
        open();
        call(named(u"membersPanel"_s), "open");
        named(u"membersPanel"_s)->setProperty("view", u"invite"_s);
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "projects", u"invite"_s);
    }
    void card_menu()
    {
        open();
        QVERIFY(QMetaObject::invokeMethod(phone(), "openMenu", Q_ARG(QVariant, firstReady())));
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "projects", u"card-menu"_s);
    }
    void search()
    {
        open();
        QVERIFY(QMetaObject::invokeMethod(phone(), "showTab", Q_ARG(QVariant, u"search"_s)));
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "projects", u"search"_s);
    }
    void other_projects_data()
    {
        QTest::addColumn<QString>("project");
        QTest::newRow("my-work") << u"__mine__"_s;
        QTest::newRow("empty") << u"prj-empty"_s;
        QTest::newRow("forbidden") << u"prj-locked"_s;
    }
    void other_projects()
    {
        QFETCH(QString, project);
        open();
        select(project);
        TOUCH_PAGE(m_win, "projects", QString::fromLatin1(QTest::currentDataTag()));
    }
    void tabs()
    {
        open();
        QObject *registry = named(u"tabRegistry"_s);
        QVERIFY(registry);
        const QStringList ids = registry->property("ids").toStringList();
        for (const QString &id : kAll)
            if (!ids.contains(id))
                touch::notWalked(u"projects tab "_s + id, u"the tab is not ready, the app does not show it"_s);
        QStringList failed;
        for (const QString &id : ids) {
            if (id == u"board"_s)
                continue;
            QVERIFY(QMetaObject::invokeMethod(registry, "pick", Q_ARG(QVariant, id)));
            QTest::qWait(900);
            const QString error = touch::check(m_win, u"projects"_s, u"tab-"_s + id);
            if (!error.isEmpty())
                failed << id + u": "_s + error;
        }
        QVERIFY2(failed.isEmpty(), qPrintable(failed.join(u"; "_s)));
    }
    // Send and Add step are off until something is typed beside them
    void card_typed()
    {
        open();
        QMetaObject::invokeMethod(engine(), "selectCard", Q_ARG(QString, firstReady()));
        QVERIFY(waitFor([this] { return shown(m_win, u"cardSheet"_s) != nullptr; }));
        QTest::qWait(900);
        for (const QString &name : {u"commentField"_s, u"checklistField"_s}) {
            QQuickItem *field = shown(m_win, name);
            QVERIFY2(field, qPrintable(name));
            field->setProperty("text", u"hello"_s);
        }
        QTRY_VERIFY(shown(m_win, u"sendComment"_s) && shown(m_win, u"sendComment"_s)->isEnabled());
        TOUCH_SHEET_PAGE(m_win, "projects", u"card-typed"_s);
    }
    // the rows that lead to a parent card and to the cards under this one
    void card_links()
    {
        open();
        QObject *ready = engine()->property("readyModel").value<QObject *>();
        QStringList ids;
        for (int i = 0; i < 4; ++i) {
            QString id;
            QMetaObject::invokeMethod(ready, "idAt", Q_RETURN_ARG(QString, id), Q_ARG(int, i));
            QVERIFY(!id.isEmpty());
            ids << id;
        }
        const auto under = [this](const QString &child, const QString &parent) {
            m_fake->post("/__fake/projects", {{u"act"_s, u"update"_s}, {u"task_id"_s, child},
                                              {u"patch"_s, QJsonObject{{u"parent_task_id"_s, parent}}}});
        };
        under(ids[0], ids[3]);
        under(ids[1], ids[0]);
        under(ids[2], ids[0]);
        QTest::qWait(900);
        QMetaObject::invokeMethod(engine(), "selectCard", Q_ARG(QString, ids[0]));
        QVERIFY(waitFor([this] {
            return engine()->property("ancestry").toList().size() == 1 && engine()->property("children").toList().size() == 2;
        }));
        QTest::qWait(900);
        TOUCH_SHEET_PAGE(m_win, "projects", u"card-links"_s);
    }
    // Create is off until the card has a title
    void new_card_typed()
    {
        open();
        call(named(u"newCardPopup"_s), "open");
        QQuickItem *title = shown(m_win, u"newTitle"_s);
        QVERIFY(title);
        title->setProperty("text", u"Order the sensors"_s);
        QTRY_VERIFY(shown(m_win, u"createCard"_s) && shown(m_win, u"createCard"_s)->isEnabled());
        TOUCH_PAGE(m_win, "projects", u"new-card-typed"_s);
    }
    // last: it ends the session
    void signed_out()
    {
        open();
        m_host->session().signOut();
        QVERIFY(waitFor([this] { return m_host->session().state() == Taos::Session::SignedOut; }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "projects", u"sign-in"_s);
    }
};

TOUCH_MAIN(TstProjectsTouch)
#include "tst_projects_touch.moc"

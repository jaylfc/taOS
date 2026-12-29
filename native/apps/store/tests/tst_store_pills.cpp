// SPDX-License-Identifier: AGPL-3.0-or-later
// Store: the section pills of the narrow layout on a phone. A finger scrolls them, the selected one is in view, a cut
// one looks cut, and a catalogue refresh leaves the row where the finger put it. A program of its own, so ctest runs
// it beside the touch walk; one window serves every case that does not need to see a start.
#include <QPointer>
#include <QPointingDevice>
#include <QScopeGuard>
#include <QSignalSpy>
#include <QTemporaryDir>

#include "apphost.h"
#include "storeengine.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstStorePills : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QTemporaryDir m_home;
    bool m_shared = false;   // the window can serve the next case
    QPointer<QQuickItem> m_flick;
    QPointingDevice *m_finger = QTest::createTouchDevice();

    void open(const QStringList &args = {}, bool phone = true)
    {
        delete m_host;
        m_shared = false;
        m_flick = nullptr;
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/taos"_s).removeRecursively();
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/applications"_s).removeRecursively();
        m_fake->config({{u"store"_s, u"seed"_s}, {u"admin"_s, true}, {u"hide_type"_s, QString()}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.store"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.store/Main.qml"_s);
        QVERIFY(m_win);
        if (phone) {   // as touch::toPhone, without its wait: the window settles once, below
            Taos::applyPhoneChrome(m_win);
            m_win->resize(touch::Phone);
        }
        if (!args.isEmpty())
            QVERIFY(QMetaObject::invokeMethod(m_win, "applyArgs", Q_ARG(QVariant, args)));
        QVERIFY(waitFor([this] { return engine() && engine()->property("loaded").toBool() && !engine()->property("loading").toBool(); }));
        touch::settle(m_win);
    }
    // the window of the case before, back at Discover with the row at its start; a new one when there is none
    void shared()
    {
        if (!m_shared) {
            open();
        } else {
            if (m_win->size() != touch::Phone)
                resize(touch::Phone.width());
            if (m_win->property("section").toString() != u"discover"_s)
                go(u"discover"_s);
        }
        m_shared = true;
    }
    QObject *engine() const { return m_win->property("engine").value<QObject *>(); }
    void go(const QString &section)
    {
        QVERIFY(QMetaObject::invokeMethod(m_win, "go", Q_ARG(QVariant, section)));
        touch::settle(m_win);
    }
    void resize(int w, int h = 1200)
    {
        m_win->resize(w, h);
        touch::settle(m_win);
    }
    // ---- the row of section pills of the narrow layout
    // found once per window: looking through the whole tree for every measure is most of a case's time
    QQuickItem *pillFlick()   // Pill, Row, the Flickable's contentItem, the Flickable
    {
        if (!m_flick) {
            QQuickItem *p = findItem(m_win->contentItem(), [](QQuickItem *i) { return touch::typeName(i) == u"Pill"_s && i->isVisible(); });
            m_flick = p ? p->parentItem()->parentItem()->parentItem() : nullptr;
        }
        return m_flick;
    }
    QList<QQuickItem *> pills()
    {
        QQuickItem *f = pillFlick();
        return f ? findItems(f, [](QQuickItem *i) { return touch::typeName(i) == u"Pill"_s && i->isVisible(); }) : QList<QQuickItem *>();
    }
    QQuickItem *pill(const QString &section)
    {
        for (QQuickItem *p : pills())
            if (p->property("modelData").toMap().value(u"id"_s).toString() == section)
                return p;
        return nullptr;
    }
    // what is painted of a pill, in the coordinates of the Flickable (what can be seen is 0 .. its width)
    QRectF painted(QQuickItem *p)
    {
        const qreal l = p->property("leftInset").toReal(), r = p->property("rightInset").toReal();
        return p->mapRectToItem(pillFlick(), QRectF(l, 0, p->width() - l - r, p->height()));
    }
    QString checkedInView(const QString &section)
    {
        QQuickItem *p = pill(section);
        if (!p || !pillFlick())
            return u"no pill"_s;
        if (!p->property("checked").toBool())
            return u"not checked"_s;
        const QRectF r = p->mapRectToItem(pillFlick(), QRectF(0, 0, p->width(), p->height()));
        if (r.left() < -0.5 || r.right() > pillFlick()->width() + 0.5)
            return u"pill at %1 .. %2 of %3"_s.arg(r.left()).arg(r.right()).arg(pillFlick()->width());
        return {};
    }
    // empty when everything fits, or the pill cut at the right edge shows a third to two thirds of itself
    QString cutAtRest()
    {
        const qreal edge = pillFlick()->width();
        qreal last = 0;
        QQuickItem *cut = nullptr;
        for (QQuickItem *p : pills()) {
            const QRectF r = painted(p);
            last = qMax(last, r.right());
            if (r.left() < edge && r.right() > edge + 0.5)
                cut = p;
        }
        if (last <= edge + 0.5)
            return {};
        if (!cut)
            return u"nothing is cut at %1, the row goes on to %2"_s.arg(edge).arg(last);
        const QRectF r = painted(cut);
        const qreal share = (edge - r.left()) / r.width();
        const QString what = u"%1 shows %2 of %3 px"_s.arg(cut->property("text").toString()).arg(edge - r.left()).arg(r.width());
        qInfo().noquote() << "viewport" << edge << what;
        return share >= 1.0 / 3 && share <= 2.0 / 3 ? QString() : what;
    }

    qreal x() { return pillFlick()->property("contentX").toReal(); }
    qreal end() { return qMax(0.0, pillFlick()->property("contentWidth").toReal() - pillFlick()->width()); }
    bool moving() { return pillFlick()->property("moving").toBool(); }
    QPoint onPill(const QString &section)
    {
        QQuickItem *p = pill(section);
        return p->mapToScene(QPointF(p->width() / 2, p->height() / 2)).toPoint();
    }
    void press(QPoint at) { QTest::touchEvent(m_win, m_finger).press(0, at, m_win); }
    void drag(QPoint &at, int steps, int dx, int ms)
    {
        for (int i = 0; i < steps; ++i) {
            QTest::qWait(ms);
            at.rx() += dx;
            QTest::touchEvent(m_win, m_finger).move(0, at, m_win);
        }
    }
    void release(QPoint at) { QTest::touchEvent(m_win, m_finger).release(0, at, m_win); }
    void still()
    {
        QVERIFY(waitFor([this] { return !moving(); }));
        touch::settle(m_win);
    }
    // from the right part of what can be seen of the row, unless the press is to land on a given pill
    void swipe(QPoint at = QPoint())
    {
        if (at.isNull())
            at = pillFlick()->mapToScene(QPointF(pillFlick()->width() * 0.8, pillFlick()->height() / 2)).toPoint();
        press(at);
        drag(at, 12, -15, 20);
        QTest::qWait(150);   // the finger rests before it lifts: no flick
        release(at);
        still();
    }
    // the real refresh of the catalogue, with the same list of sections or with one section gone
    void askAgain(bool oneSectionGone)
    {
        if (oneSectionGone)
            m_fake->config({{u"hide_type"_s, u"mcp"_s}});
        QSignalSpy revision(engine(), SIGNAL(revisionChanged()));
        QVERIFY(QMetaObject::invokeMethod(engine(), "refresh"));
        QVERIFY(waitFor([this, &revision] { return revision.count() > 0 && !engine()->property("loading").toBool(); }));
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_home.isValid());
        const QString r = m_home.path();
        qputenv("HOME", r.toUtf8());
        qputenv("XDG_DATA_HOME", (r + u"/data"_s).toUtf8());
        qputenv("XDG_CONFIG_HOME", (r + u"/config"_s).toUtf8());
        qputenv("TAOS_WEBAPP_BROWSER", QByteArray(FAKE_BROWSER));
        qputenv("TAOS_WEBAPP_NO_NETWORK", "1");
        qputenv("FAKE_BROWSER_STOP", (r + u"/stop"_s).toUtf8());
        qputenv("TAOS_STORE_WEBAPPS", QByteArray(WEBAPPS_JSON));
        qputenv("TAOS_APPGROUPS_BIN", QByteArray(FAKE_APPGROUPS));
        qputenv("FAKE_AG_DIR", r.toUtf8());
        Taos::Store::registerStoreQmlTypes();
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void pills_scroll_under_a_finger()
    {
        shared();
        QCOMPARE(x(), 0.0);
        swipe(onPill(u"models"_s));
        qInfo() << "drag from a pill: contentX" << x() << "contentWidth" << pillFlick()->property("contentWidth").toReal()
                << "viewport" << pillFlick()->width();
        QVERIFY(x() > 20);
        QCOMPARE(m_win->property("section").toString(), u"discover"_s);
        m_shared = false;   // a finger has been on the row
    }
    void selected_pill_is_in_view_data()
    {
        QTest::addColumn<QString>("section");
        QTest::addColumn<bool>("atStart");
        for (const char *s : {"models", "themes", "plugins", "installed", "updates"}) {
            QTest::addRow("go %s", s) << QString::fromLatin1(s) << false;
            QTest::addRow("start %s", s) << QString::fromLatin1(s) << true;
        }
    }
    void selected_pill_is_in_view()
    {
        QFETCH(QString, section);
        QFETCH(bool, atStart);
        if (atStart) {
            // --section is applied before the catalogue, so before any pill exists
            open({u"--section"_s, section});
        } else {
            shared();
            go(section);
        }
        QCOMPARE(checkedInView(section), QString());
        // and it stays so when the catalogue is read again
        askAgain(false);
        touch::settle(m_win);
        QCOMPARE(checkedInView(section), QString());
        // and back to the first one
        go(u"discover"_s);
        QCOMPARE(checkedInView(u"discover"_s), QString());
    }
    void selected_pill_stays_in_view_in_a_narrower_window()
    {
        shared();
        resize(700);
        go(u"themes"_s);
        resize(520);
        QCOMPARE(checkedInView(u"themes"_s), QString());
    }
    void refresh_leaves_a_swiped_row_alone_data()
    {
        QTest::addColumn<bool>("oneSectionGone");
        QTest::newRow("the same sections") << false;
        QTest::newRow("a section gone") << true;
    }
    void refresh_leaves_a_swiped_row_alone()
    {
        QFETCH(bool, oneSectionGone);
        open();
        swipe();
        const qreal left = x();
        QVERIFY(left > 20);
        const int sections = pills().size();
        const QPointer<QQuickItem> same = pill(u"models"_s);
        askAgain(oneSectionGone);
        touch::settle(m_win);
        qInfo() << "after the refresh the pills are" << (same ? "the same items" : "new items");
        QCOMPARE(pills().size(), sections - (oneSectionGone ? 1 : 0));
        // where the finger left it, or the row's new end when it became shorter than that
        QVERIFY2(qAbs(x() - qMin(left, end())) < 1, qPrintable(u"left at %1, now %2, end %3"_s.arg(left).arg(x()).arg(end())));
        // nor does a change of the window's width pull it back
        const qreal before = x();
        resize(533);
        QVERIFY2(qAbs(x() - qMin(before, end())) < 1, qPrintable(u"%1 then %2"_s.arg(before).arg(x())));
        // the next choice does bring its pill into view
        go(u"updates"_s);
        QCOMPARE(checkedInView(u"updates"_s), QString());
    }
    void a_row_swiped_to_its_end_stays_inside_a_shorter_one()
    {
        open();
        for (int i = 0; i < 12 && x() < end() - 0.5; ++i)
            swipe();
        QVERIFY2(qAbs(x() - end()) < 1, qPrintable(u"at %1, end %2"_s.arg(x()).arg(end())));
        const qreal old = end();
        askAgain(true);
        touch::settle(m_win);
        QVERIFY(end() < old - 20);
        QVERIFY2(qAbs(x() - end()) < 1, qPrintable(u"at %1, end %2"_s.arg(x()).arg(end())));
    }
    void refresh_during_a_drag_data() { refresh_leaves_a_swiped_row_alone_data(); }
    void refresh_during_a_drag()
    {
        QFETCH(bool, oneSectionGone);
        open();
        QPoint at = onPill(u"models"_s);
        press(at);
        drag(at, 6, -15, 20);
        QTest::qWait(100);   // Qt Quick hands a touch move on with the next frame: let the last one arrive
        const qreal held = x();
        QVERIFY(held > 20);
        askAgain(oneSectionGone);
        QTest::qWait(100);
        QVERIFY2(qAbs(x() - held) < 1, qPrintable(u"held at %1, now %2"_s.arg(held).arg(x())));
        drag(at, 2, -10, 20);
        QVERIFY2(x() > held + 5, qPrintable(u"the finger no longer moves it: %1 then %2"_s.arg(held).arg(x())));
        release(at);
        still();
        QVERIFY2(x() >= -0.5 && x() <= end() + 0.5, qPrintable(u"at %1, end %2"_s.arg(x()).arg(end())));
        QVERIFY(x() > 20);
    }
    void refresh_during_a_flick_data() { refresh_leaves_a_swiped_row_alone_data(); }
    void refresh_during_a_flick()
    {
        QFETCH(bool, oneSectionGone);
        open();
        QPoint at = onPill(u"models"_s);
        press(at);
        drag(at, 4, -20, 10);
        release(at);
        QVERIFY(pillFlick()->property("flicking").toBool());
        const qreal then = x();
        askAgain(oneSectionGone);
        QVERIFY2(moving(), "the flick was over before the catalogue came: nothing was tried");
        still();
        QVERIFY2(x() >= qMin(then, end()) - 1 && x() <= end() + 0.5,
                 qPrintable(u"refreshed at %1, ended at %2, end %3"_s.arg(then).arg(x()).arg(end())));
    }
    // widths from the narrowest window to the widest compact one, so no one font's text widths decide it
    void cut_pill_looks_cut_data()
    {
        QTest::addColumn<int>("width");
        for (int w : {540, 520, 533, 547, 561, 575, 590, 605, 620, 640, 660, 680, 700, 719})
            QTest::addRow("%d", w) << w;
    }
    void cut_pill_looks_cut()
    {
        QFETCH(int, width);
        shared();
        resize(width);
        pillFlick()->setProperty("contentX", 0);   // at rest
        QCOMPARE(cutAtRest(), QString());
        for (QQuickItem *p : pills())
            QVERIFY(p->width() >= 44 && p->height() >= 44);
    }
    // a narrow window on a desktop looks as it did: 6 px between the pills and nothing scrolls by itself
    void narrow_desktop_pills_are_as_before()
    {
        qunsetenv("TAOS_PHONE_CHROME");
        const auto restore = qScopeGuard([] { qputenv("TAOS_PHONE_CHROME", "1"); });
        open(QStringList(), false);
        resize(540, 900);
        go(u"themes"_s);
        const auto all = pills();
        QVERIFY(all.size() > 1);
        QCOMPARE(all.size(), m_win->property("sectionDefs").toList().size());
        for (int i = 1; i < all.size(); ++i)
            QCOMPARE(all[i]->x(), all[i - 1]->x() + all[i - 1]->width() + 6);
        QCOMPARE(pillFlick()->property("contentX").toReal(), 0.0);
        QCOMPARE(pillFlick()->height(), 30.0);
    }
};

TOUCH_MAIN(TstStorePills)
#include "tst_store_pills.moc"

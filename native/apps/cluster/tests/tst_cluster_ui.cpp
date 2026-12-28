// SPDX-License-Identifier: AGPL-3.0-or-later
// The Cluster window against the fake controller: the device list, one device's
// switches, a save that waits for the answer, the narrow layout, and the states
// (empty, signed out, old controller, controller away).
#include "apphost.h"

#include <QAccessible>
#include <QColor>
#include <QJsonDocument>

using namespace Qt::StringLiterals;

namespace {
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *visibleByName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
}
void click(QQuickItem *b) { QMetaObject::invokeMethod(b, "clicked"); }
QString accessibleName(QQuickItem *i)
{
    QAccessibleInterface *a = i ? QAccessible::queryAccessibleInterface(i) : nullptr;
    return a ? a->text(QAccessible::Name) : QString();
}
int visibleOfClass(QQuickWindow *w, const QString &part)
{
    int n = 0;
    findItem(w->contentItem(), [&](QQuickItem *i) {
        if (i->isVisible() && QString::fromLatin1(i->metaObject()->className()).contains(part))
            ++n;
        return false;
    });
    return n;
}
int exactText(QQuickItem *root, const QString &text)
{
    int n = 0;
    findItem(root, [&](QQuickItem *i) {
        if (i->isVisible() && i->property("text").toString() == text)
            ++n;
        return false;
    });
    return n;
}
QQuickItem *segment(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->isVisible() && accessibleName(i) == name
            && QString::fromLatin1(i->metaObject()->className()).contains(u"AbstractButton"_s);
    });
}
} // namespace

class TstClusterUi : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    void open(int w, int h, const QJsonObject &extra = {})
    {
        delete m_host;
        m_host = nullptr;
        QJsonObject cfg{{u"devices"_s, u"seed"_s}, {u"rights_missing"_s, false}, {u"list_fail"_s, 0},
                        {u"list_delay_ms"_s, 0}, {u"rights_delay_ms"_s, 0}, {u"save_delay_ms"_s, 0},
                        {u"save_fail"_s, QJsonObject()}};
        for (auto it = extra.constBegin(); it != extra.constEnd(); ++it)
            cfg.insert(it.key(), it.value());
        m_fake->config(cfg);
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.cluster"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.cluster/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(w, h);
        // Window::width updates before the scene does. Wait until the list pane has the
        // width for this size, so a later narrowing cannot clear a selection the test just made.
        QVERIFY(QTest::qWaitFor([this, w] {
            auto *pane = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"listPane"_s; });
            if (!pane || m_win->width() != w)
                return false;
            const qreal want = w < 720 ? w : 320; // 720 is TaosStyle.compactWidth, 320 the wide list
            return qAbs(pane->width() - want) < 1.0;
        }, 2000));
    }
    QObject *engine() { return m_win->findChild<QObject *>(u"devices"_s); }
    bool rowUp(const QString &id)
    {
        auto *r = visibleByName(m_win, u"device_"_s + id);
        return r && r->height() > 10;
    }
    bool machineUp(const QString &name)
    {
        auto *r = visibleByName(m_win, u"machine_"_s + name);
        return r && r->height() > 10;
    }
    QObject *machines() { return m_win->findChild<QObject *>(u"machines"_s); }

    void waitForSectionsStacked(bool wide)
    {
        QList<QQuickItem *> items;
        if (wide) {
            items << byName(m_win, u"machineTitle"_s);
        }
        for (const QString &n : {u"section_processor"_s, u"section_memory"_s, u"section_storage"_s,
                                 u"section_graphics"_s})
            items << byName(m_win, n);
        QVERIFY(waitFor([this, items] {
            qreal prevEnd = -1;
            for (QQuickItem *it : items) {
                if (!it || !it->isVisible() || it->height() <= 0)
                    return false;
                const qreal y = it->mapToScene(QPointF(0, 0)).y();
                if (prevEnd >= 0 && y < prevEnd - 1.0)
                    return false;
                prevEnd = y + it->height();
            }
            return true;
        }));
    }

    void checkSectionsStandBelowEachOther(bool withTitle)
    {
        QList<QQuickItem *> items;
        if (withTitle) {
            auto *title = byName(m_win, u"machineTitle"_s);
            QVERIFY(title);
            QVERIFY(title->width() > 0);
            QVERIFY(title->height() > 0);
            items << title;
        }
        for (const QString &n : {u"section_processor"_s, u"section_memory"_s, u"section_storage"_s,
                                 u"section_graphics"_s}) {
            auto *it = byName(m_win, n);
            QVERIFY(it);
            QVERIFY(it->width() > 0);
            QVERIFY(it->height() > 0);
            items << it;
        }
        qreal prevEnd = -1;
        for (QQuickItem *it : items) {
            const qreal y = it->mapToScene(QPointF(0, 0)).y();
            QVERIFY2(prevEnd < 0 || y >= prevEnd - 1.0,
                     qPrintable(QStringLiteral("out of order: %1 at %2 prevEnd %3")
                                .arg(it->objectName()).arg(y).arg(prevEnd)));
            prevEnd = y + it->height();
        }
        auto *sg = byName(m_win, u"section_graphics"_s);
        QVERIFY(sg);
        const QRectF sr = sg->mapRectToScene(QRectF(0, 0, sg->width(), sg->height()));
        for (const QString &n : {u"gpu_0"_s, u"gpu_1"_s}) {
            auto *g = byName(m_win, n);
            QVERIFY(g);
            QVERIFY(g->width() > 0);
            QVERIFY(g->height() > 0);
            QVERIFY2(sr.contains(g->mapRectToScene(QRectF(0, 0, g->width(), g->height()))),
                     qPrintable(QStringLiteral("gpu not inside section: %1").arg(n)));
        }
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void rows_show_name_kind_and_last_seen_in_words()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && rowUp(u"watch-1"_s) && rowUp(u"board-1"_s) && rowUp(u"pixel-1"_s); }));
        auto *phone = byName(m_win, u"device_phone-1"_s);
        QCOMPARE(phone->property("name").toString(), u"Jay's iPhone"_s);
        QCOMPARE(phone->property("status").toString(), u"iPhone"_s);
        QCOMPARE(phone->property("time").toString(), u"2 minutes ago"_s);
        QCOMPARE(byName(m_win, u"device_watch-1"_s)->property("time").toString(), u"2 hours ago"_s);
        QCOMPARE(byName(m_win, u"device_board-1"_s)->property("name").toString(), u"board-1"_s);
        QCOMPARE(byName(m_win, u"device_board-1"_s)->property("status").toString(), u"Board"_s);
        QCOMPARE(byName(m_win, u"device_board-1"_s)->property("time").toString(), u"3 days ago"_s);
        QCOMPARE(byName(m_win, u"device_pixel-1"_s)->property("status").toString(), u"Android"_s);
        QCOMPARE(byName(m_win, u"device_pixel-1"_s)->property("time").toString(), u"never"_s);
        bool blocked = false;
        for (const QVariant &v : byName(m_win, u"device_pixel-1"_s)->property("labels").toList())
            blocked = blocked || v.toMap().value(u"text"_s).toString() == u"Blocked"_s;
        QVERIFY(blocked);
        // A row can be visible on the frame before its column has given it a place.
        QVERIFY(waitFor([this] {
            auto *iphone = visibleByName(m_win, u"group_iPhone"_s);
            auto *android = visibleByName(m_win, u"group_Android"_s);
            auto *watch = visibleByName(m_win, u"group_Watch"_s);
            auto *board = visibleByName(m_win, u"group_Board"_s);
            if (!iphone || !android || !watch || !board)
                return false;
            const qreal yi = iphone->mapToScene(QPointF(0, 0)).y();
            const qreal ya = android->mapToScene(QPointF(0, 0)).y();
            const qreal yw = watch->mapToScene(QPointF(0, 0)).y();
            const qreal yb = board->mapToScene(QPointF(0, 0)).y();
            return yi < ya && ya < yw && yw < yb;
        }));
        QCOMPARE(byName(m_win, u"sideTitle"_s)->property("text").toString(), u"Devices"_s);
    }

    void detail_uses_the_web_labels_and_hides_an_unknown_right()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"right_agents-read"_s) != nullptr; }));
        QCOMPARE(byName(m_win, u"rightsHeading"_s)->property("text").toString(), u"What it may do"_s);
        QCOMPARE(byName(m_win, u"detailSeen"_s)->property("text").toString(), u"Last seen 2 minutes ago"_s);
        auto *agents = byName(m_win, u"right_agents-read"_s);
        QCOMPARE(agents->property("text").toString(), u"See your agents"_s);
        QCOMPARE(agents->property("checked").toBool(), true);
        QCOMPARE(accessibleName(agents), u"See your agents"_s);
        auto *content = byName(m_win, u"right_sessions-content"_s);
        QCOMPARE(content->property("text").toString(), u"Read what is written in your coding sessions"_s);
        QCOMPARE(content->property("checked").toBool(), false);
        QCOMPARE(byName(m_win, u"hint_sessions-content"_s)->property("text").toString(),
                 u"Shows what you and your agents wrote. That can include passwords."_s);
        QCOMPARE(byName(m_win, u"hint_sessions-steps"_s)->property("text").toString(),
                 u"Shows full commands and what they printed. That often includes passwords and keys. Works only together with reading your coding sessions."_s);
        QVERIFY(!byName(m_win, u"hint_agents-read"_s));
        QVERIFY(!byName(m_win, u"right_secrets-all"_s));
        const QStringList order{u"right_agents-read"_s, u"right_decisions-answer"_s, u"right_sessions-read"_s,
                                u"right_sessions-content"_s, u"right_sessions-steps"_s, u"right_tasks-read"_s,
                                u"right_activity-read"_s};
        // The first frame can show the switches before the column has placed them.
        QVERIFY(waitFor([this] {
            auto *top = visibleByName(m_win, u"right_agents-read"_s);
            auto *bottom = visibleByName(m_win, u"right_activity-read"_s);
            return top && bottom && bottom->mapToScene(QPointF(0, 0)).y() > top->mapToScene(QPointF(0, 0)).y();
        }));
        qreal y = -1;
        for (const QString &name : order) {
            auto *box = visibleByName(m_win, name);
            QVERIFY(box);
            const qreal ny = box->mapToScene(QPointF(0, 0)).y();
            QVERIFY(ny > y);
            y = ny;
        }
        QCOMPARE(accessibleName(byName(m_win, u"sideAction"_s)), u"Refresh devices"_s);
    }

    void a_switch_stays_on_the_old_answer_until_the_controller_replies()
    {
        open(1280, 800, {{u"save_delay_ms"_s, 500}});
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"right_sessions-read"_s) != nullptr; }));
        auto *box = byName(m_win, u"right_sessions-read"_s);
        QCOMPARE(box->property("checked").toBool(), false);
        QMetaObject::invokeMethod(box, "toggle");
        QVERIFY(engine()->property("busy").toBool());
        QCOMPARE(box->property("checked").toBool(), false); // not the guess
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"saving_sessions-read"_s) != nullptr; }));
        QVERIFY(waitFor([this] { return !engine()->property("busy").toBool(); }));
        QCOMPARE(box->property("checked").toBool(), true);
        QVERIFY(!visibleByName(m_win, u"saving_sessions-read"_s));
        QCOMPARE(m_fake->calls().size(), 1);
        const QJsonObject call = m_fake->calls().first().toObject();
        QCOMPARE(call.value(u"path"_s).toString(), u"/api/devices/phone-1/rights"_s);
        const QJsonObject body = call.value(u"body"_s).toObject();
        QCOMPARE(body.keys(), (QStringList{u"enabled"_s, u"right"_s}));
        QCOMPARE(body.value(u"right"_s).toString(), u"sessions:read"_s);
        QCOMPARE(body.value(u"enabled"_s).toBool(), true);
    }

    void a_failed_save_puts_the_switch_back_and_says_why()
    {
        open(1280, 800, {{u"save_fail"_s, QJsonObject{{u"status"_s, 500}, {u"body"_s, QJsonObject{{u"error"_s, u"disk full"_s}}}}}});
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"right_agents-read"_s) != nullptr; }));
        auto *box = byName(m_win, u"right_agents-read"_s);
        QCOMPARE(box->property("checked").toBool(), true);
        QMetaObject::invokeMethod(box, "toggle");
        QVERIFY(waitFor([this] { return !engine()->property("busy").toBool() && visibleByName(m_win, u"rightsError"_s); }));
        QCOMPARE(box->property("checked").toBool(), true);
        QVERIFY2(byName(m_win, u"rightsError"_s)->property("text").toString().contains(u"disk full"_s),
                 qPrintable(byName(m_win, u"rightsError"_s)->property("text").toString()));
    }

    void a_narrow_window_shows_one_pane_and_a_way_back()
    {
        open(390, 844);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        QVERIFY(visibleByName(m_win, u"listPane"_s));
        QVERIFY(!visibleByName(m_win, u"backButton"_s));
        QCOMPARE(engine()->property("selectedId").toString(), QString());
        click(byName(m_win, u"device_phone-1"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"backButton"_s) && !visibleByName(m_win, u"listPane"_s); }));
        QCOMPARE(byName(m_win, u"detailTitleText"_s)->property("text").toString(), u"Jay's iPhone"_s);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"right_agents-read"_s) != nullptr; }));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"listPane"_s) && !visibleByName(m_win, u"backButton"_s); }));
        QCOMPARE(engine()->property("selectedId").toString(), QString());
        click(byName(m_win, u"device_watch-1"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"backButton"_s); }));
        click(byName(m_win, u"backButton"_s));
        QVERIFY(waitFor([this] { return engine()->property("selectedId").toString().isEmpty() && visibleByName(m_win, u"listPane"_s); }));
    }

    void a_wide_window_shows_the_list_and_the_device_together()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"right_agents-read"_s) != nullptr; }));
        QVERIFY(visibleByName(m_win, u"listPane"_s));
        QVERIFY(visibleByName(m_win, u"detailPane"_s));
        QVERIFY(!visibleByName(m_win, u"backButton"_s));
        QCOMPARE(engine()->property("selectedId").toString(), u"phone-1"_s);
    }

    void an_empty_list_says_there_are_no_devices()
    {
        open(1280, 800, {{u"devices"_s, u"empty"_s}});
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"emptyDevices"_s) != nullptr; }));
        QCOMPARE(byName(m_win, u"emptyDevices"_s)->property("title").toString(), u"No devices yet"_s);
        QVERIFY(byName(m_win, u"emptyDevices"_s)->property("detail").toString().contains(u"paired"_s));
        QVERIFY(!visibleByName(m_win, u"device_phone-1"_s));
    }

    void signed_out_uses_the_shared_card_and_no_form_of_its_own()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        QCOMPARE(visibleOfClass(m_win, u"SignInForm"_s), 0);
        m_host->session().signOut();
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"signIn"_s) != nullptr; }));
        QVERIFY(QString::fromLatin1(byName(m_win, u"signIn"_s)->metaObject()->className()).contains(u"SignInForm"_s));
        QCOMPARE(visibleOfClass(m_win, u"SignInForm"_s), 1);
        QVERIFY(!visibleByName(m_win, u"device_phone-1"_s));
    }

    void an_old_controller_says_the_switches_are_not_there()
    {
        open(1280, 800, {{u"rights_missing"_s, true}});
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        click(byName(m_win, u"device_phone-1"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"oldController"_s) != nullptr; }));
        const QString text = byName(m_win, u"oldController"_s)->property("detail").toString()
            + byName(m_win, u"oldController"_s)->property("title").toString();
        QVERIFY2(text.contains(u"does not offer"_s) || text.contains(u"too old"_s) || text.contains(u"cannot"_s), qPrintable(text));
        QVERIFY(!visibleByName(m_win, u"right_agents-read"_s));
    }

    void a_blocked_device_explains_that_its_switches_are_unavailable()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"pixel-1"_s); }));
        click(byName(m_win, u"device_pixel-1"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"blockedDevice"_s) != nullptr; }));
        const QString text = byName(m_win, u"blockedDevice"_s)->property("detail").toString()
            + byName(m_win, u"blockedDevice"_s)->property("title").toString();
        QVERIFY2(text.contains(u"blocked"_s), qPrintable(text));
        QVERIFY(!visibleByName(m_win, u"right_agents-read"_s));
        QCOMPARE(engine()->property("selectedId").toString(), u"pixel-1"_s);
    }

    void the_controller_being_away_keeps_the_list_and_says_so()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        const QString url = m_host->session().client()->baseUrl();
        QVERIFY(m_host->session().client()->setBaseUrl(u"http://127.0.0.1:1"_s));
        QMetaObject::invokeMethod(engine(), "refresh");
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"awayBanner"_s) != nullptr; }));
        QVERIFY2(byName(m_win, u"awayBanner"_s)->property("text").toString().contains(u"reach"_s),
                 qPrintable(byName(m_win, u"awayBanner"_s)->property("text").toString()));
        QVERIFY(rowUp(u"phone-1"_s));
        QVERIFY(m_host->session().client()->setBaseUrl(url));
    }

    void the_first_open_with_the_controller_away_is_not_an_empty_list()
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"devices"_s, u"seed"_s}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.cluster"_s);
        QVERIFY(m_host->waitSignedIn());
        QVERIFY(m_host->session().client()->setBaseUrl(u"http://127.0.0.1:1"_s));
        m_win = m_host->load(u"qrc:/my.taos.cluster/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(1280, 800);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"loadError"_s) != nullptr; }));
        QVERIFY(!visibleByName(m_win, u"emptyDevices"_s));
        const QString text = byName(m_win, u"loadError"_s)->property("title").toString()
            + byName(m_win, u"loadError"_s)->property("detail").toString();
        QVERIFY2(text.contains(u"reach"_s), qPrintable(text));
    }

    void return_on_a_row_opens_that_device_and_f5_refreshes()
    {
        open(390, 844);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        auto *row = byName(m_win, u"device_phone-1"_s);
        row->forceActiveFocus();
        QVERIFY(waitFor([row] { return row->hasActiveFocus(); }));
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([this] { return engine()->property("selectedId").toString() == u"phone-1"_s; }));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([this] { return engine()->property("selectedId").toString().isEmpty(); }));
        m_fake->config({{u"rename"_s, QJsonObject{{u"id"_s, u"phone-1"_s}, {u"display_name"_s, u"Pocket"_s}}}});
        QTest::keyClick(m_win, Qt::Key_F5);
        QVERIFY(waitFor([this] { return byName(m_win, u"device_phone-1"_s)->property("name").toString() == u"Pocket"_s; }));
    }

    void space_on_a_switch_sends_the_new_value()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"right_tasks-read"_s) != nullptr; }));
        auto *box = byName(m_win, u"right_tasks-read"_s);
        QCOMPARE(box->property("checked").toBool(), true);
        box->forceActiveFocus();
        QVERIFY(waitFor([box] { return box->hasActiveFocus(); }));
        QTest::keyClick(m_win, Qt::Key_Space);
        QVERIFY(waitFor([this, box] { return !engine()->property("busy").toBool() && box->property("checked").toBool() == false; }));
        QCOMPARE(m_fake->calls().size(), 1);
        QCOMPARE(m_fake->calls().first().toObject().value(u"body"_s).toObject().value(u"enabled"_s).toBool(), false);
    }

    void open_device_selects_that_device()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"watch-1"_s); }));
        QMetaObject::invokeMethod(m_win, "openDevice", Q_ARG(QVariant, QVariant(u"watch-1"_s)));
        QVERIFY(waitFor([this] { return engine()->property("selectedId").toString() == u"watch-1"_s; }));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"right_sessions-content"_s) && byName(m_win, u"right_sessions-content"_s)->property("checked").toBool(); }));
        QVERIFY(!byName(m_win, u"right_activity-read"_s));
    }

    void the_list_shows_skeletons_until_the_controller_answers()
    {
        open(1280, 800, {{u"list_delay_ms"_s, 2500}});
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"listSkeleton"_s) != nullptr; }));
        QVERIFY(!visibleByName(m_win, u"emptyDevices"_s));
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && !visibleByName(m_win, u"listSkeleton"_s); }, 8000));
    }

    void the_kind_stands_only_once()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"detailSeen"_s) && visibleByName(m_win, u"right_agents-read"_s); }));
        auto *detail = byName(m_win, u"detailPane"_s);
        QVERIFY(detail);
        QCOMPARE(exactText(detail, u"iPhone"_s), 0);

        open(390, 844);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        click(byName(m_win, u"device_phone-1"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"detailKind"_s) != nullptr; }));
        QCOMPARE(exactText(byName(m_win, u"detailPane"_s), u"iPhone"_s), 1);
        QCOMPARE(byName(m_win, u"detailKind"_s)->property("text").toString(), u"iPhone"_s);
    }

    void the_detail_says_last_seen()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"detailSeen"_s) != nullptr; }));
        QCOMPARE(byName(m_win, u"detailSeen"_s)->property("text").toString(), u"Last seen 2 minutes ago"_s);
    }

    void the_detail_says_never_seen()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"pixel-1"_s); }));
        click(byName(m_win, u"device_pixel-1"_s));
        QVERIFY(waitFor([this] { return engine()->property("selectedId").toString() == u"pixel-1"_s; }));
        QCOMPARE(byName(m_win, u"detailSeen"_s)->property("text").toString(), u"Never seen"_s);
    }

    void the_hint_lines_up_with_the_switch_label()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"hint_sessions-content"_s) != nullptr; }));
        auto *box = byName(m_win, u"right_sessions-content"_s);
        auto *hint = byName(m_win, u"hint_sessions-content"_s);
        auto *content = box->property("contentItem").value<QQuickItem *>();
        QVERIFY(content);
        const qreal labelX = content->mapToScene(QPointF(content->property("leftPadding").toReal(), 0)).x();
        const qreal hintX = hint->mapToScene(QPointF(hint->property("leftPadding").toReal(), 0)).x();
        QVERIFY2(qAbs(labelX - hintX) < 1.0, qPrintable(QStringLiteral("label %1 hint %2").arg(labelX).arg(hintX)));
    }

    void what_it_may_do_has_the_space_of_a_section_title()
    {
        open(1280, 800);
        // The page gets its place in more than one step, so wait for the gap itself.
        qreal gap = -1;
        const bool right = waitFor([this, &gap] {
            auto *seen = visibleByName(m_win, u"detailSeen"_s);
            auto *head = visibleByName(m_win, u"rightsHeading"_s);
            if (!seen || !head || seen->height() <= 2 || head->height() <= 2)
                return false;
            gap = head->mapToScene(QPointF(0, 0)).y() - seen->mapToScene(QPointF(0, seen->height())).y();
            return qAbs(gap - 24) < 2.0;
        });
        QVERIFY2(right, qPrintable(QString::number(gap)));
    }

    void each_kind_has_its_own_round_colour_and_none_is_red()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && rowUp(u"pixel-1"_s) && rowUp(u"watch-1"_s) && rowUp(u"board-1"_s); }));
        const QColor phone = byName(m_win, u"device_phone-1"_s)->property("agentColor").value<QColor>();
        const QColor android = byName(m_win, u"device_pixel-1"_s)->property("agentColor").value<QColor>();
        const QColor watch = byName(m_win, u"device_watch-1"_s)->property("agentColor").value<QColor>();
        const QColor board = byName(m_win, u"device_board-1"_s)->property("agentColor").value<QColor>();
        QVERIFY2(phone.alpha() > 0, qPrintable(phone.name(QColor::HexArgb)));
        QCOMPARE(phone, QColor(u"#1F6FE0"_s));
        QCOMPARE(android, QColor(u"#2B7D3B"_s));
        QCOMPARE(watch, QColor(u"#B4570C"_s));
        QCOMPARE(board, QColor(u"#0B7D74"_s));
        const QColor blocked(u"#C4362B"_s);
        QVERIFY(phone != blocked);
        QVERIFY(android != blocked);
        QVERIFY(watch != blocked);
        QVERIFY(board != blocked);
        QVERIFY(phone != android && phone != watch && phone != board && android != watch);
    }

    void the_side_list_switches_between_machines_and_devices()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        auto *pages = byName(m_win, u"clusterPages"_s);
        QVERIFY(pages);
        QCOMPARE(pages->property("currentId").toString(), u"devices"_s);
        QCOMPARE(accessibleName(pages), u"Machines or devices"_s);
        auto *machinesSeg = segment(m_win, u"Machines"_s);
        QVERIFY(machinesSeg);
        click(machinesSeg);
        QVERIFY(waitFor([this] { return byName(m_win, u"sideTitle"_s)->property("text").toString() == u"Machines"_s; }));
        QVERIFY(waitFor([this] { return machineUp(u"local"_s) && machineUp(u"gpu-box"_s) && machineUp(u"shed"_s) && machineUp(u"quiet"_s); }));
        auto *local = byName(m_win, u"machine_local"_s);
        QCOMPARE(local->property("name").toString(), u"Controller"_s);
        QCOMPARE(local->property("status").toString(), u"Chat and embeddings"_s);
        QCOMPARE(local->property("time").toString(), u"On"_s);
        bool controller = false;
        for (const QVariant &v : local->property("labels").toList())
            controller = controller || v.toMap().value(u"text"_s).toString() == u"Controller"_s;
        QVERIFY(!controller); // the name already says it: said once
        QCOMPARE(byName(m_win, u"machine_shed"_s)->property("time").toString(), u"Away"_s);
        QCOMPARE(byName(m_win, u"machine_shed"_s)->property("status").toString(), u"Embeddings"_s);
        QVERIFY(byName(m_win, u"machine_shed"_s)->property("offline").toBool());
        QCOMPARE(byName(m_win, u"machine_quiet"_s)->property("status").toString(), u"Worker"_s);
        QCOMPARE(byName(m_win, u"machine_quiet"_s)->property("time").toString(), u"On"_s);
        click(segment(m_win, u"Devices"_s));
        QVERIFY(waitFor([this] {
            return byName(m_win, u"sideTitle"_s)->property("text").toString() == u"Devices"_s && rowUp(u"phone-1"_s);
        }));
    }

    void the_machine_detail_shows_hardware_and_leaves_out_a_missing_use()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && byName(m_win, u"clusterPages"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"processorName"_s) != nullptr; }));
        QCOMPARE(byName(m_win, u"processorName"_s)->property("text").toString(), u"AMD Ryzen 9 7950X"_s);
        QCOMPARE(byName(m_win, u"processorUse"_s)->property("text").toString(), u"42% in use"_s);
        QCOMPARE(byName(m_win, u"memoryText"_s)->property("text").toString(), u"32 GB of 64 GB"_s);
        QCOMPARE(byName(m_win, u"memoryUse"_s)->property("text").toString(), u"50% in use"_s);
        QVERIFY(byName(m_win, u"storageText"_s)->property("text").toString().contains(u"500 GB free of 2000 GB"_s));
        QCOMPARE(byName(m_win, u"storageUse"_s)->property("text").toString(), u"75% in use"_s);
        QVERIFY(visibleByName(m_win, u"section_processor"_s));
        QVERIFY(visibleByName(m_win, u"section_memory"_s));
        QVERIFY(visibleByName(m_win, u"section_storage"_s));
        QVERIFY(visibleByName(m_win, u"section_graphics"_s));
        QCOMPARE(byName(m_win, u"gpu_0"_s)->property("text").toString(), u"NVIDIA RTX 4090"_s);
        QCOMPARE(byName(m_win, u"gpuUse_0"_s)->property("text").toString(), u"61% in use"_s);
        QCOMPARE(byName(m_win, u"gpu_1"_s)->property("text").toString(), u"NVIDIA RTX 3060"_s);
        QVERIFY(!byName(m_win, u"gpuUse_1"_s));
        auto *detail = byName(m_win, u"detailPane"_s);
        QCOMPARE(exactText(detail, u"0 GB"_s), 0);
        QCOMPARE(exactText(detail, u"0%"_s), 0);

        click(byName(m_win, u"machine_shed"_s));
        QVERIFY(waitFor([this] { return machines()->property("selectedId").toString() == u"shed"_s; }));
        QVERIFY(waitFor([this] { return byName(m_win, u"processorName"_s)->property("text").toString() == u"Raspberry Pi"_s; }));
        QVERIFY(!visibleByName(m_win, u"processorUse"_s));
        QVERIFY(!visibleByName(m_win, u"section_memory"_s));
        QVERIFY(!visibleByName(m_win, u"section_storage"_s));
        QVERIFY(!visibleByName(m_win, u"section_graphics"_s));
        QCOMPARE(exactText(byName(m_win, u"detailPane"_s), u"0 GB"_s), 0);

        click(byName(m_win, u"machine_quiet"_s));
        QVERIFY(waitFor([this] { return machines()->property("selectedId").toString() == u"quiet"_s; }));
        QVERIFY(!visibleByName(m_win, u"section_processor"_s));
        QVERIFY(!visibleByName(m_win, u"section_memory"_s));
    }

    // the controller says which computer this is after the list is already up and a row is chosen
    void a_heading_chosen_early_follows_the_late_name_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<QString>("title");
        QTest::newRow("desktop") << 1280 << u"machineTitle"_s;
        QTest::newRow("phone") << 390 << u"detailTitleText"_s;
    }
    void a_heading_chosen_early_follows_the_late_name()
    {
        QFETCH(int, width);
        QFETCH(QString, title);
        const QString want = u"hearth, Controller, this computer"_s;
        open(width, 420,
             {{u"machines"_s, u"seed"_s}, {u"who_delay_ms"_s, 4000},
              {u"sitting"_s, QJsonObject{{u"controller"_s, u"hearth"_s}, {u"here"_s, u""_s}}}});
        auto *machinesSeg = segment(m_win, u"Machines"_s);
        QVERIFY(machinesSeg);
        click(machinesSeg);
        QVERIFY(waitFor([this] { return machineUp(u"local"_s); }));
        click(byName(m_win, u"machine_local"_s));
        auto shown = [this, &title] {
            auto *t = byName(m_win, title);
            return t ? t->property("text").toString() : QString();
        };
        QVERIFY(waitFor([&shown] { return !shown().isEmpty(); }));
        QVERIFY2(shown() != want, "the answer came before the row was chosen: nothing is tested");
        // scrolled by the person: the late answer must not move it
        QQuickItem *flick = byName(m_win, u"section_processor"_s);
        while (flick && !flick->property("contentY").isValid())
            flick = flick->parentItem();
        QVERIFY(flick);
        QVERIFY(waitFor([flick] { return flick->property("contentHeight").toReal() > flick->height() + 60; }));
        flick->setProperty("contentY", 50.0);
        QTRY_COMPARE_WITH_TIMEOUT(shown(), want, 10000);
        QTest::qWait(200);
        QCOMPARE(flick->property("contentY").toReal(), 50.0);
        QCOMPARE(machines()->property("selectedId").toString(), u"local"_s);
        m_fake->config({{u"who_delay_ms"_s, 0}, {u"sitting"_s, QJsonValue()}});
    }

    void a_renamed_device_shows_in_its_open_heading()
    {
        open(1280, 800);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s); }));
        click(byName(m_win, u"device_phone-1"_s));
        QTRY_COMPARE(byName(m_win, u"detailName"_s)->property("text").toString(), u"Jay's iPhone"_s);
        m_fake->config({{u"rename"_s, QJsonObject{{u"id"_s, u"phone-1"_s}, {u"display_name"_s, u"Pocket"_s}}}});
        QVERIFY(QMetaObject::invokeMethod(engine(), "refresh"));
        QTRY_COMPARE_WITH_TIMEOUT(byName(m_win, u"detailName"_s)->property("text").toString(), u"Pocket"_s, 10000);
    }

    void a_narrow_window_shows_one_machine_pane()
    {
        open(390, 844);
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && segment(m_win, u"Machines"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return machineUp(u"local"_s); }));
        QVERIFY(visibleByName(m_win, u"listPane"_s));
        QVERIFY(!visibleByName(m_win, u"backButton"_s));
        click(byName(m_win, u"machine_local"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"backButton"_s) && !visibleByName(m_win, u"listPane"_s); }));
        QCOMPARE(byName(m_win, u"detailTitleText"_s)->property("text").toString(), u"Controller"_s);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"processorName"_s) != nullptr; }));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"listPane"_s) && machineUp(u"local"_s); }));
        QCOMPARE(machines()->property("selectedId").toString(), QString());
    }

    void an_empty_machine_list_says_there_are_no_machines()
    {
        open(1280, 800, {{u"machines"_s, u"empty"_s}});
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && segment(m_win, u"Machines"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"emptyMachines"_s) != nullptr; }));
        QCOMPARE(byName(m_win, u"emptyMachines"_s)->property("title").toString(), u"No machines yet"_s);
        QVERIFY(!visibleByName(m_win, u"machine_local"_s));
    }

    void the_sections_stand_below_each_other()
    {
        open(1280, 800, {{u"machines"_s, u"seed"_s}});
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && byName(m_win, u"clusterPages"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return machineUp(u"local"_s); }));
        click(byName(m_win, u"machine_local"_s));
        waitForSectionsStacked(true);
        checkSectionsStandBelowEachOther(true);

        open(390, 844, {{u"machines"_s, u"seed"_s}});
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && byName(m_win, u"clusterPages"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return machineUp(u"local"_s); }));
        click(byName(m_win, u"machine_local"_s));
        waitForSectionsStacked(false);
        checkSectionsStandBelowEachOther(false);
    }

    // Every piece of hardware stands in a card: air around its name, and the bar ends at the card's right margin.
    void the_cards_hold_their_text_and_the_bars_fill_the_row()
    {
        open(1280, 800, {{u"machines"_s, u"seed"_s}});
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && byName(m_win, u"clusterPages"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return machineUp(u"local"_s); }));
        click(byName(m_win, u"machine_local"_s));
        waitForSectionsStacked(true);
        const QList<QPair<QString, QString>> cards{{u"processorName"_s, u"processorUseBar"_s},
                                                   {u"memoryText"_s, u"memoryUseBar"_s},
                                                   {u"storageText"_s, u"storageUseBar"_s},
                                                   {u"gpu_0"_s, u"gpuUse_0Bar"_s}, {u"gpu_1"_s, QString()}};
        for (const auto &[text, bar] : cards) {
            auto *t = byName(m_win, text);
            QVERIFY2(t, qPrintable(text));
            QQuickItem *card = t;
            while (card && !card->property("radius").isValid())
                card = card->parentItem();
            QVERIFY2(card, qPrintable(text));
            const QRectF c = card->mapRectToScene(QRectF(0, 0, card->width(), card->height()));
            const QRectF r = t->mapRectToScene(QRectF(0, 0, t->width(), t->height()));
            QVERIFY2(r.top() >= c.top() + 8 && r.left() >= c.left() + 8 && r.bottom() <= c.bottom() - 8, qPrintable(text));
            if (bar.isEmpty())
                continue;
            auto *b = byName(m_win, bar);
            QVERIFY2(b, qPrintable(bar));
            const QRectF br = b->mapRectToScene(QRectF(0, 0, b->width(), b->height()));
            QVERIFY2(qAbs(br.right() - (c.right() - 12)) <= 1.0 && br.width() > c.width() / 2, qPrintable(bar));
        }
    }

    void nothing_is_wider_than_the_page()
    {
        open(390, 844, {{u"machines"_s, u"seed"_s}});
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && byName(m_win, u"clusterPages"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return machineUp(u"local"_s); }));
        click(byName(m_win, u"machine_local"_s));
        waitForSectionsStacked(false);
        auto *detail = byName(m_win, u"detailPane"_s);
        QVERIFY(detail);
        const QRectF detailRect = detail->mapRectToScene(QRectF(0, 0, detail->width(), detail->height()));
        const auto all = findItems(detail, [](QQuickItem *i) { return i->isVisible() && i->width() > 0; });
        for (QQuickItem *it : all) {
            QRectF r = it->mapRectToScene(QRectF(0, 0, it->width(), it->height()));
            QVERIFY2(detailRect.contains(r),
                     qPrintable(QStringLiteral("item past right edge: %1").arg(it->objectName())));
        }
    }

    void opening_a_device_leaves_the_machines_page()
    {
        open(1280, 800, {{u"machines"_s, u"seed"_s}});
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && byName(m_win, u"clusterPages"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return byName(m_win, u"sideTitle"_s)->property("text").toString() == u"Machines"_s; }));
        QMetaObject::invokeMethod(m_win, "openDevice", Q_ARG(QVariant, QVariant(u"phone-1"_s)));
        QVERIFY(waitFor([this] { return byName(m_win, u"sideTitle"_s)->property("text").toString() == u"Devices"_s; }));
        QVERIFY(waitFor([this] { return engine()->property("selectedId").toString() == u"phone-1"_s; }));
    }

    void no_qml_warnings_on_the_machines_page()
    {
        QTest::failOnWarning(QRegularExpression(u"qrc:/my\\.taos\\.cluster"_s));
        open(1280, 800, {{u"machines"_s, u"seed"_s}});
        QVERIFY(waitFor([this] { return rowUp(u"phone-1"_s) && byName(m_win, u"clusterPages"_s); }));
        click(segment(m_win, u"Machines"_s));
        QVERIFY(waitFor([this] { return machineUp(u"local"_s); }));
        click(byName(m_win, u"machine_local"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"section_processor"_s); }));
        click(byName(m_win, u"machine_gpu-box"_s));
        QVERIFY(waitFor([this] { return machines()->property("selectedId").toString() == u"gpu-box"_s; }));
        click(byName(m_win, u"machine_shed"_s));
        QVERIFY(waitFor([this] { return machines()->property("selectedId").toString() == u"shed"_s; }));
        click(byName(m_win, u"machine_quiet"_s));
        QVERIFY(waitFor([this] { return machines()->property("selectedId").toString() == u"quiet"_s; }));
        QTest::qWait(200);
    }
};

QTEST_MAIN(TstClusterUi)
#include "tst_cluster_ui.moc"

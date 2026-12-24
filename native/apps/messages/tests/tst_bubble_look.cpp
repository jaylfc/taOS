// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: bubble layout and look (tsk-kify2j).
#include "apphost.h"
#include "chatengine.h"

#include <QGuiApplication>
#include <QClipboard>
#include <QQuickItem>
#include <QSignalSpy>

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstBubbleLook : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    ChatEngine *m_engine = nullptr;
    QQuickItem *m_view = nullptr;

    QList<QQuickItem *> rows() const
    {
        QList<QQuickItem *> out;
        if (!m_view)
            return out;
        const auto kids = m_view->childItems();
        for (QQuickItem *c : kids) {
            if (c->objectName() == u"messageRow"_s)
                out << c;
        }
        // listview content item children may be deeper
        if (out.isEmpty()) {
            const auto all = m_view->findChildren<QQuickItem *>(u"messageRow"_s);
            for (QQuickItem *c : all)
                if (c->isVisible())
                    out << c;
        }
        std::sort(out.begin(), out.end(), [](QQuickItem *a, QQuickItem *b) { return a->y() < b->y(); });
        return out;
    }
    QQuickItem *rowAt(int i) const
    {
        const auto r = rows();
        return i >= 0 && i < r.size() ? r[i] : nullptr;
    }
    QQuickItem *bubbleOf(QQuickItem *row) const
    {
        return row ? row->findChild<QQuickItem *>(u"bubble"_s) : nullptr;
    }
    qreal sceneX(QQuickItem *item) const
    {
        if (!item) return -1;
        return item->mapToItem(m_win->contentItem(), QPointF(0, 0)).x();
    }
    qreal sceneY(QQuickItem *item) const
    {
        if (!item) return -1;
        return item->mapToItem(m_win->contentItem(), QPointF(0, 0)).y();
    }
    void openChannel(const QString &id)
    {
        m_engine->openChannel(id);
        QVERIFY(waitFor([&] { return !m_engine->messagesLoading(); }));
        QTest::qWait(400);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(m_win);
        m_engine = m_win->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->live(); }));
        m_view = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"transcript"_s; });
        QVERIFY(m_view);
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void own_bubble_touches_the_right_edge_and_others_the_left()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        const auto rs = rows();
        QVERIFY(rs.size() >= 5);
        // m1 is from usr_1 (own) in fake seed? Check by content/own property.
        QQuickItem *ownRow = nullptr;
        QQuickItem *otherRow = nullptr;
        for (QQuickItem *r : rs) {
            if (r->property("own").toBool()) ownRow = r;
            else if (!r->property("deleted").toBool()) otherRow = r;
        }
        QVERIFY(ownRow);
        QVERIFY(otherRow);
        QQuickItem *ob = bubbleOf(ownRow);
        QQuickItem *tb = bubbleOf(otherRow);
        QVERIFY(ob);
        QVERIFY(tb);
        const qreal rightEdge = sceneX(m_view) + m_view->width();
        QVERIFY2(qAbs((sceneX(ob) + ob->width()) - (rightEdge - 36)) <= 3, qPrintable(QString("own right=%1 expected=%2").arg(sceneX(ob)+ob->width()).arg(rightEdge-36)));
        // other's bubble left edge is 36 + avatar(32) + gap(10) = 78 from transcript left
        QVERIFY2(qAbs(sceneX(tb) - (sceneX(m_view) + 36 + 42)) <= 4, qPrintable(QString("other left=%1 expected=%2").arg(sceneX(tb)).arg(sceneX(m_view)+78)));
    }
    void a_short_text_gives_a_narrow_bubble()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        // first message "Morning..." is short
        QQuickItem *first = rowAt(0);
        QVERIFY(first);
        QQuickItem *b = bubbleOf(first);
        QVERIFY(b);
        QVERIFY2(b->width() < 260, qPrintable(QString("width=%1").arg(b->width())));
    }
    void a_long_one_stops_at_560()
    {
        m_win->resize(1600, 900);
        openChannel(u"ch-alpha"_s); // has long_text message
        QQuickItem *longRow = nullptr;
        for (QQuickItem *r : rows()) {
            if (r->property("own").toBool() == false && bubbleOf(r) && bubbleOf(r)->width() > 300)
                longRow = r;
        }
        QVERIFY(longRow);
        QQuickItem *b = bubbleOf(longRow);
        QVERIFY2(qAbs(b->width() - 560) <= 6, qPrintable(QString("width=%1").arg(b->width())));
    }
    void at_290_on_a_phone()
    {
        m_win->resize(390, 800);
        openChannel(u"ch-alpha"_s);
        QQuickItem *longRow = nullptr;
        for (QQuickItem *r : rows()) {
            QQuickItem *b = bubbleOf(r);
            if (b && b->width() > 200) { longRow = r; break; }
        }
        QVERIFY(longRow);
        QQuickItem *b = bubbleOf(longRow);
        QVERIFY2(qAbs(b->width() - 290) <= 8, qPrintable(QString("width=%1").arg(b->width())));
    }
    void the_avatar_is_beside_the_last_bubble_of_a_run_and_only_there()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        // ch-general seed: m2 and m3 are alpha,agent consecutive (a run), m4 is beta, m6 alpha
        // Find rows by author
        QList<QQuickItem *> alphaRows;
        for (QQuickItem *r : rows()) {
            const QString author = r->property("model").toMap().value("authorId").toString();
            const bool own = r->property("own").toBool();
            if (!own && author == u"alpha"_s)
                alphaRows << r;
        }
        QVERIFY(alphaRows.size() >= 2);
        // last of first alpha run is alphaRows[1] (m3), first is alphaRows[0] (m2)
        auto hasAvatar = [](QQuickItem *row) {
            const auto avatars = row->findChildren<QQuickItem *>();
            for (QQuickItem *c : avatars) {
                // Avatar has filled property and size ~32 and visible
                if (c->inherits("QQuickRectangle") && qAbs(c->width() - 32) < 1 && c->isVisible()) {
                    // heuristic: Avatar.qml root Rectangle
                    if (c->property("filled").isValid() && c->property("filled").toBool())
                        return c;
                }
            }
            return (QQuickItem *)nullptr;
        };
        QQuickItem *a0 = hasAvatar(alphaRows[0]);
        QQuickItem *a1 = hasAvatar(alphaRows[1]);
        QVERIFY2(!a0, "avatar should not be on first of run");
        QVERIFY2(a1, "avatar should be on last of run");
        // foot level with bubble foot
        QQuickItem *b1 = bubbleOf(alphaRows[1]);
        QVERIFY(b1);
        const qreal avatarBottom = sceneY(a1) + a1->height();
        const qreal bubbleBottom = sceneY(b1) + b1->height();
        QVERIFY2(qAbs(avatarBottom - bubbleBottom) <= 4, qPrintable(QString("avatarBottom=%1 bubbleBottom=%2").arg(avatarBottom).arg(bubbleBottom)));
    }
    void name_and_time_once_per_run()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        // find two alpha run rows (m2,m3)
        QList<QQuickItem *> alphaRows;
        for (QQuickItem *r : rows()) {
            const QString author = r->property("model").toMap().value("authorId").toString();
            if (!r->property("own").toBool() && author == u"alpha"_s)
                alphaRows << r;
        }
        QVERIFY(alphaRows.size() >= 2);
        // heuristic: first row of run has visible name text "Alpha" near top; second not
        auto hasName = [](QQuickItem *row) {
            const auto texts = row->findChildren<QQuickItem *>();
            for (QQuickItem *t : texts) {
                if (t->property("text").toString() == u"Alpha"_s && t->isVisible() && t->property("font").isValid()) {
                    QFont f = t->property("font").value<QFont>();
                    if (f.weight() == QFont::DemiBold && t->property("font").value<QFont>().pixelSize() == 12)
                        return true;
                }
            }
            return false;
        };
        QVERIFY2(hasName(alphaRows[0]), "first of run should show name");
        QVERIFY2(!hasName(alphaRows[1]), "second of run should not show name");
    }
    void the_new_line_is_still_there()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        QQuickItem *divider = nullptr;
        const auto all = m_win->contentItem()->findChildren<QQuickItem *>(u"newDivider"_s);
        for (QQuickItem *c : all)
            if (c->isVisible() && c->height() > 0) { divider = c; break; }
        QVERIFY2(divider, "newDivider not found");
        QVERIFY(divider->height() > 0);
    }
    void every_row_has_a_height()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        const auto rs = rows();
        QVERIFY(rs.size() > 0);
        for (QQuickItem *r : rs)
            QVERIFY2(r->height() > 0, "row has zero height");
    }
    void a_wide_table_scrolls_inside_the_bubble()
    {
        m_win->resize(1200, 900);
        // add a wide table message to ch-alpha
        const QString table = u"| a | b | c | d | e | f | g | h | i | j | k | l |\n|---|---|---|---|---|---|---|---|---|---|---|---|\n| 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |"_s;
        m_fake->post("/__fake/chat", QJsonObject{{u"add_message"_s, QJsonObject{{u"channel_id"_s, u"ch-alpha"_s}, {u"author_id"_s, u"alpha"_s}, {u"author_type"_s, u"agent"_s}, {u"content"_s, table}}}});
        m_engine->openChannel(u"ch-build"_s); // switch away
        QVERIFY(waitFor([&] { return !m_engine->messagesLoading(); }));
        openChannel(u"ch-alpha"_s);
        // find a bubble containing a flickable with contentWidth > width
        bool found = false;
        for (QQuickItem *r : rows()) {
            QQuickItem *b = bubbleOf(r);
            if (!b) continue;
            const auto flicks = b->findChildren<QQuickItem *>();
            for (QQuickItem *f : flicks) {
                if (f->inherits("QQuickFlickable") && f->property("contentWidth").toReal() > f->width() + 2) {
                    found = true;
                    // bubble must still be within limit
                    QVERIFY2(b->width() <= 570, qPrintable(QString("bubble width=%1").arg(b->width())));
                }
            }
        }
        QVERIFY2(found, "no horizontally scrollable table found inside bubble");
    }
    void a_failed_message_offers_retry_and_discard()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        m_engine->send(u"hello"_s);
        QVERIFY(waitFor([&] { return m_engine->messageModel()->count() > 0; }));
        // Force fail by making next send fail? easier: set failed via fake or use engine API.
        // Use add_message not possible for local; instead simulate: find last own row and look for buttons when failed.
        // Create a failed message through engine: fail_send then send
        m_fake->post("/__fake/chat", QJsonObject{{u"fail_send"_s, u"boom"_s}});
        m_engine->send(u"boom"_s);
        QVERIFY(waitFor([&] {
            for (QQuickItem *r : rows()) {
                const auto retries = r->findChildren<QQuickItem *>(u"retrySend"_s);
                for (QQuickItem *btn : retries)
                    if (btn->isVisible()) return true;
            }
            return false;
        }));
        bool sawRetry = false, sawDiscard = false;
        for (QQuickItem *r : rows()) {
            for (QQuickItem *btn : r->findChildren<QQuickItem *>(u"retrySend"_s))
                if (btn->isVisible()) sawRetry = true;
            for (QQuickItem *btn : r->findChildren<QQuickItem *>(u"discardSend"_s))
                if (btn->isVisible()) sawDiscard = true;
        }
        QVERIFY(sawRetry);
        QVERIFY(sawDiscard);
        m_fake->post("/__fake/chat", QJsonObject{{u"fail_send"_s, QString()}});
    }
    void the_copy_button_can_be_reached_with_tab_and_copies()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        QQuickItem *target = nullptr;
        for (QQuickItem *r : rows()) {
            if (r->property("deleted").toBool()) continue;
            QQuickItem *b = bubbleOf(r);
            if (!b) continue;
            target = r->findChild<QQuickItem *>(u"copyMessage"_s);
            if (target) break;
        }
        QVERIFY(target);
        // should be focusable (enabled true)
        QVERIFY(target->property("enabled").toBool());
        target->forceActiveFocus();
        QVERIFY(waitFor([&] { return target->hasActiveFocus(); }));
        QVERIFY2(target->opacity() > 0.5, "copy button should be visible when focused");
        QGuiApplication::clipboard()->clear();
        QMetaObject::invokeMethod(target, "clicked");
        QVERIFY(waitFor([&] { return !QGuiApplication::clipboard()->text().isEmpty(); }));
    }
    void no_qml_warnings_on_the_page()
    {
        QTest::failOnWarning(QRegularExpression(u"binding loop|Unable to assign|undefined"_s));
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        openChannel(u"ch-alpha"_s);
        openChannel(u"ch-build"_s);
        QTest::qWait(500);
    }
};

QTEST_MAIN(TstBubbleLook)
#include "tst_bubble_look.moc"

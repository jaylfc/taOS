// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: bubble layout and look (tsk-kify2j).
#include "apphost.h"
#include "chatengine.h"
#include "touchwalk.h"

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
        // The rows stand in the ListView's contentItem; they are not its QObject children.
        const auto *content = m_view->property("contentItem").value<QQuickItem *>();
        for (QQuickItem *c : content->childItems()) {
            if (c->objectName() == u"messageRow"_s && c->isVisible())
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
    // A Loader's item is a visual child, not a QObject child, so findChildren misses it.
    QQuickItem *visibleTextWith(QQuickItem *scope, const QString &needle) const
    {
        return findItem(scope, [&](QQuickItem *t) {
            return t->isVisible() && t->property("text").toString().contains(needle);
        });
    }
    QString authorIdOf(QQuickItem *row) const
    {
        if (!row || !m_engine)
            return {};
        const int idx = row->property("index").toInt();
        auto *model = m_engine->messageModel();
        if (!model || idx < 0 || idx >= model->rowCount())
            return {};
        return model->data(model->index(idx), MessageModel::AuthorIdRole).toString();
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

    void loadWindow(bool phone)
    {
        if (phone)
            qputenv("TAOS_PHONE_CHROME", "1");
        else
            qunsetenv("TAOS_PHONE_CHROME");
        m_win = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(m_win);
        if (phone)
            touch::toPhone(m_win);
        m_engine = m_win->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->live(); }));
        m_view = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"transcript"_s; });
        QVERIFY(m_view);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        QVERIFY(m_host->waitSignedIn());
        loadWindow(false);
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
        QVERIFY2(qAbs((sceneX(ob) + ob->width()) - (rightEdge - 36)) <= 3, qPrintable(QStringLiteral("own right=%1 expected=%2").arg(sceneX(ob)+ob->width()).arg(rightEdge-36)));
        // other's bubble left edge is 36 + avatar(32) + gap(10) = 78 from transcript left
        QVERIFY2(qAbs(sceneX(tb) - (sceneX(m_view) + 36 + 42)) <= 4, qPrintable(QStringLiteral("other left=%1 expected=%2").arg(sceneX(tb)).arg(sceneX(m_view)+78)));
    }
    void a_short_text_gives_a_narrow_bubble()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        // "Shipping tonight" is a short one-line message.
        QQuickItem *row = nullptr;
        QQuickItem *line = nullptr;
        for (QQuickItem *r : rows()) {
            QQuickItem *t = visibleTextWith(r, u"Shipping tonight"_s);
            if (t) {
                row = r;
                line = t;
                break;
            }
        }
        QVERIFY(row);
        QVERIFY(line);
        QQuickItem *b = bubbleOf(row);
        QVERIFY(b);
        QVERIFY2(b->width() > 44 && b->width() < 200, qPrintable(QStringLiteral("width=%1").arg(b->width())));
        // Item 0: the space above and below the words of a one-line message differs by at most 1 px.
        const qreal bTop = sceneY(b);
        const qreal bBottom = bTop + b->height();
        const qreal tTop = sceneY(line);
        const qreal tBottom = tTop + line->height();
        const qreal above = tTop - bTop;
        const qreal below = bBottom - tBottom;
        QVERIFY2(above >= 8 && below >= 8 && qAbs(above - below) <= 1.0,
                 qPrintable(QStringLiteral("above=%1 below=%2 bubbleH=%3 textH=%4").arg(above).arg(below).arg(b->height()).arg(line->height())));
    }
    void a_long_one_stops_at_560()
    {
        m_win->resize(1600, 900);
        openChannel(u"ch-alpha"_s); // has long_text message
        qreal widest = 0;
        QQuickItem *tallest = nullptr;
        qreal tallH = 0;
        for (QQuickItem *r : rows()) {
            QQuickItem *b = bubbleOf(r);
            if (!b)
                continue;
            if (b->width() > widest)
                widest = b->width();
            if (!r->property("own").toBool() && b->height() > tallH) {
                tallH = b->height();
                tallest = b;
            }
        }
        QVERIFY(tallest);
        // Forty short lines: as wide as one line, under the cap. A part that
        // lays out lines of its own (the tool) still reaches 560, and nothing passes it.
        QVERIFY2(tallest->width() > 280 && tallest->width() < 420, qPrintable(QStringLiteral("tall=%1").arg(tallest->width())));
        QVERIFY2(qAbs(widest - 560) <= 6, qPrintable(QStringLiteral("widest=%1").arg(widest)));
    }
    void at_290_on_a_phone()
    {
        auto restoreDesktop = qScopeGuard([this] { loadWindow(false); });
        loadWindow(true);
        openChannel(u"ch-alpha"_s);
        QVERIFY(m_view->isVisible());
        QQuickItem *full = nullptr;
        qreal widest = 0;
        for (QQuickItem *r : rows()) {
            QVERIFY2(r->property("phone").toBool(), "row must be in phone mode under touch::toPhone");
            QQuickItem *b = bubbleOf(r);
            if (!b || r->property("own").toBool())
                continue;
            if (b->width() > widest) {
                widest = b->width();
                full = b;
            }
        }
        QVERIFY(full);
        QVERIFY2(qAbs(full->width() - 290) <= 6, qPrintable(QStringLiteral("phone bubble width=%1 expected~290").arg(full->width())));
    }
    void the_avatar_is_beside_the_last_bubble_of_a_run_and_only_there()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        // ch-general seed: m2 and m3 are alpha,agent consecutive (a run), m4 is beta, m6 alpha
        // Find rows by author
        QList<QQuickItem *> alphaRows;
        for (QQuickItem *r : rows()) {
            const QString author = authorIdOf(r);
            const bool own = r->property("own").toBool();
            if (!own && author == u"alpha"_s)
                alphaRows << r;
        }
        QVERIFY(alphaRows.size() >= 2);
        // last of first alpha run is alphaRows[1] (m3), first is alphaRows[0] (m2)
        auto hasAvatar = [](QQuickItem *row) {
            return findItem(row, [](QQuickItem *c) {
                return c->inherits("QQuickRectangle") && qAbs(c->width() - 32) < 1 && c->isVisible()
                    && c->property("filled").isValid() && c->property("filled").toBool();
            });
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
        QVERIFY2(qAbs(avatarBottom - bubbleBottom) <= 4, qPrintable(QStringLiteral("avatarBottom=%1 bubbleBottom=%2").arg(avatarBottom).arg(bubbleBottom)));
    }
    void name_and_time_once_per_run()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        // find two alpha run rows (m2,m3)
        QList<QQuickItem *> alphaRows;
        for (QQuickItem *r : rows()) {
            const QString author = authorIdOf(r);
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
        // Re-seed while another channel is open so ch-general is opened with unread messages freshly.
        openChannel(u"ch-build"_s);
        m_fake->post("/__fake/chat", QJsonObject{{u"seed"_s, true}});
        m_engine->refresh();
        QVERIFY(waitFor([&] {
            for (const auto &row : m_engine->channelModel()->rows())
                if (row.id == u"ch-general"_s && row.unread >= 2)
                    return true;
            return false;
        }));
        openChannel(u"ch-general"_s);
        QQuickItem *divider = nullptr;
        for (QQuickItem *r : rows()) {
            QQuickItem *d = findItem(r, [](QQuickItem *i) { return i->objectName() == u"newDivider"_s; });
            if (d && d->isVisible() && d->height() > 0) {
                divider = d;
                break;
            }
        }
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
        // Long cells, so the table is wider than the bubble cap and has to scroll.
        const QString table = u"| sample-name | wavelength-nm | keeper | spectrometer | calibration | integration | aperture | filter-band | gain-level | offset-value | temperature | humidity |\n|---|---|---|---|---|---|---|---|---|---|---|---|\n| baseline-reading | 450 | alpha | lab-north | daily-span | 240-ms | f/2.8 | open | high | zero | 21c | 40-percent |"_s;
        m_fake->post("/__fake/chat", QJsonObject{{u"add_message"_s, QJsonObject{{u"channel_id"_s, u"ch-alpha"_s}, {u"author_id"_s, u"alpha"_s}, {u"author_type"_s, u"agent"_s}, {u"content"_s, table}}}});
        m_engine->openChannel(u"ch-build"_s); // switch away
        QVERIFY(waitFor([&] { return !m_engine->messagesLoading(); }));
        openChannel(u"ch-alpha"_s);
        // find a bubble containing a flickable with contentWidth > width
        bool found = false;
        for (QQuickItem *r : rows()) {
            QQuickItem *b = bubbleOf(r);
            if (!b)
                continue;
            QQuickItem *f = findItem(b, [](QQuickItem *i) {
                return i->isVisible() && i->inherits("QQuickFlickable")
                    && i->property("contentWidth").toReal() > i->width() + 2;
            });
            if (!f)
                continue;
            found = true;
            // bubble must still be within limit
            QVERIFY2(b->width() <= 570, qPrintable(QStringLiteral("bubble width=%1").arg(b->width())));
        }
        QVERIFY2(found, "no horizontally scrollable table found inside bubble");
    }
    void a_message_of_parts_only_is_not_narrow()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-alpha"_s);
        QQuickItem *row = nullptr;
        QQuickItem *plan = nullptr;
        for (QQuickItem *r : rows()) {
            QQuickItem *t = visibleTextWith(r, u"Here is the plan"_s);
            if (!t)
                continue;
            row = r;
            plan = t;
            break;
        }
        QVERIFY(plan);
        QQuickItem *b = bubbleOf(row);
        QVERIFY(b);
        // Empty content used to fall back to about 90px, and the list broke into a few letters a line.
        QVERIFY2(b->width() > 480, qPrintable(QStringLiteral("width=%1").arg(b->width())));
        QVERIFY2(plan->implicitHeight() < 160, qPrintable(QStringLiteral("h=%1 w=%2").arg(plan->implicitHeight()).arg(plan->width())));
    }
    void a_small_table_breaks_no_word()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-alpha"_s);
        QQuickItem *row = nullptr;
        QQuickItem *cell = nullptr;
        for (QQuickItem *r : rows()) {
            QQuickItem *t = visibleTextWith(r, u"owner"_s);
            if (!t || !t->property("text").toString().contains(u"<table"_s))
                continue;
            row = r;
            cell = t;
            break;
        }
        QVERIFY(cell);
        QQuickItem *b = bubbleOf(row);
        QVERIFY(b);
        // A broken "owner" adds a line and the table jumps from about 80 to about 130.
        QVERIFY2(cell->implicitHeight() < 100, qPrintable(QStringLiteral("h=%1").arg(cell->implicitHeight())));
        QVERIFY2(b->width() > 120 && b->width() < 280, qPrintable(QStringLiteral("width=%1").arg(b->width())));
    }
    void a_line_with_a_link_is_as_wide_as_its_words()
    {
        m_win->resize(1600, 900);
        openChannel(u"ch-general"_s);
        QQuickItem *row = nullptr;
        QQuickItem *line = nullptr;
        for (QQuickItem *r : rows()) {
            QQuickItem *t = visibleTextWith(r, u"example.org/board"_s);
            if (!t)
                continue;
            row = r;
            line = t;
            break;
        }
        QVERIFY(line);
        QQuickItem *b = bubbleOf(row);
        QVERIFY(b);
        // The address in the markdown would hit the 560 cap. The words "the board" do not.
        QVERIFY2(line->implicitHeight() < 40, qPrintable(QStringLiteral("h=%1").arg(line->implicitHeight())));
        QVERIFY2(b->width() > 360 && b->width() < 480, qPrintable(QStringLiteral("width=%1").arg(b->width())));
    }
    void short_code_is_not_cut()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        QQuickItem *code = nullptr;
        for (QQuickItem *r : rows()) {
            code = visibleTextWith(r, u"git tag -a v1.0.0b9 -m beta"_s);
            if (code)
                break;
        }
        QVERIFY(code);
        // Flickable reparents its text onto the content item.
        QQuickItem *flick = code;
        while (flick && !flick->inherits("QQuickFlickable"))
            flick = flick->parentItem();
        QVERIFY(flick);
        const qreal content = flick->property("contentWidth").toReal();
        QVERIFY2(content > 0 && content <= flick->width() + 1,
                 qPrintable(QStringLiteral("content=%1 width=%2").arg(content).arg(flick->width())));
    }
    void a_failed_message_offers_retry_and_discard()
    {
        const QString shotDir = qEnvironmentVariable("TAOS_FAILED_SHOT_DIR");
        auto checkFailed = [&](bool phone, const QSize &size, const QString &shotName) {
            if (phone)
                loadWindow(true);
            m_win->resize(size);
            openChannel(u"ch-general"_s);
            // Fail a very short own message so status + Retry + Discard are wider than the bubble.
            m_fake->post("/__fake/chat", QJsonObject{{u"fail_send"_s, u"ok"_s}});
            auto clearFail = qScopeGuard([&] { m_fake->post("/__fake/chat", QJsonObject{{u"fail_send"_s, QString()}}); });
            m_engine->send(u"ok"_s);
            QQuickItem *failedRow = nullptr;
            QQuickItem *retryBtn = nullptr;
            QQuickItem *discardBtn = nullptr;
            QVERIFY(waitFor([&] {
                for (QQuickItem *r : rows()) {
                    QQuickItem *rt = findItem(r, [](QQuickItem *i) { return i->objectName() == u"retrySend"_s && i->isVisible(); });
                    QQuickItem *ds = findItem(r, [](QQuickItem *i) { return i->objectName() == u"discardSend"_s && i->isVisible(); });
                    if (rt && ds) {
                        failedRow = r;
                        retryBtn = rt;
                        discardBtn = ds;
                        return true;
                    }
                }
                return false;
            }));
            QTest::qWait(200);
            QVERIFY(failedRow->property("own").toBool());
            QQuickItem *errText = findItem(failedRow, [](QQuickItem *i) { return i->objectName() == u"sendErrorText"_s && i->isVisible(); });
            QQuickItem *b = bubbleOf(failedRow);
            QVERIFY(errText);
            QVERIFY(b);
            const qreal paneLeft = sceneX(m_view);
            const qreal paneRight = paneLeft + m_view->width();
            for (QQuickItem *it : {b, errText, retryBtn, discardBtn}) {
                const qreal l = sceneX(it);
                const qreal r = l + it->width();
                QVERIFY2(l >= paneLeft - 0.5 && r <= paneRight + 0.5,
                         qPrintable(QStringLiteral("%1 (%2..%3) leaves pane (%4..%5)")
                                        .arg(it->objectName()).arg(l).arg(r).arg(paneLeft).arg(paneRight)));
            }
            // Discard stands at the right, aligned with the own bubble's right edge.
            const qreal bubbleRight = sceneX(b) + b->width();
            const qreal discardRight = sceneX(discardBtn) + discardBtn->width();
            QVERIFY2(qAbs(discardRight - bubbleRight) <= 4,
                     qPrintable(QStringLiteral("discardRight=%1 bubbleRight=%2").arg(discardRight).arg(bubbleRight)));
            if (!shotDir.isEmpty())
                m_win->grabWindow().save(shotDir + u"/"_s + shotName);
        };
        auto restoreDesktop = qScopeGuard([this] { loadWindow(false); });
        checkFailed(false, QSize(1000, 680), u"failed-send-desktop.png"_s);
        checkFailed(true, QSize(390, 844), u"failed-send-phone.png"_s);
    }
    void the_copy_button_can_be_reached_with_tab_and_copies()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        m_win->requestActivate();
        QVERIFY(waitFor([&] { return m_win->isActive(); }));
        QQuickItem *reached = nullptr;
        for (int i = 0; i < 80; ++i) {
            QTest::keyClick(m_win, Qt::Key_Tab);
            QQuickItem *focused = m_win->activeFocusItem();
            if (focused && focused->objectName() == u"copyMessage"_s) {
                reached = focused;
                break;
            }
        }
        QVERIFY2(reached, "real Tab presses never reached any copyMessage button");
        QVERIFY2(reached->opacity() > 0.5, "copy button should be visible when focused");
        QGuiApplication::clipboard()->clear();
        QTest::keyClick(m_win, Qt::Key_Space);
        QVERIFY(waitFor([&] { return !QGuiApplication::clipboard()->text().isEmpty(); }));
    }
    void own_message_parts_mark_on_accent()
    {
        m_win->resize(1200, 900);
        openChannel(u"ch-general"_s);
        bool sawOwn = false;
        bool sawOther = false;
        for (QQuickItem *r : rows()) {
            if (r->property("deleted").toBool())
                continue;
            QQuickItem *parts = findItem(r, [](QQuickItem *i) { return i->property("onAccent").isValid(); });
            if (!parts)
                continue;
            const bool own = r->property("own").toBool();
            QCOMPARE(parts->property("onAccent").toBool(), own);
            if (own) sawOwn = true;
            else sawOther = true;
        }
        QVERIFY(sawOwn);
        QVERIFY(sawOther);
    }
    void nothing_in_the_transcript_draws_above_its_top_edge()
    {
        // In a phone window on ch-alpha, the earlier message with a Thinking disclosure arrow
        // is scrolled above the top of the transcript. No visible Shape glyph in the transcript
        // may stand above the transcript's top edge (which would paint over the header/back button).
        auto restoreDesktop = qScopeGuard([this] { loadWindow(false); });
        loadWindow(true);
        m_win->resize(390, 844);
        openChannel(u"ch-alpha"_s);
        QVERIFY(m_view->isVisible());
        const qreal viewTop = sceneY(m_view);
        const qreal viewBottom = viewTop + m_view->height();
        int hiddenAbove = 0;
        const auto *content = m_view->property("contentItem").value<QQuickItem *>();
        QVERIFY(content);
        const auto shapes = findItems(const_cast<QQuickItem *>(content), [](QQuickItem *i) {
            return i->inherits("QQuickShape");
        });
        for (QQuickItem *s : shapes) {
            const qreal top = sceneY(s);
            const qreal bottom = top + s->height() * s->scale();
            if (top < viewTop - 1.0) {
                QVERIFY2(!s->isVisible(),
                         qPrintable(QStringLiteral("Shape at %1..%2 is still visible above transcript top %3")
                                        .arg(top).arg(bottom).arg(viewTop)));
                ++hiddenAbove;
            } else if (bottom > viewBottom + 1.0) {
                QVERIFY2(!s->isVisible(),
                         qPrintable(QStringLiteral("Shape at %1..%2 is still visible below transcript bottom %3")
                                        .arg(top).arg(bottom).arg(viewBottom)));
            }
        }
        QVERIFY2(hiddenAbove > 0, "expected at least one scrolled-above Shape (e.g. Thinking arrow) to be hidden");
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

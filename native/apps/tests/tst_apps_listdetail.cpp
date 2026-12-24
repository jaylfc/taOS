// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDir>
#include <QQuickItem>
#include <QSignalSpy>
#include <QtTest>

#include "kitprobe.h"

using namespace Qt::StringLiterals;

namespace {

QQuickItem *findItem(QQuickItem *root, const std::function<bool(QQuickItem *)> &pred)
{
    if (!root)
        return nullptr;
    if (pred(root))
        return root;
    const auto kids = root->childItems();
    for (QQuickItem *c : kids)
        if (QQuickItem *hit = findItem(c, pred))
            return hit;
    return nullptr;
}

QQuickItem *itemNamed(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}

QList<QQuickItem *> visibleItems(QQuickItem *root)
{
    QList<QQuickItem *> out;
    if (!root)
        return out;
    const auto kids = root->childItems();
    for (QQuickItem *c : kids) {
        if (c->isVisible() && c->width() > 0 && c->height() > 0)
            out << c;
        out << visibleItems(c);
    }
    return out;
}

bool rightEdgesInside(QQuickWindow *w)
{
    const qreal winW = w->width();
    const auto all = visibleItems(w->contentItem());
    for (QQuickItem *it : all) {
        const QPointF topLeft = it->mapToScene(QPointF(0, 0));
        const qreal right = topLeft.x() + it->width();
        if (right > winW + 1.0)
            return false;
    }
    return true;
}

} // namespace

class TstAppsListDetail : public QObject
{
    Q_OBJECT

    std::unique_ptr<QQuickWindow> makeWindow(KitProbe &k, int w, int h)
    {
        const QString body = QStringLiteral(
            "Rectangle {\n"
            "  anchors.fill: parent\n"
            "  color: Look.ground\n"
            "  ListDetail {\n"
            "    id: ld\n"
            "    objectName: \"ld\"\n"
            "    anchors.fill: parent\n"
            "    detailOpen: true\n"
            "    detailTitle: \"Detail title\"\n"
            "    list: Component {\n"
            "      Rectangle {\n"
            "        objectName: \"listPane\"\n"
            "        color: \"transparent\"\n"
            "        TaosButton {\n"
            "          id: listBtn\n"
            "          objectName: \"listBtn\"\n"
            "          text: \"Item\"\n"
            "          x: 8; y: 8; width: 120; height: 44\n"
            "        }\n"
            "      }\n"
            "    }\n"
            "    detail: Component {\n"
            "      Rectangle {\n"
            "        objectName: \"detailPane\"\n"
            "        color: \"transparent\"\n"
            "        TaosField {\n"
            "          id: detailField\n"
            "          objectName: \"detailField\"\n"
            "          text: \"keep me\"\n"
            "          x: 8; y: 60; width: 160; height: 44\n"
            "        }\n"
            "      }\n"
            "    }\n"
            "  }\n"
            "  function triggerBack() { ld.backRequested() }\n"
            "}\n");
        auto win = k.window(w, h, body);
        return win;
    }

private Q_SLOTS:
    void wideShowsBothPanesAndListIs320()
    {
        KitProbe k;
        auto win = makeWindow(k, 1440, 900);
        QVERIFY2(win, "window");
        auto *ld = itemNamed(win.get(), u"ld"_s);
        QVERIFY2(ld, "ListDetail loaded");
        auto *listPane = itemNamed(win.get(), u"listPane"_s);
        auto *detailPane = itemNamed(win.get(), u"detailPane"_s);
        QVERIFY2(listPane, "list pane visible");
        QVERIFY2(detailPane, "detail pane visible");
        QVERIFY(listPane->isVisible());
        QVERIFY(detailPane->isVisible());
        QCOMPARE(qRound(listPane->width()), 320);
        // panes side by side: detail starts at or after list right edge
        const qreal listRight = listPane->mapToScene(QPointF(listPane->width(), 0)).x();
        const qreal detailLeft = detailPane->mapToScene(QPointF(0, 0)).x();
        QVERIFY2(detailLeft >= listRight - 1.0, "detail should be beside list");
        QVERIFY2(rightEdgesInside(win.get()), "all visible items inside window right edge");

        QDir().mkpath(QDir::homePath() + u"/.taos-team/native/shots/tsk-6zigvx"_s);
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        win->grabWindow().save(QDir::homePath() + u"/.taos-team/native/shots/tsk-6zigvx/listdetail-1440x900-"_s + variant + u".png"_s);
    }

    void compactShowsOnePaneAtATimeWithBackHeader()
    {
        KitProbe k;
        auto win = makeWindow(k, 412, 915);
        QVERIFY2(win, "window");
        auto *ld = itemNamed(win.get(), u"ld"_s);
        QVERIFY2(ld, "ListDetail loaded");
        auto *listPane = itemNamed(win.get(), u"listPane"_s);
        auto *detailPane = itemNamed(win.get(), u"detailPane"_s);
        QVERIFY2(detailPane, "detail pane exists");
        QVERIFY(detailPane->isVisible());
        // compact with detail open: list hidden, detail full width
        if (listPane)
            QVERIFY2(!listPane->isVisible(), "list should be hidden when detail open on compact");
        const qreal detailW = detailPane->width();
        QVERIFY2(detailW >= 400 && detailW <= 412, qPrintable(u"detail full width: %1"_s.arg(detailW)));

        // back control at top left and title
        auto *backBtn = itemNamed(win.get(), u"backButton"_s);
        QVERIFY2(backBtn, "back control exists");
        QVERIFY(backBtn->isVisible());
        const QPointF backPos = backBtn->mapToScene(QPointF(0, 0));
        QVERIFY2(backPos.x() >= 0 && backPos.x() < 60, "back control near left");
        QVERIFY2(backPos.y() >= 0 && backPos.y() < 80, "back control near top");
        QVERIFY2(backBtn->height() >= 44, "back control at least 44px high");

        // title visible
        bool foundTitle = false;
        const auto all = visibleItems(win->contentItem());
        for (QQuickItem *it : all) {
            if (it->property("text").toString() == u"Detail title"_s) {
                foundTitle = true;
                break;
            }
        }
        QVERIFY2(foundTitle, "detail title visible");

        QVERIFY2(rightEdgesInside(win.get()), "all visible items inside window right edge");

        QDir().mkpath(QDir::homePath() + u"/.taos-team/native/shots/tsk-6zigvx"_s);
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        win->grabWindow().save(QDir::homePath() + u"/.taos-team/native/shots/tsk-6zigvx/listdetail-412x915-"_s + variant + u".png"_s);
    }

    void backSignalsFocusReturnAndResizeKeepsText()
    {
        KitProbe k;
        auto win = makeWindow(k, 1440, 900);
        QVERIFY(win);
        auto *ld = itemNamed(win.get(), u"ld"_s);
        QVERIFY(ld);

        QSignalSpy backSpy(ld, SIGNAL(backRequested()));
        QVERIFY(backSpy.isValid());

        // focus the list button then open detail flow: simulate focus return expectation
        auto *listBtn = itemNamed(win.get(), u"listBtn"_s);
        QVERIFY(listBtn);
        listBtn->forceActiveFocus();
        QVERIFY(listBtn->hasActiveFocus());

        // back control click emits backRequested
        // Switch to compact to expose back button
        win->setWidth(412);
        win->setHeight(915);
        QTest::qWait(50);
        auto *backBtn = itemNamed(win.get(), u"backButton"_s);
        QVERIFY2(backBtn, "back button exists in compact");
        QMetaObject::invokeMethod(backBtn, "clicked");
        QTRY_COMPARE(backSpy.count(), 1);

        // Escape emits backRequested
        QTest::keyClick(win.get(), Qt::Key_Escape);
        QTRY_COMPARE(backSpy.count(), 2);

        // Alt+Left emits backRequested
        QTest::keyClick(win.get(), Qt::Key_Left, Qt::AltModifier);
        QTRY_COMPARE(backSpy.count(), 3);

        // Back key emits backRequested
        QTest::keyClick(win.get(), Qt::Key_Back);
        QTRY_COMPARE(backSpy.count(), 4);

        // focus return: when detail closes, focus returns to item that had it
        // reopen detail at wide, focus detail field, then close detail
        win->setWidth(1440);
        win->setHeight(900);
        QTest::qWait(50);
        ld->setProperty("detailOpen", true);
        QTest::qWait(50);
        auto *detailField = itemNamed(win.get(), u"detailField"_s);
        QVERIFY(detailField);
        detailField->forceActiveFocus();
        QVERIFY(detailField->hasActiveFocus());
        // owner decides on close; simulate owner closing
        ld->setProperty("detailOpen", false);
        QTest::qWait(50);
        QVERIFY2(listBtn->hasActiveFocus(), "focus returns to list item that had it");

        // resize keeps detail text: open detail, type/change, resize wide->compact
        ld->setProperty("detailOpen", true);
        QTest::qWait(50);
        detailField = itemNamed(win.get(), u"detailField"_s);
        QVERIFY(detailField);
        detailField->setProperty("text", u"typed value"_s);
        QCOMPARE(detailField->property("text").toString(), u"typed value"_s);
        win->setWidth(412);
        win->setHeight(915);
        QTest::qWait(100);
        auto *detailFieldAfter = itemNamed(win.get(), u"detailField"_s);
        QVERIFY2(detailFieldAfter, "detail field still exists after resize");
        QCOMPARE(detailFieldAfter->property("text").toString(), u"typed value"_s);
    }
};

QTEST_MAIN(TstAppsListDetail)
#include "tst_apps_listdetail.moc"

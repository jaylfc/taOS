// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCoreApplication>
#include <QColor>
#include <QDir>
#include <QPointer>
#include <QQmlEngine>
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

class StubStyle : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool dark READ dark WRITE setDark NOTIFY changed)
    Q_PROPERTY(QColor ground READ ground NOTIFY changed)
    Q_PROPERTY(QColor text READ text NOTIFY changed)
    Q_PROPERTY(QColor textSecondary READ textSecondary NOTIFY changed)
    Q_PROPERTY(QColor textTertiary READ textTertiary NOTIFY changed)
    Q_PROPERTY(QColor accent READ accent NOTIFY changed)
    Q_PROPERTY(QColor warning READ warning NOTIFY changed)
    Q_PROPERTY(QColor danger READ danger NOTIFY changed)
    Q_PROPERTY(QColor stroke READ stroke NOTIFY changed)
    Q_PROPERTY(QColor surface READ surface NOTIFY changed)
    Q_PROPERTY(QColor raised READ raised NOTIFY changed)
    Q_PROPERTY(QColor hairline READ hairline NOTIFY changed)
    Q_PROPERTY(QColor accentText READ accentText NOTIFY changed)
    Q_PROPERTY(QColor ok READ ok NOTIFY changed)
    Q_PROPERTY(QColor series1 READ series1 NOTIFY changed)
    Q_PROPERTY(QColor series2 READ series2 NOTIFY changed)
    Q_PROPERTY(QColor selection READ selection NOTIFY changed)
    Q_PROPERTY(QColor focusRing READ focusRing NOTIFY changed)
    Q_PROPERTY(QColor live READ live NOTIFY changed)
    Q_PROPERTY(QColor track READ track NOTIFY changed)
    Q_PROPERTY(QColor scrollbar READ scrollbar NOTIFY changed)
    Q_PROPERTY(QColor glassTint READ glassTint NOTIFY changed)
    Q_PROPERTY(QColor glassStroke READ glassStroke NOTIFY changed)
    Q_PROPERTY(QColor glassVeil READ glassVeil NOTIFY changed)
    Q_PROPERTY(QColor glassHighlight READ glassHighlight NOTIFY changed)
    Q_PROPERTY(QColor scrim READ scrim NOTIFY changed)
    Q_PROPERTY(qreal blurRadius READ blurRadius NOTIFY changed)
    Q_PROPERTY(bool reduceMotion READ reduceMotion NOTIFY changed)
    Q_PROPERTY(QString windowButtons READ windowButtons NOTIFY changed)
public:
    explicit StubStyle(QObject *parent = nullptr) : QObject(parent) {}
    bool dark() const { return m_dark; }
    void setDark(bool v)
    {
        if (m_dark == v)
            return;
        m_dark = v;
        emit changed();
    }
    QColor ground() const { return m_dark ? QColor(QStringLiteral("#181A1F")) : QColor(QStringLiteral("#F6F7F9")); }
    QColor text() const { return m_dark ? QColor(QStringLiteral("#ECEEF2")) : QColor(QStringLiteral("#1A1D23")); }
    QColor textSecondary() const { return m_dark ? QColor(QStringLiteral("#A6ACB8")) : QColor(QStringLiteral("#5A6270")); }
    QColor textTertiary() const { return m_dark ? QColor(QStringLiteral("#A0A7B5")) : QColor(QStringLiteral("#6A7280")); }
    QColor accent() const { return m_dark ? QColor(QStringLiteral("#6EA8FE")) : QColor(QStringLiteral("#2F6FDB")); }
    QColor warning() const { return m_dark ? QColor(QStringLiteral("#E2B15B")) : QColor(QStringLiteral("#B07A1A")); }
    QColor danger() const { return m_dark ? QColor(QStringLiteral("#EB7B73")) : QColor(QStringLiteral("#C44A42")); }
    QColor stroke() const { return m_dark ? QColor(QStringLiteral("#14FFFFFF")) : QColor(QStringLiteral("#14000000")); }
    QColor surface() const { return m_dark ? QColor(QStringLiteral("#20232A")) : QColor(QStringLiteral("#FFFFFF")); }
    QColor raised() const { return m_dark ? QColor(QStringLiteral("#282C35")) : QColor(QStringLiteral("#ECEEF2")); }
    QColor hairline() const { return stroke(); }
    QColor accentText() const { return m_dark ? QColor(QStringLiteral("#111318")) : QColor(QStringLiteral("#FFFFFF")); }
    QColor ok() const { return m_dark ? QColor(QStringLiteral("#62C58E")) : QColor(QStringLiteral("#1E8E54")); }
    QColor series1() const { return accent(); }
    QColor series2() const { return m_dark ? QColor(QStringLiteral("#80ECEEF2")) : QColor(QStringLiteral("#801A1D23")); }
    QColor selection() const { return m_dark ? QColor(QStringLiteral("#296EA8FE")) : QColor(QStringLiteral("#292F6FDB")); }
    QColor focusRing() const { return accent(); }
    QColor live() const { return accent(); }
    QColor track() const { return m_dark ? QColor(QStringLiteral("#14ECEEF2")) : QColor(QStringLiteral("#141A1D23")); }
    QColor scrollbar() const { return m_dark ? QColor(QStringLiteral("#40ECEEF2")) : QColor(QStringLiteral("#401A1D23")); }
    QColor glassTint() const { return m_dark ? QColor(QStringLiteral("#8521242B")) : QColor(QStringLiteral("#85FFFFFF")); }
    QColor glassStroke() const { return m_dark ? QColor(QStringLiteral("#3DECEEF2")) : QColor(QStringLiteral("#3D1A1D23")); }
    QColor glassVeil() const { return m_dark ? QColor(QStringLiteral("#1CECEEF2")) : QColor(QStringLiteral("#40FFFFFF")); }
    QColor glassHighlight() const { return m_dark ? QColor(QStringLiteral("#38ECEEF2")) : QColor(QStringLiteral("#38FFFFFF")); }
    QColor scrim() const { return m_dark ? QColor(QStringLiteral("#59181A1F")) : QColor(QStringLiteral("#331A1D23")); }
    qreal blurRadius() const { return 64.0; }
    bool reduceMotion() const { return true; }
    QString windowButtons() const { return QStringLiteral("left"); }
signals:
    void changed();

private:
    bool m_dark = true;
};

void saveShots(QQuickWindow *win, StubStyle *style, const QString &baseName)
{
    const QString dir = qEnvironmentVariable("TAOS_LISTDETAIL_SHOTS");
    if (dir.isEmpty())
        return;
    QDir().mkpath(dir);
    style->setDark(true);
    QCoreApplication::processEvents();
    QTest::qWait(30);
    win->grabWindow().save(dir + u"/"_s + baseName + u"-dark.png"_s);
    style->setDark(false);
    QCoreApplication::processEvents();
    QTest::qWait(30);
    win->grabWindow().save(dir + u"/"_s + baseName + u"-light.png"_s);
    style->setDark(true);
    QCoreApplication::processEvents();
}

} // namespace

class TstAppsListDetail : public QObject
{
    Q_OBJECT

    std::unique_ptr<QQuickWindow> makeWindow(KitProbe &k, StubStyle *style, int w, int h)
    {
        k.ctx.setStyle(style);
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
            "        objectName: \"listContent\"\n"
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
            "      Flickable {\n"
            "        objectName: \"detailContent\"\n"
            "        contentWidth: width\n"
            "        contentHeight: 2000\n"
            "        clip: true\n"
            "        Rectangle {\n"
            "          width: parent.width\n"
            "          height: 2000\n"
            "          color: \"transparent\"\n"
            "          TaosField {\n"
            "            id: detailField\n"
            "            objectName: \"detailField\"\n"
            "            text: \"keep me\"\n"
            "            x: 8; y: 60; width: 160; height: 44\n"
            "          }\n"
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
        StubStyle style;
        KitProbe k;
        auto win = makeWindow(k, &style, 1440, 900);
        QVERIFY2(win, "window");
        auto *ld = itemNamed(win.get(), u"ld"_s);
        QVERIFY2(ld, "ListDetail loaded");
        auto *listPane = itemNamed(win.get(), u"listPane"_s);
        auto *detailPane = itemNamed(win.get(), u"detailPane"_s);
        auto *listContent = itemNamed(win.get(), u"listContent"_s);
        auto *detailContent = itemNamed(win.get(), u"detailContent"_s);
        QVERIFY2(listPane, "list pane visible");
        QVERIFY2(detailPane, "detail pane visible");
        QVERIFY2(listContent, "list content visible");
        QVERIFY2(detailContent, "detail content visible");
        QVERIFY(listPane->isVisible());
        QVERIFY(detailPane->isVisible());
        QVERIFY(listContent->isVisible());
        QVERIFY(detailContent->isVisible());
        QCOMPARE(qRound(listPane->width()), 320);
        // panes side by side: detail starts at or after list right edge
        const qreal listRight = listPane->mapToScene(QPointF(listPane->width(), 0)).x();
        const qreal detailLeft = detailPane->mapToScene(QPointF(0, 0)).x();
        QVERIFY2(detailLeft >= listRight - 1.0, "detail should be beside list");
        QVERIFY2(rightEdgesInside(win.get()), "all visible items inside window right edge");

        saveShots(win.get(), &style, u"listdetail-1440x900"_s);
    }

    void compactShowsOnePaneAtATimeWithBackHeader()
    {
        StubStyle style;
        KitProbe k;
        auto win = makeWindow(k, &style, 412, 915);
        QVERIFY2(win, "window");
        auto *ld = itemNamed(win.get(), u"ld"_s);
        QVERIFY2(ld, "ListDetail loaded");
        auto *listPane = itemNamed(win.get(), u"listPane"_s);
        auto *detailPane = itemNamed(win.get(), u"detailPane"_s);
        auto *detailContent = itemNamed(win.get(), u"detailContent"_s);
        QVERIFY2(detailPane, "detail pane exists");
        QVERIFY2(detailContent, "detail content exists");
        QVERIFY(detailPane->isVisible());
        QVERIFY(detailContent->isVisible());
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
        QVERIFY2(backBtn->height() >= 48, "back control at least 48px high");
        QVERIFY2(backBtn->width() >= 48, "back control at least 48px wide");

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

        saveShots(win.get(), &style, u"listdetail-412x915"_s);
    }

    void narrow_space_in_a_wide_window()
    {
        StubStyle style;
        KitProbe k;
        k.ctx.setStyle(&style);
        const QString body = QStringLiteral(
            "Rectangle {\n"
            "  width: 1440\n"
            "  height: 900\n"
            "  color: Look.ground\n"
            "  Item {\n"
            "    width: 500\n"
            "    height: 900\n"
            "    ListDetail {\n"
            "      id: ld\n"
            "      objectName: \"ld\"\n"
            "      anchors.fill: parent\n"
            "      detailOpen: true\n"
            "      detailTitle: \"Detail title\"\n"
            "      list: Component {\n"
            "        Rectangle { objectName: \"listContent\"; color: \"transparent\" }\n"
            "      }\n"
            "      detail: Component {\n"
            "        Rectangle { objectName: \"detailContent\"; color: \"transparent\" }\n"
            "      }\n"
            "    }\n"
            "  }\n"
            "}\n");
        auto win = k.window(1440, 900, body);
        QVERIFY2(win, "window");
        auto *ld = itemNamed(win.get(), u"ld"_s);
        QVERIFY2(ld, "ListDetail loaded");
        auto *listPane = itemNamed(win.get(), u"listPane"_s);
        auto *detailPane = itemNamed(win.get(), u"detailPane"_s);
        auto *listContent = itemNamed(win.get(), u"listContent"_s);
        auto *detailContent = itemNamed(win.get(), u"detailContent"_s);
        QVERIFY2(listPane && detailPane && listContent && detailContent, "panes and content exist");
        QVERIFY2(!listPane->isVisible(), "list pane hidden in narrow container");
        QVERIFY2(!listContent->isVisible(), "list content hidden in narrow container");
        QVERIFY(detailPane->isVisible());
        QVERIFY(detailContent->isVisible());
    }

    void the_same_rule_as_the_rest()
    {
        StubStyle style;
        KitProbe k;
        auto win719 = makeWindow(k, &style, 719, 900);
        QVERIFY2(win719, "window 719");
        auto *list719 = itemNamed(win719.get(), u"listPane"_s);
        auto *listContent719 = itemNamed(win719.get(), u"listContent"_s);
        QVERIFY2(list719 && listContent719, "list exists at 719");
        QVERIFY2(!list719->isVisible(), "one pane at 719");
        QVERIFY2(!listContent719->isVisible(), "one pane content at 719");

        auto win720 = makeWindow(k, &style, 720, 900);
        QVERIFY2(win720, "window 720");
        auto *list720 = itemNamed(win720.get(), u"listPane"_s);
        auto *detail720 = itemNamed(win720.get(), u"detailPane"_s);
        auto *listContent720 = itemNamed(win720.get(), u"listContent"_s);
        auto *detailContent720 = itemNamed(win720.get(), u"detailContent"_s);
        QVERIFY2(list720 && detail720 && listContent720 && detailContent720, "panes exist at 720");
        QVERIFY2(list720->isVisible(), "two panes at 720");
        QVERIFY2(detail720->isVisible(), "two panes at 720");
        QVERIFY2(listContent720->isVisible(), "list content visible at 720");
        QVERIFY2(detailContent720->isVisible(), "detail content visible at 720");
    }

    void a_line_between_the_panes()
    {
        StubStyle style;
        KitProbe k;
        auto win = makeWindow(k, &style, 1440, 900);
        QVERIFY2(win, "window");
        auto *listPane = itemNamed(win.get(), u"listPane"_s);
        QVERIFY2(listPane, "list pane exists");

        bool foundHairline = false;
        const auto kids = listPane->childItems();
        for (QQuickItem *child : kids) {
            const qreal right = child->x() + child->width();
            if (qRound(child->width()) == 1 && child->height() >= listPane->height() - 1
                && qAbs(right - listPane->width()) <= 1.0) {
                foundHairline = true;
                break;
            }
        }
        QVERIFY2(foundHairline, "1px hairline at right edge of list pane");
    }

    void the_line_stays_on_top_of_a_filled_list()
    {
        StubStyle style;
        KitProbe k;
        auto win = makeWindow(k, &style, 1440, 900);
        QVERIFY2(win, "window");
        auto *listContent = itemNamed(win.get(), u"listContent"_s);
        QVERIFY(listContent);
        listContent->setProperty("color", QColor(Qt::red));
        QTest::qWait(50);
        const QImage img = win->grabWindow();
        const qreal r = img.devicePixelRatio();
        QCOMPARE(img.pixelColor(qRound(310 * r), qRound(450 * r)), QColor(Qt::red));
        QVERIFY2(img.pixelColor(qRound(319 * r), qRound(450 * r)) != QColor(Qt::red), "the list covers the line");
    }

    void no_line_when_only_one_pane_shows()
    {
        StubStyle style;
        KitProbe k;
        auto win = makeWindow(k, &style, 412, 915);
        QVERIFY2(win, "window");
        auto *ld = itemNamed(win.get(), u"ld"_s);
        auto *line = itemNamed(win.get(), u"paneLine"_s);
        QVERIFY(ld && line);
        ld->setProperty("detailOpen", false);
        QVERIFY(itemNamed(win.get(), u"listPane"_s)->isVisible());
        QVERIFY2(!line->isVisible(), "a line at the edge of the screen");
    }

    void holding_return_goes_back_once()
    {
        StubStyle style;
        KitProbe k;
        auto win = makeWindow(k, &style, 412, 915);
        QVERIFY2(win, "window");
        auto *ld = itemNamed(win.get(), u"ld"_s);
        QVERIFY2(ld, "ListDetail loaded");
        auto *backBtn = itemNamed(win.get(), u"backButton"_s);
        QVERIFY2(backBtn, "back control exists");

        QSignalSpy backSpy(ld, SIGNAL(backRequested()));
        QVERIFY(backSpy.isValid());

        backBtn->forceActiveFocus();
        QVERIFY(backBtn->hasActiveFocus());

        QTest::keyClick(win.get(), Qt::Key_Return);
        QCOMPARE(backSpy.count(), 1);

        QKeyEvent press(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier, QString(), true, 1);
        press.setAccepted(false);
        QCoreApplication::sendEvent(win.get(), &press);
        QKeyEvent release(QEvent::KeyRelease, Qt::Key_Return, Qt::NoModifier, QString(), true, 1);
        release.setAccepted(false);
        QCoreApplication::sendEvent(win.get(), &release);

        QCOMPARE(backSpy.count(), 1);
    }

    void backSignalsFocusReturnAndResizeKeepsText()
    {
        StubStyle style;
        KitProbe k;
        auto win = makeWindow(k, &style, 1440, 900);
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
    }

    void resize_keeps_the_same_detail()
    {
        StubStyle style;
        KitProbe k;
        auto win = makeWindow(k, &style, 1440, 900);
        QVERIFY(win);
        auto *ld = itemNamed(win.get(), u"ld"_s);
        QVERIFY(ld);

        ld->setProperty("detailOpen", true);
        QTest::qWait(50);
        auto *detailContent = itemNamed(win.get(), u"detailContent"_s);
        QVERIFY2(detailContent, "detail content exists");
        auto *detailField = itemNamed(win.get(), u"detailField"_s);
        QVERIFY(detailField);
        detailField->setProperty("text", u"typed value"_s);
        QCOMPARE(detailField->property("text").toString(), u"typed value"_s);

        // Scroll detail before resize.
        detailContent->setProperty("contentY", 120);
        QTest::qWait(50);
        const qreal yBefore = detailContent->property("contentY").toReal();
        QVERIFY2(yBefore > 0.0, "detail scrolled before resize");

        QPointer<QQuickItem> detailPtr(detailContent);
        QPointer<QQuickItem> fieldPtr(detailField);

        win->setWidth(412);
        win->setHeight(915);
        QTest::qWait(100);

        QVERIFY2(!detailPtr.isNull(), "detail content object kept");
        QVERIFY2(!fieldPtr.isNull(), "detail field object kept");
        auto *detailContentAfter = itemNamed(win.get(), u"detailContent"_s);
        auto *detailFieldAfter = itemNamed(win.get(), u"detailField"_s);
        QCOMPARE(detailContentAfter, detailPtr.data());
        QCOMPARE(detailFieldAfter, fieldPtr.data());
        QCOMPARE(detailFieldAfter->property("text").toString(), u"typed value"_s);
        QCOMPARE(detailContentAfter->property("contentY").toReal(), yBefore);
    }
};

QTEST_MAIN(TstAppsListDetail)
#include "tst_apps_listdetail.moc"

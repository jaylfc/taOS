// SPDX-License-Identifier: AGPL-3.0-or-later
// ConfirmSheet in a real window: where it stands, where the focus starts, stays and returns, and what closes it.
#include <QColor>
#include <QDir>
#include <QQmlPropertyMap>
#include <QSignalSpy>
#include <QtTest>

#include "kitprobe.h"

using namespace Qt::StringLiterals;

class TstAppsConfirmSheet : public QObject
{
    Q_OBJECT

    std::unique_ptr<QQmlPropertyMap> style;
    std::unique_ptr<KitProbe> k;
    std::unique_ptr<QQuickWindow> win;
    QObject *sheet = nullptr;

    /// The colours of the taOS theme, dark or light.
    void colours(bool dark)
    {
        const std::tuple<const char *, const char *, const char *> all[] = {
            {"ground", "#181A1F", "#F6F7F9"}, {"surface", "#20232A", "#FFFFFF"}, {"raised", "#282C35", "#ECEEF2"},
            {"text", "#ECEEF2", "#1A1D23"}, {"textSecondary", "#A6ACB8", "#5A6270"}, {"textTertiary", "#A0A7B5", "#6A7280"},
            {"accent", "#6EA8FE", "#2F6FDB"}, {"accentText", "#111318", "#FFFFFF"}, {"focusRing", "#6EA8FE", "#2F6FDB"},
            {"danger", "#EB7B73", "#C44A42"}, {"hairline", "#14FFFFFF", "#14000000"}, {"stroke", "#14FFFFFF", "#14000000"},
            {"scrim", "#59181A1F", "#331A1D23"}, {"scrollbar", "#40ECEEF2", "#401A1D23"},
            {"warning", "#E2B15B", "#B07A1A"}, {"ok", "#62C58E", "#1E8E54"}, {"live", "#6EA8FE", "#2F6FDB"},
            {"series1", "#6EA8FE", "#2F6FDB"}, {"series2", "#80ECEEF2", "#801A1D23"}, {"selection", "#296EA8FE", "#292F6FDB"},
            {"track", "#14ECEEF2", "#141A1D23"}, {"glassTint", "#8521242B", "#85FFFFFF"}, {"glassStroke", "#3DECEEF2", "#3D1A1D23"},
            {"glassVeil", "#1CECEEF2", "#40FFFFFF"}, {"glassHighlight", "#38ECEEF2", "#38FFFFFF"}};
        style->insert(u"blurRadius"_s, 64.0);
        style->insert(u"reduceMotion"_s, true);
        style->insert(u"windowButtons"_s, u"left"_s);
        style->insert(u"dark"_s, dark);
        for (const auto &[name, d, l] : all)
            style->insert(QString::fromLatin1(name), QColor(QString::fromLatin1(dark ? d : l)));
    }
    /// A page with one button that opens the sheet, as an app has it. The sheet is declared deep in the page on purpose.
    bool open(int w, int h, const QString &extra = {})
    {
        win.reset();
        style = std::make_unique<QQmlPropertyMap>();
        colours(true);
        k = std::make_unique<KitProbe>();
        k->ctx.setStyle(style.get());
        win = k->window(w, h, QStringLiteral(
            "property alias sheet: cs\n"
            "Rectangle { anchors.fill: parent; color: Look.ground\n"
            "  Item { x: 40; y: 60; width: 200; height: 100\n"
            "    TaosButton { objectName: \"opener\"; text: \"Delete...\"; onClicked: cs.open() }\n"
            "    ConfirmSheet { id: cs; title: \"Delete 3 files?\"; detail: \"They go to the Trash.\"\n"
            "      confirmText: \"Delete\"; %1 } } }").arg(extra));
        if (!win)
            return false;
        win->requestActivate();
        if (!QTest::qWaitForWindowActive(win.get()))
            return false;
        sheet = win->property("sheet").value<QObject *>();
        item("opener")->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(win.get(), Qt::Key_Space);
        return sheet && QTest::qWaitFor([&] { return isOpen(); });
    }
    QQuickItem *item(const char *name) { return itemNamed(win->contentItem(), QString::fromLatin1(name)); }
    bool isOpen() { return sheet->property("opened").toBool(); }
    bool focused(const char *name)
    {
        QQuickItem *i = item(name);
        return i && i->hasActiveFocus();
    }
    QRectF box()
    {
        QQuickItem *b = item("confirmBox");
        return b->mapRectToScene(QRectF(0, 0, b->width(), b->height()));
    }
    void shot(const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_CONFIRMSHEET_SHOTS");
        if (dir.isEmpty())
            return;
        QDir().mkpath(dir);
        QTest::qWait(400); // the fade
        for (bool dark : {false, true}) {
            colours(dark);
            QTest::qWait(250);
            win->grabWindow().save(dir + u'/' + name + (dark ? u"-dark.png"_s : u"-light.png"_s));
        }
    }

private Q_SLOTS:
    void cleanup() { win.reset(); k.reset(); style.reset(); }

    void on_a_wide_window_it_is_a_dialog_in_the_middle()
    {
        QVERIFY(open(1440, 900));
        QCOMPARE(box().width(), 420.0);
        QVERIFY(qAbs(box().center().x() - 720) <= 1);
        QVERIFY(qAbs(box().center().y() - 450) <= 1);
        QVERIFY(focused("confirmAccept"));
        QVERIFY(item("confirmBox")->property("color").value<QColor>() != style->value(u"ground"_s).value<QColor>());
        shot(u"wide-normal"_s);
    }

    void on_a_narrow_window_it_is_a_sheet_at_the_bottom()
    {
        QVERIFY(open(412, 915));
        QCOMPARE(box().x(), 0.0);
        QCOMPARE(box().width(), 412.0);
        QCOMPARE(box().bottom(), 915.0);
        QVERIFY(box().height() < 400);
        for (const char *name : {"confirmCancel", "confirmAccept"}) {
            QQuickItem *b = item(name);
            QVERIFY(b);
            QTRY_VERIFY(b->height() >= 48);
            const QRectF r = b->mapRectToScene(QRectF(0, 0, b->width(), b->height()));
            QVERIFY(r.left() >= 0 && r.right() <= 412);
        }
        QCOMPARE(item("confirmCancel")->width(), item("confirmAccept")->width());
        shot(u"narrow-normal"_s);
    }

    void a_destructive_one_starts_on_cancel_and_tab_stays_inside_data()
    {
        QTest::addColumn<QSize>("size");
        QTest::newRow("wide") << QSize(1440, 900);
        QTest::newRow("narrow") << QSize(412, 915);
    }
    void a_destructive_one_starts_on_cancel_and_tab_stays_inside()
    {
        QFETCH(QSize, size);
        QVERIFY(open(size.width(), size.height(), u"destructive: true"_s));
        QVERIFY(focused("confirmCancel"));
        shot((size.width() > 720 ? u"wide"_s : u"narrow"_s) + u"-destructive"_s);
        for (int i = 0; i < 3; ++i) {
            QTest::keyClick(win.get(), Qt::Key_Tab);
            QVERIFY(focused("confirmAccept"));
            QTest::keyClick(win.get(), Qt::Key_Tab);
            QVERIFY(focused("confirmCancel"));
        }
        QTest::keyClick(win.get(), Qt::Key_Backtab, Qt::ShiftModifier);
        QVERIFY(focused("confirmAccept"));
    }

    void escape_cancel_and_a_press_outside_reject_once_and_the_focus_returns_data()
    {
        QTest::addColumn<QString>("way");
        QTest::newRow("escape") << u"escape"_s;
        QTest::newRow("cancel") << u"cancel"_s;
        QTest::newRow("outside") << u"outside"_s;
    }
    void escape_cancel_and_a_press_outside_reject_once_and_the_focus_returns()
    {
        QFETCH(QString, way);
        QVERIFY(open(1440, 900, u"destructive: true"_s));
        QSignalSpy rejected(sheet, SIGNAL(rejected()));
        QSignalSpy accepted(sheet, SIGNAL(accepted()));
        // a press on the sheet itself, beside the buttons, is not an answer
        QTest::mouseClick(win.get(), Qt::LeftButton, {}, box().topLeft().toPoint() + QPoint(8, 8));
        QTest::qWait(30);
        QCOMPARE(rejected.size(), 0);
        QVERIFY(isOpen());
        if (way == u"escape"_s)
            QTest::keyClick(win.get(), Qt::Key_Escape);
        else if (way == u"cancel"_s)
            QTest::keyClick(win.get(), Qt::Key_Return);
        else
            QTest::mouseClick(win.get(), Qt::LeftButton, {}, QPoint(20, 880));
        QTRY_VERIFY(!sheet->property("visible").toBool());
        QTRY_VERIFY(focused("opener"));
        QCOMPARE(rejected.size(), 1);
        QCOMPARE(accepted.size(), 0);
    }

    void accept_leaves_it_open_for_the_owner_and_closing_is_no_reject()
    {
        QVERIFY(open(1440, 900));
        QSignalSpy rejected(sheet, SIGNAL(rejected()));
        QSignalSpy accepted(sheet, SIGNAL(accepted()));
        // a held Enter repeats: the repeats are no answer
        QKeyEvent held(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier, u"\r"_s, true);
        QCoreApplication::sendEvent(win.get(), &held);
        QCOMPARE(accepted.size(), 0);
        QTest::keyClick(win.get(), Qt::Key_Return);
        QCOMPARE(accepted.size(), 1);
        QVERIFY(isOpen());
        QMetaObject::invokeMethod(sheet, "close");
        QTRY_VERIFY(focused("opener"));
        QCOMPARE(rejected.size(), 0);
    }

    void while_busy_nothing_answers_and_it_stays_open_data() { a_destructive_one_starts_on_cancel_and_tab_stays_inside_data(); }
    void while_busy_nothing_answers_and_it_stays_open()
    {
        QFETCH(QSize, size);
        QVERIFY(open(size.width(), size.height()));
        QSignalSpy rejected(sheet, SIGNAL(rejected()));
        QSignalSpy accepted(sheet, SIGNAL(accepted()));
        sheet->setProperty("busy", true);
        QVERIFY(!item("confirmCancel")->isEnabled());
        QVERIFY(!item("confirmAccept")->isEnabled());
        QVERIFY(item("confirmWorking")->isVisible());
        shot((size.width() > 720 ? u"wide"_s : u"narrow"_s) + u"-busy"_s);
        QTest::keyClick(win.get(), Qt::Key_Escape);
        QTest::keyClick(win.get(), Qt::Key_Return);
        QTest::mouseClick(win.get(), Qt::LeftButton, {}, QPoint(20, 20));
        QTest::qWait(50);
        QVERIFY(isOpen());
        QCOMPARE(rejected.size() + accepted.size(), 0);
        // it failed: the reason shows, and the keyboard works again
        sheet->setProperty("errorText", u"The files are in use. Close them and try again."_s);
        sheet->setProperty("busy", false);
        QTRY_VERIFY(focused("confirmAccept"));
        QTRY_VERIFY(item("confirmAccept")->property("visualFocus").toBool()); // and its ring shows
        QQuickItem *error = item("confirmError");
        QVERIFY(error && error->isVisible());
        QCOMPARE(error->property("text").toString(), u"The files are in use. Close them and try again."_s);
        shot((size.width() > 720 ? u"wide"_s : u"narrow"_s) + u"-error"_s);
        QTest::keyClick(win.get(), Qt::Key_Escape);
        QTRY_COMPARE(rejected.size(), 1);
    }

    void a_very_long_text_scrolls_and_the_buttons_stay_in_the_window()
    {
        QVERIFY(open(412, 500));
        sheet->setProperty("detail", u"One of many files that go with it. "_s.repeated(80));
        QTRY_VERIFY(box().height() > 400);
        QVERIFY(box().top() >= 0);
        QQuickItem *b = item("confirmAccept");
        QTRY_VERIFY(b->mapToScene(QPointF(0, b->height())).y() <= 500);
        QVERIFY(b->mapToScene(QPointF(0, 0)).y() >= box().top());
    }
};

QTEST_MAIN(TstAppsConfirmSheet)
#include "tst_apps_confirmsheet.moc"

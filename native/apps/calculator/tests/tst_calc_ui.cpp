// SPDX-License-Identifier: AGPL-3.0-or-later
// The real window: keys pressed with the pointer and the keyboard, on a desktop and on a phone.
#include <QClipboard>

#include "calchost.h"

using namespace Qt::StringLiterals;

static const QStringList kKeys{u"key_clear"_s, u"key_neg"_s, u"key_pct"_s, u"key_div"_s, u"key_7"_s, u"key_8"_s,
                               u"key_9"_s, u"key_mul"_s, u"key_4"_s, u"key_5"_s, u"key_6"_s, u"key_sub"_s,
                               u"key_1"_s, u"key_2"_s, u"key_3"_s, u"key_add"_s, u"key_0"_s, u"key_dot"_s,
                               u"key_back"_s, u"key_eq"_s};

class TstCalcUi : public QObject
{
    Q_OBJECT
    CalcHost h;

    void sizes()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1440 << 900;
        QTest::newRow("phone") << 412 << 915;
        QTest::newRow("its own size") << 360 << 560;
    }

private Q_SLOTS:
    void cleanupTestCase() { h.host.reset(); }

    void keys_work_and_stay_inside_data() { sizes(); }
    void keys_work_and_stay_inside()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QVERIFY(h.open(width, height));
        QVERIFY(h.host->session().state() != Taos::Session::SignedIn);
        QVERIFY(!h.item(u"signIn"_s));
        for (const QString &k : kKeys) {
            const QRectF r = h.rect(k);
            QVERIFY2(!r.isEmpty(), qPrintable(k));
            QVERIFY2(r.left() >= 0 && r.right() <= width && r.bottom() <= height, qPrintable(k));
            QVERIFY2(r.height() >= 48 && r.width() >= 48, qPrintable(k + u" %1x%2"_s.arg(r.width()).arg(r.height())));
            QVERIFY2(!h.item(k)->property("accessibleName").toString().isEmpty(), qPrintable(k));
        }
        for (const char *k : {"key_1", "key_2", "key_add", "key_3", "key_mul", "key_4", "key_eq"})
            QVERIFY(h.click(QString::fromLatin1(k)));
        QCOMPARE(h.text(u"expressionText"_s), u"12+3\u00d74"_s);
        QCOMPARE(h.text(u"resultText"_s), u"24"_s);
        const QRectF result = h.rect(u"resultText"_s);
        QVERIFY(result.right() <= width && result.left() >= 0);
        QVERIFY(result.bottom() <= h.rect(u"key_clear"_s).top());
    }

    void the_keypad_fills_a_phone()
    {
        QVERIFY(h.open(412, 915));
        QVERIFY(h.rect(u"keypad"_s).width() >= 412 - 2 * 16);
        QVERIFY(!h.item(u"historyList"_s));
    }

    void history_sits_beside_the_keypad_when_wide()
    {
        QVERIFY(h.open(1440, 900));
        QVERIFY(h.item(u"historyList"_s));
        QVERIFY(!h.item(u"historyButton"_s));
        QVERIFY(h.rect(u"historyList"_s).right() <= h.rect(u"keypad"_s).left());
        QVERIFY(h.item(u"historyEmpty"_s));
        h.click(u"key_2"_s);
        h.click(u"key_add"_s);
        h.click(u"key_2"_s);
        h.click(u"key_eq"_s);
        QVERIFY(h.click(u"key_clear"_s));
        QVERIFY(h.click(u"history_0"_s));
        QCOMPARE(h.text(u"expressionText"_s), u"4"_s);
        QVERIFY(h.click(u"clearHistory"_s));
        QVERIFY(h.item(u"historyEmpty"_s));
    }

    void a_phone_opens_the_history_and_goes_back()
    {
        QVERIFY(h.open(412, 915));
        h.type(u"3+4="_s);
        QVERIFY(h.click(u"historyButton"_s));
        QVERIFY(h.item(u"historyList"_s));
        QVERIFY(!h.item(u"keypad"_s));
        QVERIFY(h.rect(u"history_0"_s).right() <= 412);
        QTest::keyClick(h.win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return h.item(u"keypad"_s) != nullptr; }));
        QCOMPARE(h.text(u"resultText"_s), u"7"_s); // Escape left the page, it did not clear
        QVERIFY(h.click(u"historyButton"_s));
        QVERIFY(h.click(u"history_0"_s));
        QVERIFY(h.item(u"keypad"_s));
        QCOMPARE(h.text(u"expressionText"_s), u"7"_s);
        QTest::keyClick(h.win, '1');
        QCOMPARE(h.text(u"expressionText"_s), u"71"_s);
    }

    void right_click_removes_a_line_of_history()
    {
        QVERIFY(h.open(1440, 900));
        h.type(u"3+4="_s);
        QVERIFY(h.click(u"history_0"_s, Qt::RightButton));
        auto *menu = h.win->findChild<QObject *>(u"historyMenu"_s);
        QVERIFY(menu);
        QVERIFY(waitFor([&] { return menu->property("opened").toBool(); }));
        QCOMPARE(menu->property("options").toList().size(), 4);
        QTest::qWait(300);
        h.win->grabWindow().save(qEnvironmentVariable("GRAB") + u"/menu-history.png"_s);
        QMetaObject::invokeMethod(menu, "close");
        QTest::qWait(300);
        QVERIFY(h.click(u"display"_s, Qt::RightButton));
        QTest::qWait(300);
        h.win->grabWindow().save(qEnvironmentVariable("GRAB") + u"/menu-display.png"_s);
        QTest::keyClick(h.win, Qt::Key_Escape);
        QTest::qWait(300);
        QMetaObject::invokeMethod(menu, "chosen", Q_ARG(QString, u"remove"_s));
        QVERIFY(waitFor([&] { return h.item(u"historyEmpty"_s) != nullptr; }));
    }

    void the_keyboard_does_everything()
    {
        QVERIFY(h.open(1440, 900));
        QVERIFY(h.click(u"key_7"_s)); // the key now has the focus: Enter must still be equals
        QTest::keyClick(h.win, '+');
        QTest::keyClick(h.win, '3');
        QTest::keyClick(h.win, Qt::Key_Return);
        QCOMPARE(h.text(u"expressionText"_s), u"7+3"_s);
        QCOMPARE(h.text(u"resultText"_s), u"10"_s);
        QTest::keyClick(h.win, Qt::Key_Escape);
        QCOMPARE(h.text(u"expressionText"_s), u"0"_s);
        h.type(u"12"_s);
        QTest::keyClick(h.win, Qt::Key_Backspace);
        QCOMPARE(h.text(u"expressionText"_s), u"1"_s);
        h.type(u"*8-2/4,5"_s);
        QTest::keyClick(h.win, Qt::Key_Enter);
        QCOMPARE(h.text(u"expressionText"_s), u"1\u00d78\u22122\u00f74.5"_s);
        QTest::keyClick(h.win, 'c', Qt::ControlModifier);
        QCOMPARE(QGuiApplication::clipboard()->text(), u"7.55555555556"_s);
        QGuiApplication::clipboard()->setText(u"6 * 7"_s);
        QTest::keyClick(h.win, 'v', Qt::ControlModifier);
        QCOMPARE(h.text(u"expressionText"_s), u"6\u00d77"_s);
        QGuiApplication::clipboard()->setText(u"not a number"_s);
        QTest::keyClick(h.win, 'v', Qt::ControlModifier);
        QCOMPARE(h.text(u"noticeText"_s), u"Cannot paste that"_s);
        QCOMPARE(h.text(u"expressionText"_s), u"6\u00d77"_s);
    }

    void typing_while_history_is_open_does_not_change_the_calculator()
    {
        QVERIFY(h.open(412, 915));
        h.type(u"3+4="_s);
        QVERIFY(h.click(u"historyButton"_s));
        QTest::keyClick(h.win, '9');
        QTest::keyClick(h.win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return h.item(u"keypad"_s) != nullptr; }));
        QCOMPARE(h.text(u"resultText"_s), u"7"_s);
        QCOMPARE(h.text(u"expressionText"_s), u"3+4"_s);
    }

    void history_page_keeps_keyboard_navigation()
    {
        QVERIFY(h.open(412, 915));
        h.type(u"1+1="_s);
        QVERIFY(h.click(u"historyButton"_s));
        QVERIFY(h.item(u"historyList"_s));
        auto *before = h.win->activeFocusItem();
        QTest::keyClick(h.win, Qt::Key_Tab);
        QTest::qWait(50);
        auto *after = h.win->activeFocusItem();
        QVERIFY(after);
        QVERIFY(after != before);
    }

    void start_arguments_drive_the_window()
    {
        QVERIFY(h.open(412, 915));
        const QStringList args{u"--paste"_s, u"6 * 7"_s, u"--keys="_s, u"--keys"_s, u"="_s, u"--page"_s, u"history"_s};
        QVERIFY(QMetaObject::invokeMethod(h.win, "follow", Q_ARG(QVariant, QVariant(args.mid(0, 2) + args.mid(3)))));
        QVERIFY(waitFor([&] { return h.item(u"history_0"_s) != nullptr; }));
        QVERIFY(h.click(u"history_0"_s));
        QCOMPARE(h.text(u"expressionText"_s), u"42"_s);
    }

    void dividing_by_zero_says_so()
    {
        QVERIFY(h.open(412, 915));
        h.type(u"8/0="_s);
        QCOMPARE(h.text(u"resultText"_s), u"Cannot divide by zero"_s);
    }

    void a_very_long_calculation_is_not_cut()
    {
        QVERIFY(h.open(412, 915));
        h.type(QString(120, u'8') + u"+1="_s);
        auto *e = h.item(u"expressionText"_s);
        QVERIFY(e);
        QVERIFY(e->property("lineCount").toInt() > 1);
        QVERIFY(!e->property("truncated").toBool());
        QVERIFY(h.rect(u"expressionText"_s).right() <= 412);
    }
};

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    TstCalcUi t;
    return QTest::qExec(&t, argc, argv);
}
#include "tst_calc_ui.moc"

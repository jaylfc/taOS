// SPDX-License-Identifier: AGPL-3.0-or-later
// Calculator: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "calchost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstCalculatorTouch : public QObject
{
    Q_OBJECT
    CalcHost h;

    void open()
    {
        QVERIFY(h.open(412, 915));
        touch::toPhone(h.win);
    }

private Q_SLOTS:
    void cleanupTestCase() { h.host.reset(); }

    void keypad()
    {
        open();
        QTest::qWait(300);
        TOUCH_PAGE(h.win, "calculator", u"keypad"_s);
    }
    void history()
    {
        open();
        h.type(u"3+4="_s);
        QVERIFY(h.click(u"historyButton"_s));
        QTest::qWait(300);
        TOUCH_PAGE(h.win, "calculator", u"history"_s);
    }
};

TOUCH_MAIN(TstCalculatorTouch)
#include "tst_calculator_touch.moc"

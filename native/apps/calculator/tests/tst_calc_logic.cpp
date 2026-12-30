// SPDX-License-Identifier: AGPL-3.0-or-later
// The Calculator's engine against the table it shares with the web Calculator (cases.json).
#include <QClipboard>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QtTest>

#include "calcengine.h"

using namespace Qt::StringLiterals;
using Taos::Apps::CalcEngine;

class TstCalcLogic : public QObject
{
    Q_OBJECT
    static QJsonArray cases()
    {
        QFile f(QStringLiteral(CASES_FILE));
        if (!f.open(QIODevice::ReadOnly))
            qFatal("no case table");
        return QJsonDocument::fromJson(f.readAll()).array();
    }

private Q_SLOTS:
    void table_data()
    {
        QTest::addColumn<QJsonObject>("c");
        const QJsonArray all = cases();
        QVERIFY(all.size() >= 25);
        for (const QJsonValue &v : all)
            QTest::newRow(qPrintable(v[u"name"_s].toString())) << v.toObject();
    }
    void table()
    {
        QFETCH(QJsonObject, c);
        CalcEngine e;
        e.run(c[u"keys"_s].toString());
        if (c.contains(u"paste"_s))
            e.paste(c[u"paste"_s].toString());
        e.run(c[u"then"_s].toString());
        QCOMPARE(e.expression(), c[u"expression"_s].toString());
        QCOMPARE(e.result(), c[u"result"_s].toString());
        QCOMPARE(e.notice(), c[u"notice"_s].toString());
    }

    void historyKeepsSumsNewestFirst()
    {
        CalcEngine e;
        e.run(u"5=C1+1=C2*3="_s); // a lone number is not a sum
        QCOMPARE(e.history().size(), 2);
        QCOMPARE(e.history().at(0).toMap().value(u"result"_s).toString(), u"6"_s);
        QCOMPARE(e.history().at(1).toMap().value(u"expression"_s).toString(), u"1+1"_s);
        e.run(u"C9-"_s);
        e.useHistory(1);
        QCOMPARE(e.expression(), u"9\u22122"_s);
        e.removeHistory(0);
        QCOMPARE(e.history().size(), 1);
        e.clearHistory();
        QVERIFY(e.history().isEmpty());
        e.useHistory(0); // nothing there: nothing happens
        QCOMPARE(e.expression(), u"9\u22122"_s);
    }

    void aResultIsAnnouncedOnce()
    {
        CalcEngine e;
        QSignalSpy spy(&e, &CalcEngine::announce);
        e.run(u"2+3=="_s);
        QCOMPARE(spy.size(), 1);
        QCOMPARE(spy.takeFirst().at(0).toString(), u"Result 5"_s);
        e.run(u"C1/0="_s);
        QCOMPARE(spy.size(), 1);
        QCOMPARE(spy.takeFirst().at(0).toString(), u"Cannot divide by zero"_s);
    }

    void aLongCalculationStops()
    {
        CalcEngine e;
        e.run(QString(500, u'9'));
        QCOMPARE(e.expression().size(), 200);
        e.run(u"+1.5="_s);
        QCOMPARE(e.expression().size(), 200);
    }

    void aValidPasteAtTheLimitIsNotSilent()
    {
        CalcEngine e;
        e.run(QString(199, u'9'));
        e.run(u"+"_s);
        QCOMPARE(e.expression().size(), 200);
        e.paste(u"12"_s);
        QCOMPARE(e.expression(), QString(199, u'9') + u"+"_s);
        QCOMPARE(e.notice(), u"Cannot paste that"_s);
    }

    void aHistoryResultAtTheLimitIsNotSilent()
    {
        CalcEngine e;
        e.run(u"1+1="_s);
        e.run(u"C"_s);
        e.run(QString(199, u'9'));
        e.run(u"+"_s);
        QCOMPARE(e.expression().size(), 200);
        e.useHistory(0);
        QCOMPARE(e.expression(), QString(199, u'9') + u"+"_s);
        QCOMPARE(e.notice(), u"Cannot paste that"_s);
    }

    void copyTakesTheResultElseTheCalculation()
    {
        CalcEngine e;
        e.run(u"2+3"_s);
        e.copy();
        QCOMPARE(QGuiApplication::clipboard()->text(), u"2+3"_s);
        e.run(u"="_s);
        e.copy();
        QCOMPARE(QGuiApplication::clipboard()->text(), u"5"_s);
        QGuiApplication::clipboard()->setText(u"7*6"_s);
        e.pasteClipboard();
        QCOMPARE(e.expression(), u"7\u00d76"_s);
    }
};

QTEST_MAIN(TstCalcLogic)
#include "tst_calc_logic.moc"

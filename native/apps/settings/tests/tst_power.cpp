// SPDX-License-Identifier: AGPL-3.0-or-later
// Lock and screen: the settings the page shows and writes (power.json, shared with the taos-power service).
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "powersettings.h"

using namespace TaosSettings;

static QJsonObject readJson(const QString &p)
{
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(f.readAll()).object() : QJsonObject();
}
static void writeText(const QString &p, const QByteArray &t)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
    f.write(t);
}

class TestPower : public QObject {
    Q_OBJECT
private slots:
    void defaultsMatchTheService() {
        QTemporaryDir d;
        PowerSettings p(d.path() + "/power.json", false, d.path() + "/none");
        QCOMPARE(p.displayOff(), 10);
        QCOMPARE(p.requirePassword(), 0);
        QCOMPARE(p.sleepAc(), 0);
        QCOMPARE(p.sleepBattery(), 0);
        QVERIFY(p.keepOnMedia());
        QVERIFY(p.dimBeforeOff());
        QVERIFY(!p.hasBattery());
    }
    void setWritesTheKeysTheServiceReadsAndKeepsOthers() {
        QTemporaryDir d;
        const QString file = d.path() + "/config/power.json";
        writeText(file, "{\"future_key\":[1,2]}");
        PowerSettings p(file, false, d.path() + "/none");
        QVERIFY(p.set("display_off", 0));            // never
        QVERIFY(p.set("require_password", -1));      // never
        QVERIFY(p.set("sleep_ac", 30));
        QVERIFY(p.set("keep_on_media", false));
        const QJsonObject o = readJson(file);
        QCOMPARE(o["display_off"].toInt(-5), 0);
        QCOMPARE(o["require_password"].toInt(), -1);
        QCOMPARE(o["sleep_ac"].toInt(), 30);
        QCOMPARE(o["keep_on_media"].toBool(true), false);
        QCOMPARE(o["future_key"].toArray().size(), 2);
        QCOMPARE(p.displayOff(), 0);
        QCOMPARE(p.requirePassword(), -1);
        QVERIFY(!p.keepOnMedia());
    }
    void badValuesAreRefusedAndWriteNothing() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        PowerSettings p(file, false, d.path() + "/none");
        QVERIFY(!p.set("display_off", -1));
        QVERIFY(!p.set("display_off", 1441));
        QVERIFY(!p.set("display_off", "soon"));
        QVERIFY(!p.set("require_password", -2));
        QVERIFY(!p.set("nope", 1));
        QVERIFY(!QFile::exists(file));
    }
    void aWrongValueInTheFileReadsAsTheDefault() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        writeText(file, "{\"display_off\":\"ten\",\"sleep_ac\":99999,\"dim_before_off\":3,\"require_password\":15}");
        PowerSettings p(file, false, d.path() + "/none");
        QCOMPARE(p.displayOff(), 10);
        QCOMPARE(p.sleepAc(), 0);
        QVERIFY(p.dimBeforeOff());
        QCOMPARE(p.requirePassword(), 15);
    }
    void followsTheCommandLine() {
        QTemporaryDir d;
        const QString file = d.path() + "/power.json";
        PowerSettings p(file, true, d.path() + "/none");
        QSignalSpy sp(&p, &PowerSettings::changed);
        writeText(file, "{\"display_off\":2}");           // `taos-power set display_off 2` from an agent
        QTRY_COMPARE_WITH_TIMEOUT(p.displayOff(), 2, 5000);
        QVERIFY(!sp.isEmpty());
        writeText(file, "not json");
        QTRY_VERIFY_WITH_TIMEOUT(!p.errorText().isEmpty(), 5000);
        QCOMPARE(p.displayOff(), 10);
    }
    void batteryRowsOnlyWhenABatteryExists() {
        QTemporaryDir d;
        QDir().mkpath(d.path() + "/ps/AC");
        writeText(d.path() + "/ps/AC/type", "Mains\n");
        PowerSettings desktop(d.path() + "/a.json", false, d.path() + "/ps");
        QVERIFY(!desktop.hasBattery());
        QDir().mkpath(d.path() + "/ps/BAT0");
        writeText(d.path() + "/ps/BAT0/type", "Battery\n");
        PowerSettings laptop(d.path() + "/b.json", false, d.path() + "/ps");
        QVERIFY(laptop.hasBattery());
        QDir().mkpath(d.path() + "/ps2/hidpp_battery_0");     // a mouse's battery is not the computer's
        writeText(d.path() + "/ps2/hidpp_battery_0/type", "Battery\n");
        writeText(d.path() + "/ps2/hidpp_battery_0/scope", "Device\n");
        PowerSettings mouse(d.path() + "/c.json", false, d.path() + "/ps2");
        QVERIFY(!mouse.hasBattery());
    }
    void lockNowRunsTheLockCommand() {
        QTemporaryDir d;
        const QString marker = d.path() + "/locked";
        PowerSettings p(d.path() + "/power.json", false, d.path() + "/none", {"touch", marker});
        p.lockNow();
        QTRY_VERIFY_WITH_TIMEOUT(QFile::exists(marker), 5000);
    }
};

QTEST_GUILESS_MAIN(TestPower)
#include "tst_power.moc"

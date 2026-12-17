// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "iconsenv.h"
#include "iconsettings.h"

class TestIconSettings : public QObject {
    Q_OBJECT
private slots:
    void defaultsWhenMissing() {
        IconsHome h;
        IconSettings s;
        QVERIFY(!IconSettingsFile::read(h.settings(), &s));
        QVERIFY(s.enabled);
        QVERIFY(s.show);
        QCOMPARE(s.iconSize, QStringLiteral("medium"));
        QCOMPARE(s.click, QStringLiteral("double"));
        QCOMPARE(s.start, QStringLiteral("top-right"));
        QCOMPARE(IconSettingsFile::path(), h.settings());
    }
    void badValuesBecomeDefaults() {
        IconsHome h;
        QDir().mkpath(QFileInfo(h.settings()).absolutePath());
        QFile f(h.settings());
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(R"({"show":"yes","iconSize":"huge","sort":"colour","click":"triple","positions":{"DP-1":{"home":[0,1],"bad":[-1,2],"worse":"x"}}})");
        f.close();
        IconSettings s;
        QVERIFY(IconSettingsFile::read(h.settings(), &s));
        QVERIFY(s.show);
        QCOMPARE(s.iconSize, QStringLiteral("medium"));
        QCOMPARE(s.sort, QStringLiteral("name"));
        QCOMPARE(s.click, QStringLiteral("double"));
        QCOMPARE(s.positions.value("DP-1").size(), 1);
        QCOMPARE(s.positions.value("DP-1").value("home"), QPoint(0, 1));
    }
    void roundTripKeepsPositionsPerOutput() {
        IconsHome h;
        IconSettings s;
        s.iconSize = "large";
        s.keepArranged = true;
        s.positions["DP-1"]["file:a.txt"] = QPoint(3, 4);
        s.positions["HDMI-A-1"]["home"] = QPoint(0, 2);
        QString err;
        QVERIFY2(IconSettingsFile::write(h.settings(), s, &err), qPrintable(err));
        IconSettings back;
        QVERIFY(IconSettingsFile::read(h.settings(), &back));
        QCOMPARE(back, s);
        // the atomic write leaves nothing beside the file
        QCOMPARE(QDir(QFileInfo(h.settings()).absolutePath()).entryList(QDir::Files), QStringList{"desktop-icons.json"});
    }
    void setKeyValidates() {
        IconSettings s;
        QString err;
        QVERIFY(IconSettingsFile::setKey(&s, "iconSize", "small", &err));
        QCOMPARE(s.iconSize, QStringLiteral("small"));
        QVERIFY(!IconSettingsFile::setKey(&s, "iconSize", "huge", &err));
        QVERIFY(err.contains("small"));
        QVERIFY(IconSettingsFile::setKey(&s, "show", "off", &err));
        QVERIFY(!s.show);
        QVERIFY(!IconSettingsFile::setKey(&s, "show", "maybe", &err));
        QVERIFY(!IconSettingsFile::setKey(&s, "colour", "red", &err));
        QVERIFY(err.contains("unknown key"));
    }
    void liveFollowsAnotherWriter() {
        IconsHome h;
        LiveIconSettings live(h.settings(), true);
        QSignalSpy spy(&live, &LiveIconSettings::changed);
        IconSettings other;
        other.show = false;
        QVERIFY(IconSettingsFile::write(h.settings(), other, nullptr));   // the CLI writes; the desktop must follow
        QTRY_VERIFY_WITH_TIMEOUT(spy.count() >= 1, 3000);
        QVERIFY(!live.get().show);
    }
    void updateStartsFromTheFile() {
        IconsHome h;
        LiveIconSettings live(h.settings(), false);
        IconSettings other;
        other.iconSize = "large";
        QVERIFY(IconSettingsFile::write(h.settings(), other, nullptr));
        QVERIFY(live.update([](IconSettings *s) { s->show = false; }));
        IconSettings back;
        QVERIFY(IconSettingsFile::read(h.settings(), &back));
        QCOMPARE(back.iconSize, QStringLiteral("large"));   // the other writer's change survived
        QVERIFY(!back.show);
    }
};

QTEST_GUILESS_MAIN(TestIconSettings)
#include "test_iconsettings.moc"

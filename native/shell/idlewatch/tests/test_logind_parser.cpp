// SPDX-License-Identifier: AGPL-3.0-or-later
// tsk-6q742s: the logind inhibitor list parser, pinned to the REAL shapes captured
// on taosdesktop (systemd 257): `systemd-inhibit --list --no-pager` columns and
// logind's ListInhibitors literal reply. The owner report quotes both.
#include <QtTest>

#include "logindsource.h"

using namespace Taos::IdleWatch;

class TestLogindParser : public QObject
{
    Q_OBJECT

private slots:
    void parsesSystemdInhibitList()
    {
        // Captured 2026-12-08 from a live `systemd-inhibit --what=idle --who=taos-probe
        // --why="probe test" --mode=block` on this host.
        const QString out = QStringLiteral(
            "WHO        UID USER          PID    COMM            WHAT WHY        MODE\n"
            "taos-probe 996 taos-quickfix 331435 systemd-inhibit idle probe test block\n"
            "\n"
            "1 inhibitors listed.\n");
        const QVariantList rows = LogindSource::parseInhibitList(out);
        QCOMPARE(rows.size(), 1);
        const QVariantMap row = rows.first().toMap();
        QCOMPARE(row.value(QStringLiteral("id")).toString(), QStringLiteral("logind:taos-probe:331435"));
        QCOMPARE(row.value(QStringLiteral("appId")).toString(), QStringLiteral("systemd-inhibit"));
        QCOMPARE(row.value(QStringLiteral("title")).toString(),
                 QStringLiteral("taos-probe inhibits idle: probe test"));
    }

    void parsesEmptyList()
    {
        const QString out = QStringLiteral("No inhibitors.\n");
        QVERIFY(LogindSource::parseInhibitList(out).isEmpty());
    }

    void parsesMultipleInhibitors()
    {
        const QString out = QStringLiteral(
            "WHO        UID USER          PID    COMM            WHAT WHY        MODE\n"
            "UPower     1000 jay           800    upowerd         idle UPower: charging block\n"
            "colord     1000 jay           900    colord          sleep Colord: scanning allow\n"
            "\n"
            "2 inhibitors listed.\n");
        const QVariantList rows = LogindSource::parseInhibitList(out);
        QCOMPARE(rows.size(), 2);
        QCOMPARE(rows.first().toMap().value(QStringLiteral("id")).toString(),
                 QStringLiteral("logind:UPower:800"));
        QCOMPARE(rows.last().toMap().value(QStringLiteral("id")).toString(),
                 QStringLiteral("logind:colord:900"));
    }
};

QTEST_MAIN(TestLogindParser)
#include "test_logind_parser.moc"

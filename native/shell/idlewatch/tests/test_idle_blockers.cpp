// SPDX-License-Identifier: AGPL-3.0-or-later
// tsk-6q742s: the idle-blocker status contract from the card, verbatim:
//   - a mock inhibitor client makes the status report it with its app id;
//   - removing it clears it;
//   - the 'ignore app' setting stops it blocking (inhibitor ignored by the idle chain);
//   - the logind inhibitor is listed.
// Plus the owner-report wording, the master switch, and the JSON shape the CLI,
// D-Bus, Settings and the bar all render from.
#include <QSignalSpy>
#include <QtTest>

#include "blockers.h"

using namespace Taos::IdleWatch;

class TestIdleBlockers : public QObject
{
    Q_OBJECT

private slots:
    void mockInhibitorIsReportedWithItsAppId()
    {
        BlockerList l;
        QVERIFY(!l.screenStaysOn());
        l.setWaylandInhibitors({QVariantMap{
            {QStringLiteral("id"), QStringLiteral("win-42")},
            {QStringLiteral("appId"), QStringLiteral("Chromium")},
            {QStringLiteral("appGroup"), QStringLiteral("Chromium (Internet apps)")},
            {QStringLiteral("title"), QStringLiteral("playing video")},
            {QStringLiteral("since"), static_cast<qlonglong>(1733654400000)}}});
        QVERIFY(l.screenStaysOn());
        const QVariantList bs = l.blockers();
        QCOMPARE(bs.size(), 1);
        const QVariantMap b = bs.first().toMap();
        QCOMPARE(b.value(QStringLiteral("appId")).toString(), QStringLiteral("Chromium"));
        QCOMPARE(b.value(QStringLiteral("kind")).toString(), QStringLiteral("wayland-inhibitor"));
        QCOMPARE(b.value(QStringLiteral("id")).toString(), QStringLiteral("win-42"));
    }

    void removingTheInhibitorClearsIt()
    {
        BlockerList l;
        QSignalSpy spy(&l, &BlockerList::blockersChanged);
        l.setWaylandInhibitors({QVariantMap{{QStringLiteral("id"), QStringLiteral("win-42")},
                                            {QStringLiteral("appId"), QStringLiteral("Chromium")}}});
        QVERIFY(l.screenStaysOn());
        l.setWaylandInhibitors({});
        QVERIFY(!l.screenStaysOn());
        QVERIFY(l.blockers().isEmpty());
        QVERIFY(spy.count() >= 2);
        QCOMPARE(l.staysOnSummary(), QStringLiteral("Screen can sleep."));
    }

    void ownerReportWording()
    {
        BlockerList l;
        l.setWaylandInhibitors({QVariantMap{
            {QStringLiteral("id"), QStringLiteral("win-7")},
            {QStringLiteral("appId"), QStringLiteral("chromium")},
            {QStringLiteral("appGroup"), QStringLiteral("Chromium (Internet apps)")},
            {QStringLiteral("title"), QStringLiteral("playing video")}}});
        QCOMPARE(l.staysOnSummary(),
                 QStringLiteral("Screen stays on: kept awake by Chromium (Internet apps) playing video"));
    }

    void ignoreAppStopsItBlocking()
    {
        BlockerList l;
        l.setWaylandInhibitors({QVariantMap{
            {QStringLiteral("id"), QStringLiteral("win-42")},
            {QStringLiteral("appId"), QStringLiteral("Chromium")},
            {QStringLiteral("appGroup"), QStringLiteral("Chromium (Internet apps)")},
            {QStringLiteral("title"), QStringLiteral("playing video")}}});
        QVERIFY(l.screenStaysOn());
        // the ignored inhibitor is still LISTED (Settings shows it), but it no longer blocks
        QVERIFY(l.setAppIgnored(QStringLiteral("Chromium"), true));
        QVERIFY(l.blockers().isEmpty());
        QVERIFY(!l.screenStaysOn());
        QCOMPARE(l.allBlockers().size(), 1);
        // the app key is normalised: ".desktop" optional, case-insensitive
        QVERIFY(l.setAppIgnored(QStringLiteral("chromium.desktop"), false));
        QVERIFY(l.screenStaysOn());
        // empty app key is refused
        QVERIFY(!l.setAppIgnored(QString(), true));
    }

    void masterSwitchStopsEverything()
    {
        BlockerList l;
        l.setWaylandInhibitors({QVariantMap{{QStringLiteral("id"), QStringLiteral("win-42")},
                                            {QStringLiteral("appId"), QStringLiteral("Chromium")}}});
        QVERIFY(l.screenStaysOn());
        l.setAppsAllowed(false);
        QVERIFY(!l.screenStaysOn());
        QVERIFY(l.blockers().isEmpty());
        // The master switch gates APP inhibitors only. A logind inhibitor is
        // system-level (not app-ignorable), so it still blocks with the master off.
        l.setLogindInhibitors({QVariantMap{{QStringLiteral("id"), QStringLiteral("logind-1")},
                                           {QStringLiteral("title"), QStringLiteral("NetworkManager sleep")} }});
        QVERIFY(l.screenStaysOn());
        QCOMPARE(l.blockers().size(), 1);
        l.setAppsAllowed(true);
        QVERIFY(l.screenStaysOn());  // unchanged: the logind one still blocks
    }

    void logindInhibitorIsListed()
    {
        BlockerList l;
        l.setLogindInhibitors({QVariantMap{
            {QStringLiteral("id"), QStringLiteral("who:1234:1")},
            {QStringLiteral("appId"), QStringLiteral("")},
            {QStringLiteral("title"), QStringLiteral("UPower held a logind inhibitor")},
            {QStringLiteral("since"), static_cast<qlonglong>(1733654400000)}}});
        QVERIFY(l.screenStaysOn());
        const QVariantMap b = l.blockers().first().toMap();
        QCOMPARE(b.value(QStringLiteral("kind")).toString(), QStringLiteral("logind-inhibitor"));
        QVERIFY(b.value(QStringLiteral("id")).toString().startsWith(QLatin1String("who:")));
        // logind inhibitors survive per-app ignores (they have no app to ignore)
        QVERIFY(l.setAppIgnored(QStringLiteral("upower"), true));
        QCOMPARE(l.blockers().size(), 1);
    }

    void syntheticInputIsListed()
    {
        BlockerList l;
        l.setSyntheticInputs({QVariantMap{{QStringLiteral("id"), QStringLiteral("device-1")},
                                          {QStringLiteral("title"), QStringLiteral("synthetic pointer from uinput")} }});
        QVERIFY(l.screenStaysOn());
        QCOMPARE(l.blockers().first().toMap().value(QStringLiteral("kind")).toString(),
                 QStringLiteral("synthetic-input"));
    }

    void reportJsonCarriesEverything()
    {
        BlockerList l;
        l.setTimers(900, 1200);
        l.setIdle(false);
        l.setWaylandInhibitors({QVariantMap{{QStringLiteral("id"), QStringLiteral("win-42")},
                                            {QStringLiteral("appId"), QStringLiteral("Chromium")},
                                            {QStringLiteral("appGroup"), QStringLiteral("Chromium (Internet apps)")},
                                            {QStringLiteral("title"), QStringLiteral("playing video")}}});
        const QJsonObject o = QJsonObject::fromVariantMap(l.reportJson().toVariantMap());
        QVERIFY(!o.value(QStringLiteral("idle")).toBool());
        QVERIFY(o.value(QStringLiteral("screenStaysOn")).toBool());
        QCOMPARE(o.value(QStringLiteral("blockers")).toArray().size(), 1);
        QCOMPARE(o.value(QStringLiteral("timers")).toObject()
                     .value(QStringLiteral("lockAfter")).toInt(), 900);
        QCOMPARE(o.value(QStringLiteral("timers")).toObject()
                     .value(QStringLiteral("screenOffAfter")).toInt(), 1200);
        QVERIFY(o.value(QStringLiteral("summary")).toString().contains(QStringLiteral("Chromium")));
        const QJsonObject ig = o.value(QStringLiteral("ignore")).toObject();
        QVERIFY(ig.value(QStringLiteral("appsAllowed")).toBool());
        QVERIFY(ig.value(QStringLiteral("ignoredApps")).toArray().isEmpty());
        l.setAppIgnored(QStringLiteral("Chromium"), true);
        const QJsonObject o2 = QJsonObject::fromVariantMap(l.reportJson().toVariantMap());
        QCOMPARE(o2.value(QStringLiteral("ignore")).toObject()
                     .value(QStringLiteral("ignoredApps")).toArray().size(), 1);
    }

    void timersAndIdleRoundTrip()
    {
        BlockerList l;
        QSignalSpy ts(&l, &BlockerList::timersChanged);
        QSignalSpy is(&l, &BlockerList::idleChanged);
        l.setTimers(900, 1200);
        l.setIdle(true);
        QCOMPARE(l.lockAfterS(), 900);
        QCOMPARE(l.screenOffAfterS(), 1200);
        QVERIFY(l.idle());
        QCOMPARE(ts.count(), 1);
        QCOMPARE(is.count(), 1);
        // idempotent setters do not re-emit
        l.setTimers(900, 1200);
        l.setIdle(true);
        QCOMPARE(ts.count(), 1);
        QCOMPARE(is.count(), 1);
    }

    // ---- daily health-check line (tsk-6q742s card item 4) ------------------------------------
    void overnightReportNamesTheInhibitor()
    {
        // Never went idle with a live inhibitor -> the card's exact wording.
        BlockerList l;
        QVariantMap inh;
        inh.insert(QStringLiteral("appGroup"), QStringLiteral("mpv"));
        inh.insert(QStringLiteral("title"), QStringLiteral("Some video"));
        l.setWaylandInhibitors(QVariantList{inh});
        QCOMPARE(BlockerList::overnightReportLine(l.blockers(), false),
                 QStringLiteral("screen did not sleep last night: kept awake by mpv Some video"));

        // Went idle (screen slept) -> no line.
        QVERIFY(BlockerList::overnightReportLine(l.blockers(), true).isEmpty());
        // No inhibitor -> no line.
        QVERIFY(BlockerList::overnightReportLine(QVariantList(), false).isEmpty());
    }
};

QTEST_MAIN(TestIdleBlockers)
#include "test_idle_blockers.moc"

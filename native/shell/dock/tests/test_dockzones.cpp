// SPDX-License-Identifier: AGPL-3.0-or-later
// The split dock (zones): the dock.json keys and their sanitising reader, the CLI verbs, the model's zone order and
// kinds, the zone geometry, and which menus carry the dock's own options.
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QSignalSpy>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTemporaryDir>
#include <QtTest>

#include "dockcli.h"
#include "dockconfig.h"
#include "dockmodel.h"
#include "dockstripmenu.h"
#include "dockzones.h"
#include "layout.h"
#include "livesources.h"

static DesktopEntry entry(const char *id, const char *name) {
    DesktopEntry e;
    e.id = QString::fromLatin1(id); e.name = QString::fromLatin1(name); e.exec = e.id; e.icon = e.id;
    return e;
}
static WindowInfo win(int id, const char *app, const char *title, bool focused = false, bool min = false) {
    WindowInfo w;
    w.id = id; w.appId = QString::fromLatin1(app); w.title = QString::fromLatin1(title); w.focused = focused; w.minimised = min;
    w.workspace = QStringLiteral("1");
    return w;
}
static void writeFile(const QString &p, const QByteArray &b) {
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly));
    f.write(b);
}

class DockZonesTest : public QObject {
    Q_OBJECT
    DesktopIndex idx;
    QStringList keys(const DockModel &m) { QStringList k; for (const DockItem &i : m.items()) k << i.key; return k; }
    QStringList zonesOf(const DockModel &m) { QStringList k; for (const DockItem &i : m.items()) k << i.zone; return k; }
    static QStringList ids(const QVector<DockMenuRow> &rows) { QStringList l; for (const DockMenuRow &r : rows) l << r.id; return l; }
    static bool anyDockOption(const QVector<DockMenuRow> &rows) {
        for (const DockMenuRow &r : rows) {
            if (r.id == QLatin1String("settings") || r.id.startsWith(QLatin1String("dock-set:")) || r.id.startsWith(QLatin1String("zone-toggle:"))
                || r.text.contains(QLatin1String("Customise the dock")) || anyDockOption(r.children))
                return true;
        }
        return false;
    }
private slots:
    void init() {
        idx = DesktopIndex();
        idx.add(entry("files", "Files"));
        idx.add(entry("foot", "Terminal"));
        idx.add(entry("browser", "Browser"));
    }

    // ---------------------------------------------------------------- config
    void absentZonesMeanTheFourDefaultsAndNothingIsWritten() {
        // A file shaped like a real person's before this change: pins, size small, no zones key.
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        const QByteArray before = R"({"attached":false,"autohide":false,"hideInTiling":true,"magnify":false,"outputs":"primary",
            "pinned":["kitty","my.taos.dashboard"],"position":"bottom","size":"small"})";
        writeFile(p, before);
        DockConfig c;
        QVERIFY(DockConfigFile::read(p, &c));
        QVERIFY(!c.zonesSet);
        QCOMPARE(c.zones, DockZones::defaults());
        QCOMPARE(c.zoneStyle, QStringLiteral("theme"));
        QCOMPARE(DockZones::summary(c.zones), QStringLiteral("pinned open system custom"));
        QCOMPARE(c.zones[2].items, (QStringList{QStringLiteral("status"), QStringLiteral("pill")}));
        QVERIFY(c.zones.last().items.isEmpty());
        QCOMPARE(c.pinned, (QStringList{QStringLiteral("kitty"), QStringLiteral("my.taos.dashboard")}));
        // Reading never writes: the file is byte for byte what it was.
        QFile f(p); QVERIFY(f.open(QIODevice::ReadOnly)); QCOMPARE(f.readAll(), before);
        // An unrelated `set` keeps zones absent (no write of defaults on upgrade).
        QString out, err;
        QCOMPARE(DockCli::run({QStringLiteral("set"), QStringLiteral("size"), QStringLiteral("medium")}, p, &out, &err), 0);
        QFile g(p); QVERIFY(g.open(QIODevice::ReadOnly));
        const QJsonObject o = QJsonDocument::fromJson(g.readAll()).object();
        QVERIFY(!o.contains(QStringLiteral("zones")));
        QVERIFY(!o.contains(QStringLiteral("zoneStyle")));
    }
    void readerSanitisesZones() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        writeFile(p, R"({"zones":[{"id":"open","show":false},{"id":"bogus"},{"id":"open","show":true},
            {"id":"custom","items":["clock","nope","clock","downloads"]},{"id":"system","items":["search",7,"apps"]}],
            "zoneStyle":"sparkly"})");
        DockConfig c;
        QVERIFY(DockConfigFile::read(p, &c));
        QVERIFY(c.zonesSet);
        QCOMPARE(DockZones::summary(c.zones), QStringLiteral("-open custom system pinned"));   // bad + duplicate dropped, pinned added
        QCOMPARE(c.zones[1].items, (QStringList{QStringLiteral("clock"), QStringLiteral("downloads")}));
        QCOMPARE(c.zones[2].items, (QStringList{QStringLiteral("search"), QStringLiteral("apps"), QStringLiteral("status"), QStringLiteral("pill")}));
        QCOMPARE(c.zoneStyle, QStringLiteral("theme"));                                        // a bad style is the default
    }
    void oldDockJsonMigratesStatusOnceAndRemembersRemoval() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        // Stored dock.json from before the status island existed (no "status", no "statusMigrated").
        writeFile(p, R"({"zones":[{"id":"system","show":true,"items":["apps","search","overview","notifications"]}]})");
        DockConfig c;
        QVERIFY(DockConfigFile::read(p, &c));
        const int si = DockZones::indexOf(c.zones, QStringLiteral("system"));
        QVERIFY(si >= 0);
        QVERIFY(c.zones[si].items.contains(QStringLiteral("status")));
        QVERIFY(c.statusMigrated);

        // Removing "status" and saving remembers the choice on subsequent reads.
        QString err;
        QVERIFY(DockZones::removeItem(&c.zones, QStringLiteral("system"), QStringLiteral("status"), &err));
        QVERIFY(DockConfigFile::write(p, c));
        DockConfig r;
        QVERIFY(DockConfigFile::read(p, &r));
        const int rsi = DockZones::indexOf(r.zones, QStringLiteral("system"));
        QVERIFY(rsi >= 0);
        QVERIFY(!r.zones[rsi].items.contains(QStringLiteral("status")));
        QVERIFY(r.statusMigrated);

        // Model reflects removal and hidden system zone (so DockManager::showsStatusIsland() drops presence).
        DockModel m;
        m.setIndex(&idx);
        m.setZones(r.zones);
        QCOMPARE(m.rowForKey(QStringLiteral("system:status")), -1);

        QVector<DockZone> hidden = DockZones::defaults();
        QVERIFY(DockZones::setShown(&hidden, QStringLiteral("system"), false, &err));
        m.setZones(hidden);
        QCOMPARE(m.rowForKey(QStringLiteral("system:status")), -1);
    }
    void zonesRoundTrip() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        DockConfig c;
        QVERIFY(DockZones::setShown(&c.zones, QStringLiteral("custom"), false, nullptr));
        QVERIFY(DockZones::move(&c.zones, QStringLiteral("open"), 0, nullptr));
        c.zonesSet = true;
        c.zoneStyle = QStringLiteral("dividers");
        QVERIFY(DockConfigFile::write(p, c));
        DockConfig r;
        QVERIFY(DockConfigFile::read(p, &r));
        QVERIFY(r == c);
        QCOMPARE(DockZones::summary(r.zones), QStringLiteral("open pinned system -custom"));
    }
    void appsFirstDefaultMigrationAndCustomOrder() {
        QTemporaryDir d;
        // 1. New install (no zones in dock.json): apps island (pinned+open) is first, status (system) follows.
        const QString pNew = d.path() + QStringLiteral("/new.json");
        writeFile(pNew, R"({"size":"small"})");
        DockConfig cNew;
        QVERIFY(DockConfigFile::read(pNew, &cNew));
        QCOMPARE(DockZones::summary(cNew.zones), QStringLiteral("pinned open system custom"));

        // 2. Existing dock.json still holding the old default order (system pinned open custom) migrates to apps first.
        const QString pOld = d.path() + QStringLiteral("/old.json");
        writeFile(pOld, R"({"zones":[{"id":"system","show":true,"items":["status"]},{"id":"pinned","show":true},{"id":"open","show":true},{"id":"custom","show":true,"items":[]}]})");
        DockConfig cOld;
        QVERIFY(DockConfigFile::read(pOld, &cOld));
        QCOMPARE(DockZones::summary(cOld.zones), QStringLiteral("pinned open system custom"));
        QVERIFY(cOld.appsFirstMigrated);

        // 3. An order a person has changed stays untouched.
        const QString pCustom = d.path() + QStringLiteral("/custom.json");
        writeFile(pCustom, R"({"zones":[{"id":"system","show":true,"items":["status"]},{"id":"custom","show":true,"items":["downloads"]},{"id":"pinned","show":true},{"id":"open","show":true}]})");
        DockConfig cCustom;
        QVERIFY(DockConfigFile::read(pCustom, &cCustom));
        QCOMPARE(DockZones::summary(cCustom.zones), QStringLiteral("system custom pinned open"));
    }
    void editsRefuseWhatTheZoneCannotHold() {
        QVector<DockZone> z = DockZones::defaults();
        QString e;
        QVERIFY(!DockZones::addItem(&z, QStringLiteral("pinned"), QStringLiteral("clock"), -1, &e));   // pinned is derived
        QVERIFY(!DockZones::addItem(&z, QStringLiteral("custom"), QStringLiteral("search"), -1, &e));  // a system item
        QVERIFY(DockZones::addItem(&z, QStringLiteral("custom"), QStringLiteral("downloads"), -1, &e));
        QVERIFY(!DockZones::addItem(&z, QStringLiteral("custom"), QStringLiteral("downloads"), -1, &e)); // already there
        QVERIFY(DockZones::addItem(&z, QStringLiteral("custom"), QStringLiteral("clock"), 0, &e));
        QCOMPARE(z[3].items, (QStringList{QStringLiteral("clock"), QStringLiteral("downloads")}));
        QVERIFY(DockZones::addItem(&z, QStringLiteral("system"), QStringLiteral("search"), -1, &e));
        QVERIFY(DockZones::removeItem(&z, QStringLiteral("system"), QStringLiteral("search"), &e));
        QVERIFY(!DockZones::removeItem(&z, QStringLiteral("system"), QStringLiteral("search"), &e));
        QVERIFY(!DockZones::setShown(&z, QStringLiteral("nowhere"), false, &e));
        QVERIFY(!DockZones::move(&z, QStringLiteral("open"), 4, &e));
    }
    void effectiveStyleFollowsPersonThenThemeThenPills() {
        QCOMPARE(DockZones::effectiveStyle(QStringLiteral("theme"), QString(), false), QStringLiteral("pills"));
        QCOMPARE(DockZones::effectiveStyle(QStringLiteral("theme"), QStringLiteral("dividers"), false), QStringLiteral("dividers"));
        QCOMPARE(DockZones::effectiveStyle(QStringLiteral("gaps"), QStringLiteral("dividers"), false), QStringLiteral("gaps"));
        QCOMPARE(DockZones::effectiveStyle(QStringLiteral("pills"), QStringLiteral("pills"), true), QStringLiteral("gaps"));   // cells
    }

    // ---------------------------------------------------------------- CLI (the agent path)
    // `taos-dock set zones "<order>"`: the order and on/off in one line, the same words `get zones` prints. A leading
    // minus hides a zone; every zone must be named once; the items of each zone are kept.
    void setZonesTakesTheGetLine() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        QString out, err;
        auto run = [&](QStringList a) { out.clear(); err.clear(); return DockCli::run(a, p, &out, &err); };
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("zones"), QStringLiteral("pinned system -open custom")}), 0);
        QCOMPARE(run({QStringLiteral("get"), QStringLiteral("zones")}), 0);
        QCOMPARE(out.trimmed(), QStringLiteral("pinned system -open custom"));
        DockConfig c;
        QVERIFY(DockConfigFile::read(p, &c));
        QCOMPARE(c.zones[1].items, DockZones::defaults()[2].items);   // System kept its items
        QVERIFY(c.zonesSet);
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("zones"), QStringLiteral("pinned system")}), 1);   // all four, once each
        QVERIFY2(err.contains(QStringLiteral("system, pinned, open and custom")), qPrintable(err));
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("zones"), QStringLiteral("pinned system open open")}), 1);
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("zones"), QStringLiteral("pinned system open dock")}), 1);
        QVERIFY(DockConfigFile::read(p, &c));
        QCOMPARE(DockZones::summary(c.zones), QStringLiteral("pinned system -open custom"));   // a refusal writes nothing
    }
    void cliZoneVerbs() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        QString out, err;
        auto run = [&](QStringList a) { out.clear(); err.clear(); return DockCli::run(a, p, &out, &err, {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")}); };
        QCOMPARE(run({QStringLiteral("zones")}), 0);
        QVERIFY(out.contains(QStringLiteral("system\ton\tstatus pill\n")));
        QCOMPARE(run({QStringLiteral("zone"), QStringLiteral("hide"), QStringLiteral("open")}), 0);
        QCOMPARE(run({QStringLiteral("zone"), QStringLiteral("move"), QStringLiteral("custom"), QStringLiteral("0")}), 0);
        QCOMPARE(run({QStringLiteral("zone"), QStringLiteral("add"), QStringLiteral("custom"), QStringLiteral("downloads")}), 0);
        QCOMPARE(run({QStringLiteral("zone"), QStringLiteral("add"), QStringLiteral("custom"), QStringLiteral("clock")}), 0);
        QCOMPARE(run({QStringLiteral("zone"), QStringLiteral("remove"), QStringLiteral("system"), QStringLiteral("status")}), 0);
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("zoneStyle"), QStringLiteral("gaps")}), 0);
        QCOMPARE(run({QStringLiteral("get"), QStringLiteral("zones")}), 0);
        QCOMPARE(out, QStringLiteral("custom pinned -open system\n"));
        QCOMPARE(run({QStringLiteral("get"), QStringLiteral("zoneStyle")}), 0);
        QCOMPARE(out, QStringLiteral("gaps\n"));
        QCOMPARE(run({QStringLiteral("zones"), QStringLiteral("--json")}), 0);
        const QJsonArray a = QJsonDocument::fromJson(out.toUtf8()).object().value(QStringLiteral("zones")).toArray();
        QCOMPARE(a.size(), 4);
        QCOMPARE(a[0].toObject().value(QStringLiteral("items")).toArray().size(), 2);   // downloads, clock
        QCOMPARE(a[0].toObject().value(QStringLiteral("label")).toString(), QStringLiteral("Custom"));
        QCOMPARE(a[2].toObject().value(QStringLiteral("show")).toBool(), false);
        // `get` with no key lists the new keys too
        QCOMPARE(run({QStringLiteral("get")}), 0);
        QVERIFY(out.contains(QStringLiteral("zoneStyle gaps\n")));
        QVERIFY(out.contains(QStringLiteral("zones custom pinned -open system\n")));
        // refusals say why and change nothing
        QCOMPARE(run({QStringLiteral("zone"), QStringLiteral("add"), QStringLiteral("pinned"), QStringLiteral("clock")}), 1);
        QVERIFY(err.contains(QStringLiteral("pinned")));
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("zoneStyle"), QStringLiteral("loud")}), 1);
        QVERIFY(err.contains(QStringLiteral("theme, pills, dividers or gaps")));
        QCOMPARE(run({QStringLiteral("zone"), QStringLiteral("shout"), QStringLiteral("open")}), 1);
    }

    // ---------------------------------------------------------------- model
    void modelOrdersRowsByZoneWithKinds() {
        DockModel m;
        m.setIndex(&idx);
        m.setPinned({QStringLiteral("files"), QStringLiteral("foot")});
        m.setWindows({win(2, "foot", "sh", true), win(4, "browser", "docs"), win(5, "browser", "min", false, true)});
        // Default row order: apps island FIRST (2x2 launcher + pinned + open), then status island, then pill island. No empty custom island.
        QCOMPARE(keys(m), (QStringList{QStringLiteral("apps:apps"), QStringLiteral("files"), QStringLiteral("foot"),
                                       QStringLiteral("browser"), QStringLiteral("win:5"), QStringLiteral("system:status"), QStringLiteral("system:pill")}));
        QCOMPARE(zonesOf(m), (QStringList{QStringLiteral("apps"), QStringLiteral("pinned"), QStringLiteral("pinned"),
                                          QStringLiteral("open"), QStringLiteral("open"), QStringLiteral("system"), QStringLiteral("system")}));
        QCOMPARE(m.data(m.index(0), DockModel::KindRole).toString(), QStringLiteral("apps"));
        QCOMPARE(m.data(m.index(4), DockModel::KindRole).toString(), QStringLiteral("minimised"));
        QCOMPARE(m.data(m.index(5), DockModel::KindRole).toString(), QStringLiteral("system"));
        QCOMPARE(m.data(m.index(3), DockModel::RowRole).toInt(), 3);
        QCOMPARE(m.pinnedStart(), 1);
        QCOMPARE(m.pinnedCount(), 2);
        const QVector<DockModel::ZoneRun> runs = m.zoneRuns();
        QCOMPARE(runs.size(), 3);
        QCOMPARE(runs[0].zone, QStringLiteral("apps"));
        QCOMPARE(runs[0].first, 0);
        QCOMPARE(runs[0].count, 5);
        QCOMPARE(runs[1].zone, QStringLiteral("system"));
        QCOMPARE(runs[1].count, 1);
        QCOMPARE(runs[2].zone, QStringLiteral("pill"));
        QCOMPARE(runs[2].count, 1);
        // the apps cell is first: a click on it asks for the launcher
        QCOMPARE(m.primaryAction(0).type, DockAction::System);
        QCOMPARE(m.primaryAction(0).item, QStringLiteral("apps"));
    }
    void storedDockJsonKeepsZonesAndSize() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        writeFile(p, R"({"size":"large","zones":[{"id":"system","show":true,"items":["apps","search","status"]},{"id":"custom","show":true,"items":["downloads"]},{"id":"pinned","show":true},{"id":"open","show":true}]})");
        DockConfig c;
        QVERIFY(DockConfigFile::read(p, &c));
        QCOMPARE(c.size, QStringLiteral("large"));
        QVERIFY(c.zonesSet);
        QCOMPARE(DockZones::summary(c.zones), QStringLiteral("system custom pinned open"));
        QCOMPARE(c.zones[0].items, (QStringList{QStringLiteral("apps"), QStringLiteral("search"), QStringLiteral("status"), QStringLiteral("pill")}));
        QCOMPARE(c.zones[1].items, QStringList{QStringLiteral("downloads")});
    }
    void hiddenAndEmptyZonesAreNotDrawn() {
        DockModel m;
        m.setIndex(&idx);
        m.setPinned({QStringLiteral("files"), QStringLiteral("foot")});
        QVector<DockZone> z = DockZones::defaults();
        DockZones::setShown(&z, QStringLiteral("pinned"), false, nullptr);
        m.setZones(z);
        m.setWindows({win(2, "foot", "sh", true)});
        // no custom run (empty), no pinned run (hidden); the running pinned app still shows in the apps island
        QStringList runZones;
        for (const DockModel::ZoneRun &r : m.zoneRuns()) runZones << r.zone;
        QCOMPARE(runZones, (QStringList{QStringLiteral("apps"), QStringLiteral("system"), QStringLiteral("pill")}));
        QCOMPARE(keys(m), (QStringList{QStringLiteral("apps:apps"), QStringLiteral("foot"), QStringLiteral("system:status"), QStringLiteral("system:pill")}));
        QCOMPARE(m.items()[1].zone, QStringLiteral("open"));
        QCOMPARE(m.pinnedStart(), -1);
        // no open zone: a running app that is not pinned has nowhere to go
        DockZones::setShown(&z, QStringLiteral("pinned"), true, nullptr);
        DockZones::setShown(&z, QStringLiteral("open"), false, nullptr);
        m.setZones(z);
        m.setWindows({win(4, "browser", "docs", true)});
        QVERIFY(!keys(m).contains(QStringLiteral("browser")));
    }
    // Notifications pinned as an app: one bell, not two. The System zone's item steps aside and the pinned icon carries
    // the badge and says the count; unpinned, the System item is back.
    void pinnedNotificationsAppIsTheOnlyBell() {
        DockModel m;
        QVector<DockZone> withBell = DockZones::defaults();
        DockZones::addItem(&withBell, QStringLiteral("system"), QStringLiteral("notifications"), -1, nullptr);
        m.setZones(withBell);
        idx.add(entry("my.taos.notifications", "Notifications"));
        m.setIndex(&idx);
        m.setNotificationCount(3);
        m.setPinned({QStringLiteral("files"), QStringLiteral("my.taos.notifications")});
        QCOMPARE(m.rowForKey(QStringLiteral("system:notifications")), -1);
        const int app = m.rowForKey(QStringLiteral("my.taos.notifications"));
        QVERIFY(app >= 0);
        QCOMPARE(m.data(m.index(app), DockModel::BadgeRole).toInt(), 3);
        QCOMPARE(m.data(m.index(app), m.roleNames().key("itemId")).toString(), QStringLiteral("notifications"));   // drawn with the badge
        QVERIFY(m.data(m.index(app), DockModel::AccessibleRole).toString().endsWith(QStringLiteral(", 3 unread")));
        QCOMPARE(m.data(m.index(app), DockModel::TooltipDetailRole).toString(), QStringLiteral("This computer"));   // the tip keeps its location
        // the Pinned zone hidden: the System bell is the only way in, so it comes back
        QVector<DockZone> z = withBell;
        DockZones::setShown(&z, QStringLiteral("pinned"), false, nullptr);
        m.setZones(z);
        QVERIFY(m.rowForKey(QStringLiteral("system:notifications")) >= 0);
        m.setZones(withBell);
        m.setPinned({QStringLiteral("files")});
        QVERIFY(m.rowForKey(QStringLiteral("system:notifications")) >= 0);
    }
    void systemItemsSayWhatTheyAreAndUnknownIsNotZero() {
        DockModel m;
        QVector<DockZone> z = DockZones::defaults();
        DockZones::addItem(&z, QStringLiteral("system"), QStringLiteral("apps"), 0, nullptr);
        DockZones::addItem(&z, QStringLiteral("system"), QStringLiteral("overview"), 1, nullptr);
        DockZones::addItem(&z, QStringLiteral("system"), QStringLiteral("notifications"), 2, nullptr);
        DockZones::addItem(&z, QStringLiteral("custom"), QStringLiteral("downloads"), 0, nullptr);
        m.setZones(z);
        m.setIndex(&idx);
        m.setPinned({});
        const int n = m.rowForKey(QStringLiteral("system:notifications"));
        QCOMPARE(m.data(m.index(n), DockModel::AccessibleRole).toString(), QStringLiteral("Notifications"));   // count unknown
        QCOMPARE(m.data(m.index(n), DockModel::BadgeRole).toInt(), -1);
        m.setNotificationCount(0);
        QCOMPARE(m.data(m.index(n), DockModel::AccessibleRole).toString(), QStringLiteral("Notifications, none unread"));
        m.setNotificationCount(3);
        QCOMPARE(m.data(m.index(n), DockModel::AccessibleRole).toString(), QStringLiteral("Notifications, 3 unread"));
        QCOMPARE(m.data(m.index(n), DockModel::BadgeRole).toInt(), 3);
        QCOMPARE(m.data(m.index(n), DockModel::TooltipDetailRole).toString(), QStringLiteral("3 unread"));
        const int dl = m.rowForKey(QStringLiteral("custom:downloads"));
        QCOMPARE(m.data(m.index(dl), DockModel::AccessibleRole).toString(), QStringLiteral("Downloads"));
        m.setDownloads(2, QStringLiteral("report.pdf"));
        QCOMPARE(m.data(m.index(dl), DockModel::AccessibleRole).toString(), QStringLiteral("Downloads, 2 items, newest report.pdf"));
        const int appsIdx = m.rowForKey(QStringLiteral("system:apps"));
        const int ovIdx = m.rowForKey(QStringLiteral("system:overview"));
        QCOMPARE(m.data(m.index(appsIdx), DockModel::AccessibleRole).toString(), QStringLiteral("Apps, open the app menu"));
        QCOMPARE(m.data(m.index(ovIdx), DockModel::AccessibleRole).toString(), QStringLiteral("Overview, show all windows and desktops"));
    }

    // ---------------------------------------------------------------- menus
    void appIconMenuHasNoDockOptions() {
        DockModel m;
        QVector<DockZone> z = DockZones::defaults();
        DockZones::addItem(&z, QStringLiteral("system"), QStringLiteral("search"), -1, nullptr);
        DockZones::addItem(&z, QStringLiteral("custom"), QStringLiteral("downloads"), -1, nullptr);
        m.setZones(z);
        m.setIndex(&idx);
        m.setPinned({QStringLiteral("files")});
        m.setWindows({win(4, "browser", "docs", true), win(5, "browser", "two"), win(6, "foot", "min", false, true)});
        for (const QString &k : {QStringLiteral("files"), QStringLiteral("browser"), QStringLiteral("win:6"), QStringLiteral("system:search"),
                                 QStringLiteral("custom:downloads")}) {
            const QVector<DockMenuRow> rows = m.menuFor(m.rowForKey(k));
            QVERIFY2(!rows.isEmpty(), qPrintable(k));
            QVERIFY2(!anyDockOption(rows), qPrintable(QStringLiteral("dock options on the menu of ") + k));
        }
        // a system item or widget: its action, then Remove from Dock
        QCOMPARE(ids(m.menuFor(m.rowForKey(QStringLiteral("system:search")))), (QStringList{QStringLiteral("item-open"), QString(), QStringLiteral("zone-remove")}));
    }
    void emptyDockMenuCarriesTheDockOptions() {
        DockConfig c;
        const QVector<DockMenuRow> rows = DockStripMenu::rows(c, QStringLiteral("pills"));
        const QStringList top = ids(rows);
        QVERIFY(top.contains(QStringLiteral("zones")));
        QVERIFY(top.contains(QStringLiteral("zone-style")));
        QVERIFY(top.contains(QStringLiteral("position")));
        QVERIFY(top.contains(QStringLiteral("settings")));
        const DockMenuRow &zones = rows[top.indexOf(QStringLiteral("zones"))];
        QCOMPARE(ids(zones.children), (QStringList{QStringLiteral("zone-toggle:pinned"), QStringLiteral("zone-toggle:open"),
                                                   QStringLiteral("zone-toggle:system"), QStringLiteral("zone-toggle:custom")}));
        QVERIFY(zones.children[0].checkable && zones.children[0].current);
        const DockMenuRow &style = rows[top.indexOf(QStringLiteral("zone-style"))];
        QCOMPARE(ids(style.children), (QStringList{QStringLiteral("dock-set:zoneStyle:theme"), QStringLiteral("dock-set:zoneStyle:pills"),
                                                   QStringLiteral("dock-set:zoneStyle:dividers"), QStringLiteral("dock-set:zoneStyle:gaps")}));
        QVERIFY(style.children[0].current);                 // "theme" is the person's setting
        QCOMPARE(style.children[0].text, QStringLiteral("Theme default (Pills)"));
        // invoking a row writes the setting through the same edits as the CLI
        DockConfig e = c;
        QVERIFY(DockStripMenu::apply(QStringLiteral("zone-toggle:open"), &e));
        QVERIFY(e.zonesSet);
        QCOMPARE(DockZones::summary(e.zones), QStringLiteral("pinned -open system custom"));
        QVERIFY(DockStripMenu::apply(QStringLiteral("dock-set:zoneStyle:dividers"), &e));
        QCOMPARE(e.zoneStyle, QStringLiteral("dividers"));
        QVERIFY(DockStripMenu::apply(QStringLiteral("dock-set:magnify:true"), &e));
        QCOMPARE(e.magnify, QStringLiteral("true"));
        QVERIFY(!DockStripMenu::apply(QStringLiteral("dock-set:size:huge"), &e));
    }

    // ---------------------------------------------------------------- live readouts
    void downloadsWatchCountsAndNamesTheNewest() {
        QTemporaryDir d;
        DownloadsWatch missing(d.path() + QStringLiteral("/nope"));
        QCOMPARE(missing.count(), -1);                       // no folder: unknown, not empty
        DownloadsWatch w(d.path());
        QCOMPARE(w.count(), 0);
        QSignalSpy spy(&w, &DownloadsWatch::changed);
        writeFile(d.path() + QStringLiteral("/old.txt"), "a");
        QTest::qWait(20);
        QFile n(d.path() + QStringLiteral("/report.pdf"));
        QVERIFY(n.open(QIODevice::WriteOnly)); n.write("b"); n.close();
        QVERIFY(n.open(QIODevice::ReadWrite)); n.setFileTime(QDateTime::currentDateTime().addSecs(60), QFileDevice::FileModificationTime); n.close();
        QTRY_COMPARE(w.count(), 2);
        QCOMPARE(w.newest(), QStringLiteral("report.pdf"));
        QVERIFY(spy.count() >= 1);
    }
    void notificationCountReadsTheRouteAnswerOnly() {
        QCOMPARE(NotifyCountSource::parse("<span class='notif-badge' data-count='4'>4</span>"), 4);
        QCOMPARE(NotifyCountSource::parse("<span class='notif-badge' data-count='0'></span>"), 0);
        QCOMPARE(NotifyCountSource::parse("<html>captive portal</html>"), -1);   // not the route's answer: unknown
    }

    // ---------------------------------------------------------------- geometry
    void pillsAreSeparateSegmentsOnTheFourPixelGrid() {
        LayoutInput in;
        in.size = QStringLiteral("small");                  // cell 32, stripCross 40, pillPadding 14, pillGap 9, pillItemGap 9 (41 px pitch)
        in.zoneStyle = QStringLiteral("pills");
        in.zones = {{2, 2}, {2, 2, 2}, {2}, {3}};           // half-cell units: a clock is a cell and a half
        const Layout l = DockLayout::compute(in);
        QCOMPARE(l.zoneRects.size(), 4);
        // pill 0: 14 + 32 + 9 + 32 + 14 = 101; then a 9 px gap -> pill 1 at 110
        QCOMPARE(l.zoneRects[0], QRect(0, 0, 101, 40));
        QCOMPARE(l.zoneRects[1].x(), 110);
        QCOMPARE(l.zoneRects[1].width(), 14 + 3 * 32 + 2 * 9 + 14);
        QCOMPARE(l.zoneRects[3].width(), 14 + 48 + 14);
        QCOMPARE(l.stripMain, l.zoneRects[3].x() + l.zoneRects[3].width());
        QCOMPARE(l.itemSlots.size(), 7);
        QCOMPARE(l.itemSlots[0], QPoint(14, 32));
        QCOMPARE(l.itemSlots[1], QPoint(14 + 32 + 9, 32));  // 41 px pitch between icons
        QCOMPARE(l.itemSlots[2], QPoint(110 + 14, 32));
        QCOMPARE(l.itemSlots[6].y(), 48);
        // vertical: the pills stack top to bottom
        in.position = QStringLiteral("left");
        const Layout v = DockLayout::compute(in);
        QCOMPARE(v.zoneRects[1], QRect(0, 110, 40, 14 + 3 * 32 + 2 * 9 + 14));
        QCOMPARE(v.itemSlots[6].y(), 32);                   // a widget is one cell tall on a side dock
    }
    void aLongDockShrinksItsIconsToFitTheScreen() {
        LayoutInput in;
        in.position = QStringLiteral("left");
        in.size = QStringLiteral("large");
        in.output = QSize(1920, 1080);
        in.zones = {{2, 2, 2, 2}, QVector<int>(12, 2), QVector<int>(4, 2), {2}};   // 21 items: too tall for 48 px icons (slot 55)
        const Layout l = DockLayout::compute(in);
        QVERIFY2(l.iconSize < 48, "the icons shrink");
        QVERIFY(l.iconSize >= DockLayout::kMinIcon);
        QVERIFY2(l.stripMain <= 1080 - 16, "and the whole dock is on screen");
        const QPoint last = l.itemSlots.last();
        QVERIFY(last.x() + last.y() <= l.stripMain);
        in.zones = {{2, 2, 2, 2}, QVector<int>(6, 2), {2}, {2}};                   // 12 items fit: they keep their size
        QCOMPARE(DockLayout::compute(in).iconSize, 48);
    }
    void dividersAndGapsAreOneStrip() {
        LayoutInput in;
        in.size = QStringLiteral("small");
        in.zoneStyle = QStringLiteral("dividers");
        in.zones = {{2, 2}, {2}};
        Layout l = DockLayout::compute(in);
        QCOMPARE(l.zoneRects[0], QRect(14, 0, 64, 40));     // a zone's span: its items
        QCOMPARE(l.itemSlots[0].x(), 14);                   // the strip's own padding
        QCOMPARE(l.itemSlots[2].x(), 14 + 64 + 16);         // one 16 px divider slot
        QCOMPARE(l.dividers, QVector<int>{14 + 64 + 8});    // the hairline, centred in its slot
        QCOMPARE(l.stripMain, 14 + 64 + 16 + 32 + 14);
        in.zoneStyle = QStringLiteral("gaps");
        l = DockLayout::compute(in);
        QVERIFY(l.dividers.isEmpty());
        QCOMPARE(l.itemSlots[2].x(), 14 + 64 + 16);
    }
};

QTEST_GUILESS_MAIN(DockZonesTest)
#include "test_dockzones.moc"

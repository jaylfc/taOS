// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <memory>

#include "dockmodel.h"
#include "swayengine.h"
#include "location.h"

static DesktopEntry entry(const char *id, const char *name, const char *wm = "", bool single = false, bool newWin = false) {
    DesktopEntry e;
    e.id = QString::fromLatin1(id); e.name = QString::fromLatin1(name); e.exec = e.id; e.icon = e.id;
    e.startupWMClass = QString::fromLatin1(wm); e.singleMainWindow = single;
    if (newWin) e.actions.append({QStringLiteral("new-window"), QStringLiteral("New Window"), e.id + QStringLiteral(" --new")});
    return e;
}
static WindowInfo win(int id, const char *app, const char *title, bool focused = false, bool min = false) {
    WindowInfo w;
    w.id = id; w.appId = QString::fromLatin1(app); w.title = QString::fromLatin1(title); w.focused = focused; w.minimised = min; w.workspace = QStringLiteral("1");
    return w;
}

// These tests are about the app rows (Pinned and Open). The System and Custom zones add their own rows in front and
// behind; test_dockzones covers them, so here the model shows only the two app zones and row numbers stay app rows.
static QVector<DockZone> appZones() {
    QVector<DockZone> z = DockZones::defaults();
    DockZones::addItem(&z, QStringLiteral("system"), QStringLiteral("apps"), -1, nullptr);
    DockZones::setShown(&z, QStringLiteral("system"), false, nullptr);
    DockZones::setShown(&z, QStringLiteral("custom"), false, nullptr);
    return z;
}

class DockModelTest : public QObject {
    Q_OBJECT
    DesktopIndex idx;
    std::unique_ptr<DockModel> mp;
    QStringList keys() { QStringList k; for (const DockItem &i : mp->items()) k << i.key; return k; }
private slots:
    void init() {
        idx = DesktopIndex();
        idx.add(entry("files", "Files"));
        idx.add(entry("foot", "Terminal"));
        idx.add(entry("act", "Activity", "act.app", true));
        idx.add(entry("browser", "Browser", "", false, true));
        mp.reset(new DockModel);
        mp->setZones(appZones());
        mp->setIndex(&idx);
        mp->setPinned({QStringLiteral("files"), QStringLiteral("foot"), QStringLiteral("act"), QStringLiteral("gone")});   // "gone" is not installed
    }
    void orderingPinnedThenRunningThenMinimised() {
        mp->setWindows({win(4, "browser", "docs"), win(2, "foot", "sh", true), win(9, "mystery", "x"), win(3, "browser", "min", false, true), win(7, "foot", "min2", false, true)});
        QCOMPARE(keys(), (QStringList{QStringLiteral("files"), QStringLiteral("foot"), QStringLiteral("act"),
                                      QStringLiteral("browser"), QStringLiteral("app:mystery"),
                                      QStringLiteral("win:3"), QStringLiteral("win:7")}));   // no separator row: the zones draw the gaps
        QVERIFY(mp->items()[1].running && mp->items()[1].focused && mp->items()[1].pinned);
        QVERIFY(!mp->items()[0].running);
        QCOMPARE(mp->items()[1].windows.size(), 2);             // minimised windows count for their app
        QCOMPARE(mp->items()[1].minimisedCount, 1);
        QCOMPARE(mp->items()[5].kind, DockItem::Minimised);
        QCOMPARE(mp->items()[5].title, QStringLiteral("min"));
        QCOMPARE(mp->items()[5].zone, QStringLiteral("open"));
        QCOMPARE(mp->pinnedCount(), 3);                          // the uninstalled pin is hidden, not lost
        QVERIFY(mp->pinnedList().contains(QStringLiteral("gone")));
    }
    void minimisedWindowsJoinTheOpenZone() {
        mp->setWindows({win(2, "foot", "sh", true), win(3, "foot", "m", false, true)});
        QCOMPARE(mp->items().last().key, QStringLiteral("win:3"));
        QCOMPARE(mp->items().last().zone, QStringLiteral("open"));
    }
    void accessibleNames() {
        mp->setWindows({win(1, "act.app", "A", true), win(2, "act.app", "B"), win(3, "foot", "t", false, true)});
        QCOMPARE(mp->data(mp->index(2), DockModel::AccessibleRole).toString(), QStringLiteral("Activity, running, 2 windows, focused"));
        QCOMPARE(mp->data(mp->index(0), DockModel::AccessibleRole).toString(), QStringLiteral("Files, not running"));
        QVERIFY(mp->data(mp->index(1), DockModel::AccessibleRole).toString().startsWith(QStringLiteral("Terminal, running, 1 window")));
        QCOMPARE(mp->items().last().kind, DockItem::Minimised);
        QVERIFY(DockModel::accessibleName(mp->items().last()).contains(QStringLiteral("minimised")));
    }
    void clickNotRunningLaunches() {
        mp->setWindows({});
        const DockAction a = mp->primaryAction(0);
        QCOMPARE(a.type, DockAction::Launch);
        QCOMPARE(a.desktopId, QStringLiteral("files"));
        mp->setLaunching(QStringLiteral("files"), true);
        QVERIFY(mp->items()[0].launching);
        QCOMPARE(mp->primaryAction(0).type, DockAction::None);   // already starting: no second launch
        mp->setWindows({win(1, "files", "Files")});              // the window appears: the pulse ends
        QVERIFY(!mp->items()[0].launching);
        QVERIFY(!mp->launching(QStringLiteral("files")));
    }
    void clickRunningFocusesThenMinimisesThenRestores() {
        mp->setWindows({win(5, "foot", "sh")});                  // not focused
        DockAction a = mp->primaryAction(1);
        QCOMPARE(a.type, DockAction::Focus);
        QCOMPARE(a.windowId, 5);
        mp->setWindows({win(5, "foot", "sh", true)});            // focused now: toggle
        a = mp->primaryAction(1);
        QCOMPARE(a.type, DockAction::Minimise);
        QCOMPARE(a.windowId, 5);
        mp->setWindows({win(5, "foot", "sh", false, true)});     // minimised: click restores
        a = mp->primaryAction(1);
        QCOMPARE(a.type, DockAction::Restore);
        QCOMPARE(a.windowId, 5);
        // the minimised item in the Open zone restores too
        QCOMPARE(mp->primaryAction(mp->rowForKey(QStringLiteral("win:5"))).type, DockAction::Restore);
    }
    void clickPicksTheMostRecentWindow() {
        mp->setWindows({win(5, "foot", "a", true), win(6, "foot", "b")});
        mp->setWindows({win(5, "foot", "a"), win(6, "foot", "b", true)});   // 6 had focus last
        mp->setWindows({win(5, "foot", "a"), win(6, "foot", "b"), win(9, "files", "f", true)});   // focus is elsewhere now
        const DockAction a = mp->primaryAction(1);
        QCOMPARE(a.type, DockAction::Focus);
        QCOMPARE(a.windowId, 6);
    }
    void clickCyclesSeveralWindows() {
        mp->setWindows({win(5, "foot", "a", true), win(6, "foot", "b"), win(8, "foot", "c")});
        QCOMPARE(mp->primaryAction(1).windowId, 6);
        mp->setWindows({win(5, "foot", "a"), win(6, "foot", "b", true), win(8, "foot", "c")});
        QCOMPARE(mp->primaryAction(1).windowId, 8);
        mp->setWindows({win(5, "foot", "a"), win(6, "foot", "b"), win(8, "foot", "c", true)});
        QCOMPARE(mp->primaryAction(1).windowId, 5);              // wraps
        QCOMPARE(mp->primaryAction(1).type, DockAction::Focus);
        // cycling onto a minimised window restores it
        mp->setWindows({win(5, "foot", "a", false, true), win(6, "foot", "b"), win(8, "foot", "c", true)});
        QCOMPARE(mp->primaryAction(1).type, DockAction::Restore);
        QCOMPARE(mp->primaryAction(1).windowId, 5);
    }
    void toggleMinimiseOnlyForAFocusedSingleWindow() {
        mp->setWindows({win(5, "foot", "a", true), win(6, "foot", "b")});
        QVERIFY(mp->primaryAction(1).type != DockAction::Minimise);
    }
    void middleClick() {
        mp->setWindows({win(1, "browser", "b", true), win(2, "act.app", "a")});
        QCOMPARE(mp->middleAction(mp->rowForKey(QStringLiteral("browser"))).type, DockAction::NewWindow);
        QCOMPARE(mp->middleAction(mp->rowForKey(QStringLiteral("act"))).type, DockAction::None);   // single window app
        QCOMPARE(mp->middleAction(mp->rowForKey(QStringLiteral("files"))).type, DockAction::Launch);   // not running
    }
    // An app with no "New Window" action in its launcher file (kitty, foot) still opens a second window when it is
    // started again, unless it says SingleMainWindow. The menu offers it once the app is running; launch() then falls
    // back to the app's own Exec line.
    void newWindowWithoutAnAction() {
        mp->setWindows({win(1, "foot", "sh", true), win(2, "act", "a")});
        auto ids = [this](const char *key) {
            QStringList out;
            for (const DockMenuRow &r : mp->menuFor(mp->rowForKey(QString::fromLatin1(key)))) if (r.kind == DockMenuRow::Entry) out << r.id;
            return out;
        };
        QVERIFY(ids("foot").contains(QStringLiteral("new-window")));    // running, several windows allowed
        QVERIFY(!ids("act").contains(QStringLiteral("new-window")));    // SingleMainWindow=true
        mp->setWindows({});
        QVERIFY(!ids("foot").contains(QStringLiteral("new-window")));   // not running: a click opens it
    }
    void menus() {
        mp->setWindows({win(1, "browser", "docs", true), win(2, "browser", "mail", false, true)});
        QStringList ids;
        for (const DockMenuRow &r : mp->menuFor(mp->rowForKey(QStringLiteral("browser")))) if (r.kind == DockMenuRow::Entry) ids << r.id;
        QCOMPARE(ids, (QStringList{QStringLiteral("window:1"), QStringLiteral("window:2"), QStringLiteral("minimise-all"), QStringLiteral("new-window"),
                                   QStringLiteral("pin"), QStringLiteral("quit")}));   // no dock options on an app icon
        ids.clear();
        for (const DockMenuRow &r : mp->menuFor(mp->rowForKey(QStringLiteral("foot")))) if (r.kind == DockMenuRow::Entry) ids << r.id;
        QCOMPARE(ids, QStringList{QStringLiteral("unpin")});   // pinned, not running: no Quit, no windows
        ids.clear();
        for (const DockMenuRow &r : mp->menuFor(mp->rowForKey(QStringLiteral("win:2")))) if (r.kind == DockMenuRow::Entry) ids << r.id;
        QCOMPARE(ids, (QStringList{QStringLiteral("restore"), QStringLiteral("close")}));
        QVERIFY(mp->menuFor(-1).isEmpty());   // the strip's own menu is DockStripMenu
        QCOMPARE(mp->windowListFor(mp->rowForKey(QStringLiteral("browser"))).size(), 2);
    }
    // The window controls: one list, built in one place, for the single-window menu, the per-window submenu of an app
    // with several windows, and the Workbench taskbar button's menu.
    static QStringList ids(const QVector<DockMenuRow> &rows) { QStringList l; for (const DockMenuRow &r : rows) l << (r.kind == DockMenuRow::Separator ? QStringLiteral("-") : r.id); return l; }
    static const DockMenuRow *find(const QVector<DockMenuRow> &rows, const QString &id) { for (const DockMenuRow &r : rows) if (r.id == id) return &r; return nullptr; }
    void singleWindowControlsAtTheTopOfTheMenu() {
        WindowInfo w = win(5, "act.app", "Activity", true);
        w.floating = true;
        mp->setWindows({w});
        auto rows = mp->menuFor(mp->rowForKey(QStringLiteral("act")));
        QCOMPARE(ids(rows).mid(0, 9), (QStringList{QStringLiteral("window-min:5"), QStringLiteral("window-full:5"), QStringLiteral("window-fs:5"), QStringLiteral("-"),
                                                   QStringLiteral("window-bring:5"), QStringLiteral("window-reset:5"), QStringLiteral("window-spaces:5"), QStringLiteral("-"),
                                                   QStringLiteral("window-close:5")}));
        QCOMPARE(rows[0].text, QStringLiteral("Minimise"));
        QCOMPARE(rows[0].accessible, QStringLiteral("Minimise Activity"));
        QCOMPARE(rows[1].text, QStringLiteral("Maximise"));
        QCOMPARE(rows[2].text, QStringLiteral("Full screen"));
        QCOMPARE(rows[4].text, QStringLiteral("Bring here"));
        QCOMPARE(rows[4].accessible, QStringLiteral("Bring Activity here"));
        QCOMPARE(rows[5].text, QStringLiteral("Reset size"));
        QCOMPARE(rows[6].text, QStringLiteral("Move to space"));
        QVERIFY(!rows[6].children.isEmpty());
        QCOMPARE(rows[8].text, QStringLiteral("Close"));
        QVERIFY(rows[8].danger);
        QCOMPARE(rows[8].accessible, QStringLiteral("Close Activity"));
        for (const DockMenuRow &r : rows) QVERIFY(r.id != QLatin1String("quit"));   // one window: Close is Quit
        for (const DockMenuRow &r : rows) QVERIFY(r.id != QLatin1String("restore") || r.kind == DockMenuRow::Entry);
        // minimised: Restore; size and full screen wait for it; Bring here and Move to space work (they restore too)
        w.minimised = true;
        mp->setWindows({w});
        rows = mp->menuFor(mp->rowForKey(QStringLiteral("act")));
        QCOMPARE(rows[0].text, QStringLiteral("Restore"));
        QCOMPARE(rows[0].accessible, QStringLiteral("Restore Activity"));
        QVERIFY(!rows[1].enabled && !rows[2].enabled && !rows[5].enabled);
        QVERIFY(rows[4].enabled && rows[6].enabled);
        // maximised: Restore size; full screen: Exit full screen (and Maximise stays a Maximise)
        w.minimised = false; w.fullSize = true;
        mp->setWindows({w});
        rows = mp->menuFor(mp->rowForKey(QStringLiteral("act")));
        QCOMPARE(rows[1].text, QStringLiteral("Restore size"));
        QCOMPARE(rows[1].accessible, QStringLiteral("Restore size of Activity"));
        QCOMPARE(rows[2].text, QStringLiteral("Full screen"));
        w.fullSize = false; w.fullscreen = true;
        mp->setWindows({w});
        rows = mp->menuFor(mp->rowForKey(QStringLiteral("act")));
        QCOMPARE(rows[1].text, QStringLiteral("Maximise"));
        QCOMPARE(rows[2].text, QStringLiteral("Exit full screen"));
        QCOMPARE(rows[2].accessible, QStringLiteral("Exit full screen of Activity"));
        // a tiled window is sized by the layout: nothing to reset
        w.fullscreen = false; w.floating = false;
        mp->setWindows({w});
        QVERIFY(!mp->menuFor(mp->rowForKey(QStringLiteral("act")))[5].enabled);
    }
    void moveToSpaceListsTheSpacesAndANewOne() {
        WindowInfo w = win(5, "act.app", "Activity", true);
        w.floating = true;
        mp->setWindows({w});
        mp->setSpaces({{QStringLiteral("1"), true, true, 1}, {QStringLiteral("2"), false, false, 0}, {QStringLiteral("3: web"), false, false, 2}});
        const auto rows = mp->menuFor(mp->rowForKey(QStringLiteral("act")));
        const DockMenuRow *m = find(rows, QStringLiteral("window-spaces:5"));
        QVERIFY(m);
        QCOMPARE(ids(m->children), (QStringList{QStringLiteral("window-space:5:1"), QStringLiteral("window-space:5:2"), QStringLiteral("window-space:5:3: web"),
                                                QStringLiteral("-"), QStringLiteral("window-newspace:5")}));
        QCOMPARE(m->children[0].text, QStringLiteral("Space 1"));
        QVERIFY(m->children[0].current && !m->children[0].enabled);            // where it is now
        QVERIFY(m->children[1].enabled && !m->children[1].current);
        QCOMPARE(m->children[2].text, QStringLiteral("3: web"));               // a named space keeps its name
        QCOMPARE(m->children[4].text, QStringLiteral("New space"));
        QVERIFY(m->children[4].enabled);
        QCOMPARE(m->children[1].accessible, QStringLiteral("Move Activity to space 2"));
        // an engine that cannot list spaces still offers a new one
        mp->setSpaces({});
        const DockMenuRow *m2 = find(mp->menuFor(mp->rowForKey(QStringLiteral("act"))), QStringLiteral("window-spaces:5"));
        QCOMPARE(ids(m2->children), (QStringList{QStringLiteral("window-newspace:5")}));
    }
    void severalWindowsGetASubmenuEach() {
        WindowInfo b = win(6, "foot", "build", false, true);
        WindowInfo a = win(5, "foot", "shell", true);
        a.fullSize = true; a.floating = true;
        mp->setWindows({a, b});
        const auto rows = mp->menuFor(mp->rowForKey(QStringLiteral("foot")));
        QCOMPARE(rows[0].id, QStringLiteral("window:5"));
        QVERIFY(!rows[0].children.isEmpty());
        QCOMPARE(ids(rows[0].children), ids(mp->windowControlRows(5)));                      // the same list as everywhere else
        QCOMPARE(rows[0].children[0].accessible, QStringLiteral("Minimise shell"));
        QCOMPARE(rows[0].children[1].text, QStringLiteral("Restore size"));
        QCOMPARE(rows[0].children[1].accessible, QStringLiteral("Restore size of shell"));
        QCOMPARE(rows[1].children[0].text, QStringLiteral("Restore"));                     // the minimised one offers Restore
        QCOMPARE(rows[1].children[0].accessible, QStringLiteral("Restore build"));
        QVERIFY(!rows[1].children[1].enabled);
        QCOMPARE(rows[1].accessible, QStringLiteral("Restore build"));
        QVERIFY(rows[0].children.last().id == QLatin1String("window-close:5"));
        bool all = false, closeAll = false;
        for (const DockMenuRow &r : rows) { all |= r.id == QLatin1String("minimise-all") && r.enabled; closeAll |= r.id == QLatin1String("quit"); }
        QVERIFY(all && closeAll);
    }
    void pinnedListEdits() {
        QCOMPARE(mp->pinnedWith(QStringLiteral("browser")).last(), QStringLiteral("browser"));
        QVERIFY(!mp->pinnedWithout(QStringLiteral("foot")).contains(QStringLiteral("foot")));
        const QStringList moved = mp->pinnedAfterMove(0, 2);
        QCOMPARE(moved.mid(0, 3), (QStringList{QStringLiteral("foot"), QStringLiteral("act"), QStringLiteral("files")}));
        QVERIFY(moved.contains(QStringLiteral("gone")));
    }
    // A dock that starts (or restarts) knows nothing; the compositor's tree is the whole truth.
    void rebuildFromTheCompositorAfterRestart() {
        const QByteArray tree = R"({"type":"root","nodes":[
          {"type":"output","name":"HEADLESS-1","nodes":[{"type":"workspace","name":"1","nodes":[
             {"type":"con","id":11,"app_id":"foot","name":"sh","pid":5,"focused":true,"marks":[],"nodes":[],"floating_nodes":[]}],
           "floating_nodes":[]}]},
          {"type":"output","name":"__i3","nodes":[{"type":"workspace","name":"__i3_scratch","nodes":[],"floating_nodes":[
             {"type":"floating_con","id":12,"app_id":"browser","name":"docs","pid":6,"focused":false,"marks":["taos_min_12"],"nodes":[],"floating_nodes":[]},
             {"type":"floating_con","id":13,"app_id":"browser","name":"stray scratchpad","pid":7,"focused":false,"marks":[],"nodes":[],"floating_nodes":[]}]}]}]})";
        QVector<WindowInfo> w;
        QVERIFY(WindowJson::parseSwayTree(tree, &w));
        QCOMPARE(w.size(), 3);
        QVERIFY(w[1].minimised);
        QVERIFY(!w[2].minimised);                              // in the scratchpad but not marked by us: not minimised
        DockModel first, second;                               // "before" and "after the crash"
        first.setIndex(&idx); first.setPinned({QStringLiteral("files"), QStringLiteral("foot")}); first.setWindows(w);
        second.setIndex(&idx); second.setPinned({QStringLiteral("files"), QStringLiteral("foot")}); second.setWindows(w);
        QCOMPARE(first.items().size(), second.items().size());
        QStringList a, b;
        for (const DockItem &i : first.items()) a << i.key;
        for (const DockItem &i : second.items()) b << i.key;
        QCOMPARE(a, b);
        QVERIFY(a.contains(QStringLiteral("win:12")));         // the minimised window is back, from marks alone
        QVERIFY(!a.contains(QStringLiteral("win:13")));
        // the same list through the engine contract's JSON
        QVector<WindowInfo> viaContract;
        QVERIFY(WindowJson::parseList(WindowJson::toJson(w), &viaContract));
        QVERIFY(viaContract == w);
    }
    void contractJsonParses() {
        QVector<WindowInfo> w;
        QVERIFY(WindowJson::parseList(R"([{"id":3,"app_id":"foot","title":"t","pid":9,"workspace":"2","focused":true,"minimised":true,
            "floating":false,"fullscreen":false,"output":"DP-1"}])", &w));
        QCOMPARE(w.size(), 1);
        QVERIFY(w[0].minimised && w[0].focused);
        QCOMPARE(w[0].workspace, QStringLiteral("2"));
        QVERIFY(!WindowJson::parseList("{}", &w));
    }
    void swayCommands() {
        QCOMPARE(SwayEngine::minimiseCommand(7, false), QStringLiteral("[con_id=7] mark --add taos_min_7; [con_id=7] move scratchpad"));
        QVERIFY(SwayEngine::minimiseCommand(7, true).contains(QStringLiteral("taos_float_7")));
        QVERIFY(SwayEngine::restoreCommand(7, false).contains(QStringLiteral("floating disable")));
        QVERIFY(!SwayEngine::restoreCommand(7, true).contains(QStringLiteral("floating disable")));
    }
    void hostAndAppGroupCopiesGetTwoDockIcons() {
        DesktopEntry host = entry("chromium", "Chromium", "chromium");
        host.location = QStringLiteral("host");
        idx.add(host);
        DesktopEntry group = entry("taos-appgroups-chromium", "Chromium", "chromium");
        group.taosAppId = QStringLiteral("chromium"); group.containerApp = QStringLiteral("chromium");
        group.location = QStringLiteral("app-group:chromium");
        idx.add(group);
        DockModel m;
        m.setZones(appZones());
        m.setIndex(&idx);
        m.setPinned({ QStringLiteral("chromium"), QStringLiteral("taos-appgroups-chromium") });
        m.setWindows({});
        int chromium = 0;
        for (const DockItem &it : m.items()) if (it.name == QStringLiteral("Chromium")) ++chromium;
        QCOMPARE(chromium, 2);   // never folded into one icon by app id alone
    }
    void dockItemTooltipSaysThisComputerForHost() {
        DesktopEntry host = entry("chromium", "Chromium", "chromium");
        host.location = QStringLiteral("host");
        idx.add(host);
        DockModel m;
        m.setZones(appZones());
        m.setIndex(&idx);
        m.setPinned({ QStringLiteral("chromium") });
        m.setWindows({ win(1, "chromium", "Host Chromium") });
        const QVariant tip = m.data(m.index(0), DockModel::TooltipRole);
        QCOMPARE(tip.toString(), QStringLiteral("Chromium"));
        const int detail = m.roleNames().key("tooltipDetail", -1);
        QCOMPARE(m.data(m.index(0), detail).toString(), QString());
        const QVariant acc = m.data(m.index(0), DockModel::AccessibleRole);
        QVERIFY(!acc.toString().contains(QStringLiteral("This computer")));
    }
    // The corner mark shows only when it disambiguates: a duplicated name (host + app-group copies)
    // or a non-host item. A solo host app gets no mark.
    void locationCornerMarkShowsOnlyForDuplicatesAndNonHostItems() {
        DesktopEntry host = entry("chromium", "Chromium", "chromium");
        host.location = QStringLiteral("host");
        idx.add(host);
        DesktopEntry group = entry("taos-appgroups-chromium", "Chromium", "chromium");
        group.taosAppId = QStringLiteral("chromium"); group.containerApp = QStringLiteral("chromium");
        group.location = QStringLiteral("app-group:chromium");
        idx.add(group);
        DockModel m;
        m.setZones(appZones());
        m.setIndex(&idx);
        m.setPinned({ QStringLiteral("chromium"), QStringLiteral("taos-appgroups-chromium") });
        m.setWindows({});
        QCOMPARE(m.data(m.index(0), DockModel::ShowLocationMarkRole).toBool(), true);
        QCOMPARE(m.data(m.index(1), DockModel::ShowLocationMarkRole).toBool(), true);
        // one host app on its own: no mark
        DockModel solo;
        solo.setZones(appZones());
        solo.setIndex(&idx);
        solo.setPinned({ QStringLiteral("chromium") });
        solo.setWindows({});
        QCOMPARE(solo.data(solo.index(0), DockModel::ShowLocationMarkRole).toBool(), false);
        // a non-host app on its own: mark
        DesktopEntry container = entry("taos-containers-firefox", "Firefox", "firefox");
        container.containerApp = QStringLiteral("firefox");
        container.location = QStringLiteral("container:firefox");
        idx.add(container);
        DockModel soloNonHost;
        soloNonHost.setZones(appZones());
        soloNonHost.setIndex(&idx);
        soloNonHost.setPinned({ QStringLiteral("taos-containers-firefox") });
        soloNonHost.setWindows({});
        QCOMPARE(soloNonHost.data(soloNonHost.index(0), DockModel::ShowLocationMarkRole).toBool(), true);
    }
    // The mark's letter, straight from the shared location model: H host, G app group, C container,
    // V vm, R remote, W web.
    void locationKindNamesMatchTheCornerMarkLetters() {
        QCOMPARE(QString::fromLatin1(taos::locationKindName(taos::LocationKind::Host)), QStringLiteral("host"));
        QCOMPARE(QString::fromLatin1(taos::locationKindName(taos::LocationKind::Group)), QStringLiteral("group"));
        QCOMPARE(QString::fromLatin1(taos::locationKindName(taos::LocationKind::Container)), QStringLiteral("container"));
        QCOMPARE(QString::fromLatin1(taos::locationKindName(taos::LocationKind::VM)), QStringLiteral("vm"));
        QCOMPARE(QString::fromLatin1(taos::locationKindName(taos::LocationKind::Remote)), QStringLiteral("remote"));
        QCOMPARE(QString::fromLatin1(taos::locationKindName(taos::LocationKind::Web)), QStringLiteral("web"));
    }
    // Two windows of the same program from two locations keep two dock icons, and the unmatched
    // window carries its own location instead of folding into a plain app key.
    void unmatchedWindowsFromDifferentLocationsKeepSeparateIcons() {
        DockModel m;
        m.setZones(appZones());
        m.setIndex(&idx);
        m.setPinned({});
        WindowInfo host = win(1, "mystery", "host window");
        host.location = QStringLiteral("host");
        WindowInfo grp = win(2, "mystery", "group window");
        grp.location = QStringLiteral("app-group:mystery");
        m.setWindows({host, grp});
        int count = 0;
        for (const DockItem &it : m.items()) if (it.name == QStringLiteral("mystery")) ++count;
        QCOMPARE(count, 2);   // never folded by app id alone
        QStringList keys;
        for (const DockItem &it : m.items()) if (it.name == QStringLiteral("mystery")) keys << it.key;
        QVERIFY(keys.contains(QStringLiteral("app:mystery|host")));
        QVERIFY(keys.contains(QStringLiteral("app:mystery|app-group:mystery")));
        // an empty-location window keeps the plain key
        DockModel solo;
        solo.setZones(appZones());
        solo.setIndex(&idx);
        solo.setPinned({});
        solo.setWindows({win(9, "mystery", "x")});
        QVERIFY(solo.items()[0].key == QStringLiteral("app:mystery"));
    }
    void minimiseIntoIconFoldsKnownApps() {
        mp->setWindows({win(3, "browser", "min", false, true)});
        QVERIFY(keys().contains(QStringLiteral("win:3")));
        mp->setMinimiseIntoIcon(true);
        QVERIFY(!keys().contains(QStringLiteral("win:3")));
        mp->setWindows({win(9, "mystery", "x", false, true)});
        QVERIFY(keys().contains(QStringLiteral("win:9")));
        mp->setMinimiseIntoIcon(false);
        QVERIFY(keys().contains(QStringLiteral("win:9")));
    }
    void minimiseIntoIconPinnedAppOnlyWindow() {
        mp->setMinimiseIntoIcon(true);
        mp->setWindows({win(5, "foot", "sh", false, true)});
        QVERIFY(!keys().contains(QStringLiteral("win:5")));
        QVERIFY(keys().contains(QStringLiteral("foot")));
        const int row = mp->rowForKey(QStringLiteral("foot"));
        QVERIFY(row >= 0);
        QCOMPARE(mp->items()[row].running, true);
        QCOMPARE(mp->items()[row].minimisedCount, 1);
    }
    void minimiseIntoIconUnpinnedAppOnlyWindow() {
        mp->setMinimiseIntoIcon(true);
        mp->setWindows({win(5, "browser", "sh", false, true)});
        QVERIFY(!keys().contains(QStringLiteral("win:5")));
        QVERIFY(keys().contains(QStringLiteral("browser")));
        const int row = mp->rowForKey(QStringLiteral("browser"));
        QVERIFY(row >= 0);
        QCOMPARE(mp->items()[row].running, true);
        QCOMPARE(mp->items()[row].minimisedCount, 1);
    }
    void minimiseIntoIconMixedFocusesVisible() {
        mp->setMinimiseIntoIcon(true);
        mp->setWindows({win(5, "foot", "a", true), win(6, "foot", "b")});
        mp->setWindows({win(5, "foot", "a", false, true), win(6, "foot", "b")});
        const int row = mp->rowForKey(QStringLiteral("foot"));
        const DockAction a = mp->primaryAction(row);
        QCOMPARE(a.type, DockAction::Focus);
        QCOMPARE(a.windowId, 6);
    }
    void minimiseIntoIconRestoresLifo() {
        mp->setMinimiseIntoIcon(true);
        mp->setWindows({win(5, "foot", "a", false, true), win(3, "foot", "b"), win(9, "foot", "c")});
        mp->setWindows({win(5, "foot", "a", false, true), win(3, "foot", "b", false, true), win(9, "foot", "c")});
        mp->setWindows({win(5, "foot", "a", false, true), win(3, "foot", "b", false, true), win(9, "foot", "c", false, true)});
        const int row = mp->rowForKey(QStringLiteral("foot"));
        DockAction a = mp->primaryAction(row);
        QCOMPARE(a.type, DockAction::Restore);
        QCOMPARE(a.windowId, 9);
        mp->setWindows({win(5, "foot", "a", false, true), win(3, "foot", "b", false, true), win(9, "foot", "c", true)});
        a = mp->primaryAction(row);
        QCOMPARE(a.type, DockAction::Restore);
        QCOMPARE(a.windowId, 3);
        mp->setWindows({win(5, "foot", "a", false, true), win(3, "foot", "b", true), win(9, "foot", "c", true)});
        a = mp->primaryAction(row);
        QCOMPARE(a.type, DockAction::Restore);
        QCOMPARE(a.windowId, 5);
    }
    void minimiseIntoIconReminimiseCountsLast() {
        mp->setMinimiseIntoIcon(true);
        mp->setWindows({win(5, "foot", "a", false, true), win(6, "foot", "b")});
        mp->setWindows({win(5, "foot", "a", false, true), win(6, "foot", "b", false, true)});
        mp->setWindows({win(5, "foot", "a", false, true), win(6, "foot", "b", true)});
        mp->setWindows({win(5, "foot", "a", false, true), win(6, "foot", "b", false, true)});
        const int row = mp->rowForKey(QStringLiteral("foot"));
        const DockAction a = mp->primaryAction(row);
        QCOMPARE(a.type, DockAction::Restore);
        QCOMPARE(a.windowId, 6);
    }
    void minimiseIntoIconUnknownKeepsItem() {
        mp->setMinimiseIntoIcon(true);
        mp->setWindows({win(9, "mystery", "x", false, true)});
        QVERIFY(keys().contains(QStringLiteral("win:9")));
    }
    void minimiseIntoIconOffToday() {
        mp->setWindows({win(4, "browser", "docs"), win(2, "foot", "sh", true), win(9, "mystery", "x"), win(3, "browser", "min", false, true), win(7, "foot", "min2", false, true)});
        QCOMPARE(keys(), (QStringList{QStringLiteral("files"), QStringLiteral("foot"), QStringLiteral("act"),
                                      QStringLiteral("browser"), QStringLiteral("app:mystery"),
                                      QStringLiteral("win:3"), QStringLiteral("win:7")}));
    }
    void liveSwitchSignals() {
        mp->setWindows({win(3, "browser", "min", false, true), win(5, "foot", "a", false, true)});
        QSignalSpy resetSpy(mp.get(), &QAbstractItemModel::modelReset);
        QSignalSpy removedSpy(mp.get(), &QAbstractItemModel::rowsRemoved);
        QSignalSpy insertedSpy(mp.get(), &QAbstractItemModel::rowsInserted);
        mp->setMinimiseIntoIcon(true);
        QCOMPARE(resetSpy.count(), 0);
        QVERIFY(removedSpy.count() >= 1);
        QCOMPARE(insertedSpy.count(), 0);
        // keys match a fresh model
        DockModel fresh;
        fresh.setZones(appZones());
        fresh.setIndex(&idx);
        fresh.setPinned({QStringLiteral("files"), QStringLiteral("foot"), QStringLiteral("act"), QStringLiteral("gone")});
        fresh.setMinimiseIntoIcon(true);
        fresh.setWindows({win(3, "browser", "min", false, true), win(5, "foot", "a", false, true)});
        QStringList fk;
        for (const DockItem &i : fresh.items()) fk << i.key;
        QCOMPARE(keys(), fk);
        // switch back
        QSignalSpy resetSpy2(mp.get(), &QAbstractItemModel::modelReset);
        QSignalSpy removedSpy2(mp.get(), &QAbstractItemModel::rowsRemoved);
        QSignalSpy insertedSpy2(mp.get(), &QAbstractItemModel::rowsInserted);
        mp->setMinimiseIntoIcon(false);
        QCOMPARE(resetSpy2.count(), 0);
        QVERIFY(insertedSpy2.count() >= 1);
        QCOMPARE(removedSpy2.count(), 0);
    }
    void liveSwitchThreeMinimised() {
        mp->setWindows({win(5, "foot", "a", false, true), win(3, "foot", "b", false, true), win(9, "foot", "c", false, true)});
        mp->setMinimiseIntoIcon(true);
        QSignalSpy resetSpy(mp.get(), &QAbstractItemModel::modelReset);
        QSignalSpy removedSpy(mp.get(), &QAbstractItemModel::rowsRemoved);
        QSignalSpy insertedSpy(mp.get(), &QAbstractItemModel::rowsInserted);
        mp->setMinimiseIntoIcon(false);
        QCOMPARE(resetSpy.count(), 0);
        QVERIFY(insertedSpy.count() >= 1);
        DockModel fresh;
        fresh.setZones(appZones());
        fresh.setIndex(&idx);
        fresh.setPinned({QStringLiteral("files"), QStringLiteral("foot"), QStringLiteral("act"), QStringLiteral("gone")});
        fresh.setMinimiseIntoIcon(false);
        fresh.setWindows({win(5, "foot", "a", false, true), win(3, "foot", "b", false, true), win(9, "foot", "c", false, true)});
        QStringList fk;
        for (const DockItem &i : fresh.items()) fk << i.key;
        QCOMPARE(keys(), fk);
    }
    void liveSwitchCustomSections() {
        mp->setSections({QStringLiteral("cpu"), QStringLiteral("apps")});
        mp->setWindows({win(3, "browser", "min", false, true), win(5, "foot", "a", false, true)});
        mp->setMinimiseIntoIcon(true);
        QSignalSpy resetSpy(mp.get(), &QAbstractItemModel::modelReset);
        mp->setMinimiseIntoIcon(false);
        QCOMPARE(resetSpy.count(), 0);
        DockModel fresh;
        fresh.setSections({QStringLiteral("cpu"), QStringLiteral("apps")});
        fresh.setZones(appZones());
        fresh.setIndex(&idx);
        fresh.setPinned({QStringLiteral("files"), QStringLiteral("foot"), QStringLiteral("act"), QStringLiteral("gone")});
        fresh.setMinimiseIntoIcon(false);
        fresh.setWindows({win(3, "browser", "min", false, true), win(5, "foot", "a", false, true)});
        QStringList fk;
        for (const DockItem &i : fresh.items()) fk << i.key;
        QCOMPARE(keys(), fk);
    }
    void ordinaryMinimiseRestoreMovePath() {
        mp->setMinimiseIntoIcon(false);
        mp->setWindows({win(5, "foot", "a", true)});
        const QStringList before = keys();
        const int pinnedBefore = mp->pinnedCount();
        mp->setWindows({win(5, "foot", "a", false, true)});
        mp->setWindows({win(5, "foot", "a", true)});
        QCOMPARE(keys(), before);
        QCOMPARE(mp->pinnedCount(), pinnedBefore);
        DockModel fresh;
        fresh.setZones(appZones());
        fresh.setIndex(&idx);
        fresh.setPinned({QStringLiteral("files"), QStringLiteral("foot"), QStringLiteral("act"), QStringLiteral("gone")});
        fresh.setMinimiseIntoIcon(false);
        fresh.setWindows({win(5, "foot", "a", true)});
        QStringList fk;
        for (const DockItem &i : fresh.items()) fk << i.key;
        QCOMPARE(keys(), fk);
    }
};
QTEST_MAIN(DockModelTest)
#include "test_dockmodel.moc"

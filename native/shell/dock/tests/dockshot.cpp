// SPDX-License-Identifier: AGPL-3.0-or-later
// Dev tool: renders the dock (and its menu or settings popover) offscreen with fixture windows.
//   dockshot out.png [--scene dock|menu|taskbar-menu|customise] [--position bottom|left|right] [--attached] [--size small|medium|large|20..64]
//            [--light] [--theme id] [--magnify] [--size-px WxH]
//            [--app key]            the menu of this dock item (default: Activity), found by key, not by position
//            [--windows single|several]   Activity with one window or with two (default several)
//            [--sub]                open the "Move to space" submenu beside its row
//   taskbar-menu: the Workbench taskbar (use --theme workbench) and the menu of the Activity window button
//   tip: the hover tooltip of the --app item, placed as the dock places it (Tip.qml above the strip)
//   --limits answer.json  the body of GET /api/ai-limits, read as the dock reads it; --now <epoch s> fixes the clock,
//                         --locale en_GB the words and order of its day and time
//   --apps dir             an extra applications directory, searched before the fixtures (tests/fixtures/appgroup-applications)
//   --scene customise      Customise the dock: the dock in edit mode under its panel; --drag <section> [--drag-by px]
//   --zone-style pills|dividers|gaps   the dock.json zoneStyle (default: the theme's)
//   --clock                the clock widget in the Custom zone too;  --notify N  the unread count;  --downloads N  the folder
//   strip-menu             the dock's own menu (right click on empty dock space), --sub opens its Zones submenu
#include <QGuiApplication>
#include <QFile>
#include <QFileInfo>
#include <QIcon>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QUrl>
#include <QLocale>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QTimer>
#include <QtQml>

#include "dockcontroller.h"
#include "dockmetrics.h"
#include "iconprovider.h"
#include "pillclient.h"
#include "theme.h"
#include "thememanager.h"

namespace {
class ShotNet : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString kind READ kind CONSTANT)
    Q_PROPERTY(int strength READ strength CONSTANT)
public:
    QString kind() const { return QStringLiteral("wired"); }
    int strength() const { return 100; }
};
class ShotAudio : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool hasOutput READ hasOutput CONSTANT)
    Q_PROPERTY(bool muted READ muted CONSTANT)
    Q_PROPERTY(int percent READ percent CONSTANT)
    Q_PROPERTY(qreal level READ level CONSTANT)
public:
    bool hasOutput() const { return true; }
    bool muted() const { return false; }
    int percent() const { return 63; }
    qreal level() const { return 0.63; }
};
class ShotBt : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool available READ available CONSTANT)
    Q_PROPERTY(bool powered READ powered CONSTANT)
public:
    bool available() const { return true; }
    bool powered() const { return true; }
};
}  // namespace

static WindowInfo win(int id, const QString &app, const QString &title, bool focused = false, bool min = false) {
    WindowInfo w;
    w.id = id; w.appId = app; w.title = title; w.focused = focused; w.minimised = min; w.workspace = QStringLiteral("1"); w.pid = 100 + id;
    w.floating = true;
    return w;
}

using namespace Qt::StringLiterals;

#include "customise_shots.inc"

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", qgetenv("QT_QPA_PLATFORM").isEmpty() ? QByteArray("offscreen") : qgetenv("QT_QPA_PLATFORM"));
    if (qEnvironmentVariableIsEmpty("QT_QUICK_BACKEND")) qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    const QStringList a = app.arguments();
    if (a.size() < 2) { fprintf(stderr, "usage: dockshot out.png [options]\n"); return 2; }
    auto opt = [&](const char *k, const QString &def) { const int i = a.indexOf(QLatin1String(k)); return i > 0 && i + 1 < a.size() ? a.at(i + 1) : def; };
    const QString scene = opt("--scene", QStringLiteral("dock"));
    QSize size(1280, 720);
    if (const auto p = opt("--size-px", QString()).split(QLatin1Char('x')); p.size() == 2) size = QSize(p[0].toInt(), p[1].toInt());

    QTemporaryDir tmp;
    QIcon::setThemeSearchPaths({QStringLiteral(TAOS_DOCK_ICONS)});
    QIcon::setThemeName(QStringLiteral("hicolor"));

    Theme theme;
    ThemeManager::Options to;
    to.pinnedTheme = opt("--theme", QStringLiteral("graphite"));
    to.pinnedVariant = a.contains(QLatin1String("--light")) ? QStringLiteral("light") : QStringLiteral("dark");
    to.watch = false;
    to.transitionMs = 0;
    to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
    ThemeManager themes(&theme, to);
    QString err;
    if (!themes.start(&err)) { fprintf(stderr, "theme: %s\n", qPrintable(err)); return 1; }

    DockConfig cfg;
    // --pinned-from <dock.json>: someone's own pins (a copy of their file), to check a long dock fits
    if (const QString from = opt("--pinned-from", QString()); !from.isEmpty()) DockConfigFile::read(from, &cfg);
    cfg.position = opt("--position", QStringLiteral("bottom"));
    cfg.attached = a.contains(QLatin1String("--attached"));
    cfg.size = opt("--size", QStringLiteral("small"));
    // --magnify alone is `true`; --magnify 0..100 the level.  --pointer 0..1 rests the pointer that far along the strip
    cfg.magnify = !a.contains(QLatin1String("--magnify")) ? QStringLiteral("false")
                  : DockValues::magnifyLevel(opt("--magnify", QString())) >= 0 ? opt("--magnify", QString()) : QStringLiteral("true");
    if (const QString zs = opt("--zone-style", QString()); !zs.isEmpty()) cfg.zoneStyle = zs;
    if (a.contains(QLatin1String("--clock"))) { DockZones::addItem(&cfg.zones, QStringLiteral("custom"), QStringLiteral("clock"), -1, nullptr); cfg.zonesSet = true; }
    DockConfigFile::write(tmp.path() + QStringLiteral("/dock.json"), cfg);

    DockController::Options o;
    o.configPath = tmp.path() + QStringLiteral("/dock.json");
    o.modePath = tmp.path() + QStringLiteral("/desktop.json");
    o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
    if (const QString extra = opt("--apps", QString()); !extra.isEmpty()) o.appDirs.prepend(QFileInfo(extra).absoluteFilePath());
    o.watch = false;
    o.swaySocket = tmp.path() + QStringLiteral("/none");
    o.engine = QStringLiteral("sway");   // never the installed taos-window: a screenshot tool must not reach any compositor
    DockController dock(o);
    // Activity with two windows (one focused), Terminal, Notifications, a minimised Browser and a
    // minimised Terminal window, and a window no .desktop entry matches.
    const bool several = opt("--windows", QStringLiteral("several")) != QLatin1String("single");
    QVector<WindowInfo> wins = {win(1, QStringLiteral("my.taos.dashboard"), QStringLiteral("Activity"), true),
                              win(2, QStringLiteral("my.taos.dashboard"), QStringLiteral("Activity: Models")),
                              win(3, QStringLiteral("foot"), QStringLiteral("alex@host: ~")),
                              win(4, QStringLiteral("my.taos.notifications"), QStringLiteral("Notifications")),
                              win(5, QStringLiteral("chromium"), QStringLiteral("taOS docs - Chromium"), false, true),
                              win(6, QStringLiteral("foot"), QStringLiteral("build log"), false, true),
                              win(7, QStringLiteral("unknown-app"), QStringLiteral("Unmatched window"))};
    wins[3].urgent = true;
    if (!several) wins.removeAt(1);
    dock.model()->setWindows(wins);
    dock.taskbar()->setWindows(wins);
    dock.model()->setSpaces({{QStringLiteral("1"), true, true, 3}, {QStringLiteral("2"), false, false, 1}, {QStringLiteral("3"), false, false, 0}});
    dock.setOutputSize(size);
    dock.setThemeStyle(theme.dockZones(), theme.dockMode() == QLatin1String("cells"));
    dock.setStatusIndicators(true, false);
    if (const QString n = opt("--notify", QString()); !n.isEmpty()) dock.model()->setNotificationCount(n.toInt());
    if (const QString n = opt("--decisions", QString()); !n.isEmpty()) dock.model()->setDecisionCount(n.toInt());
    if (const QString n = opt("--downloads", QString()); !n.isEmpty()) dock.model()->setDownloads(n.toInt(), QStringLiteral("quarterly-report.pdf"));

    ShotNet shotNet;
    ShotAudio shotAudio;
    ShotBt shotBt;
    DockMetrics shotMetrics(QDBusConnection(QStringLiteral("dockshot-none")));
    shotMetrics.setDisableControllerPoll(true);
    if (a.contains(QLatin1String("--metrics"))) {
        shotMetrics.setTestAgents(true, 3, {true, true, false, true, false, true, false});
        shotMetrics.setTestCpu(true, 41, {32, 38, 30, 52, 29, 44, 38, 56, 40, 48, 41});
        shotMetrics.setTestMemory(true, 62, QStringLiteral("19.8 GB"));
        shotMetrics.setTestLimits(true, 71, 38);
        shotMetrics.setTestDisk(true, QStringLiteral("1.2 TB"));
        dock.attachMetrics(&shotMetrics);
    }
    if (const QString from = opt("--limits", QString()); !from.isEmpty()) {
        QFile f(from);
        if (!f.open(QIODevice::ReadOnly)) { fprintf(stderr, "cannot read %s\n", qPrintable(from)); return 1; }
        if (const QString loc = opt("--locale", QString()); !loc.isEmpty()) QLocale::setDefault(QLocale(loc));
        if (const qint64 at = opt("--now", QString()).toLongLong(); at > 0) shotMetrics.setClock([at] { return at; });
        shotMetrics.applyLimitsAnswer(f.readAll());
    }
    PillClient shotPill(QDBusConnection(QStringLiteral("dockshot-none")));
    dock.attachPill(&shotPill);
    const QString pillMode = opt("--pill", QStringLiteral("rest"));
    if (pillMode == QLatin1String("volume")) {
        shotPill.applyItemsJson(QStringLiteral(R"([{"id":"vol:1","kind":"volume","priority":80,"percent":63,"muted":false}])"));
    } else if (pillMode == QLatin1String("brightness")) {
        shotPill.applyItemsJson(QStringLiteral(R"([{"id":"bri:1","kind":"brightness","priority":80,"percent":73}])"));
    } else if (pillMode == QLatin1String("notification")) {
        shotPill.applyItemsJson(QStringLiteral(R"([{"id":"n:1","kind":"notification","priority":60,"notifyId":11,"appName":"Messages","title":"Alex","body":"Are we still on for the release check at 16:45?","actions":[]}])"));
    } else if (pillMode == QLatin1String("question")) {
        shotPill.applyItemsJson(QStringLiteral(R"([{"id":"q:1","kind":"question","priority":100,"notifyId":42,"appName":"Agents","title":"Mira asks","body":"May I delete the 14 old test files?","actions":[{"key":"no","label":"No"},{"key":"yes","label":"Yes, delete"}]}])"));
    } else if (pillMode == QLatin1String("code")) {
        shotPill.applyItemsJson(QStringLiteral(R"([{"id":"c:1","kind":"code","priority":90,"notifyId":9,"appName":"Messages","codeLength":6}])"));
    } else if ((pillMode != QLatin1String("card-rest") && (pillMode.startsWith(QLatin1String("music")) || pillMode.startsWith(QLatin1String("card"))))) {
        // music | music-paused | music-locked | card | card-timer | card-seek (keyboard on the position bar); --cover file.png is the track's picture
        const bool paused = pillMode == QLatin1String("music-paused");
        QJsonObject media{{u"id"_s, u"player:1"_s}, {u"kind"_s, u"media"_s}, {u"playing"_s, !paused},
                          {u"canControl"_s, true}, {u"canPlayPause"_s, true}, {u"canNext"_s, true}, {u"canPrevious"_s, true}};
        const bool locked = pillMode == QLatin1String("music-locked");
        if (!locked) {
            const QString cover = opt("--cover", QString());
            media.insert(u"title"_s, u"Low Tide"_s);
            media.insert(u"artist"_s, u"Harbour Lights"_s);
            media.insert(u"artUrl"_s, cover.isEmpty() ? QString() : QUrl::fromLocalFile(QFileInfo(cover).absoluteFilePath()).toString());
            media.insert(u"canSeek"_s, true);
            media.insert(u"lengthMs"_s, 200000);
            media.insert(u"positionMs"_s, 78000);
        }
        if (const QString icon = opt("--icon", QString()); !icon.isEmpty()) media.insert(u"icon"_s, icon);
        QJsonArray items{media};
        if (pillMode == QLatin1String("card-timer"))
            items.append(QJsonObject{{u"id"_s, u"own-timer"_s}, {u"kind"_s, u"timer"_s}, {u"title"_s, u"Focus"_s},
                                     {u"remainingMs"_s, 1472000}, {u"paused"_s, true}});
        shotPill.setLockedState(locked);
        shotPill.applyItemsJson(QString::fromUtf8(QJsonDocument(items).toJson()));
        if (pillMode.startsWith(QLatin1String("card"))) shotPill.setOpen(true);
    } else if (pillMode == QLatin1String("card-rest")) {
        shotPill.applyItemsJson(QStringLiteral("[]"));
        shotPill.setOpen(true);
    } else if (pillMode == QLatin1String("timer") || pillMode == QLatin1String("timer-done")) {
        const bool done = pillMode == QLatin1String("timer-done");
        shotPill.applyItemsJson(QString::fromUtf8(QJsonDocument(QJsonArray{QJsonObject{
            {u"id"_s, u"own-timer"_s}, {u"kind"_s, done ? u"timer_end"_s : u"timer"_s}, {u"title"_s, u"Timer"_s},
            {u"ended"_s, done}, {u"remainingMs"_s, done ? 0 : 299000}, {u"paused"_s, !done}}}).toJson()));
    }
    if (scene == QLatin1String("customise")) dock.beginEdit();
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &theme);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &dock);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock.settings());
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", &shotPill);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Metrics", &shotMetrics);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Network", &shotNet);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Audio", &shotAudio);
    qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Bluetooth", &shotBt);
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
    QQmlEngine engine;
    engine.addImageProvider(QStringLiteral("dockicon"), new DockIconProvider(&theme));
    QQuickView v(&engine, nullptr);
    v.setColor(Qt::black);
    v.setResizeMode(QQuickView::SizeRootObjectToView);
    v.resize(size);
    const Layout &l = dock.layout();
    const QPoint pos = l.surfacePos(size);
    QPointF anchor = QPointF(l.strip.center());
    int subRow = -1;
    if (scene == QLatin1String("taskbar-menu")) {
        anchor = QPointF(size.width() / 2.0 - 60, size.height() - theme.taskbarHeight() / 2.0);
        dock.taskbarMenu(1, anchor.x(), anchor.y());
        const QVariantList rows = dock.menuRows();
        for (int i = 0; i < rows.size(); ++i) if (rows[i].toMap().value(QStringLiteral("id")).toString().startsWith(QLatin1String("window-spaces:"))) subRow = i;
    }
    QString tipText, tipDetail;
    const int tipRow = scene == QLatin1String("tip") ? dock.model()->rowForKey(opt("--app", QStringLiteral("my.taos.dashboard"))) : -1;
    if (tipRow >= 0) {
        anchor = QPointF(l.strip.center().x(), l.strip.y());   // the strip's top edge; x follows the live item once laid out
        tipText = dock.model()->data(dock.model()->index(tipRow), DockModel::TooltipRole).toString();
        tipDetail = dock.model()->data(dock.model()->index(tipRow), DockModel::TooltipDetailRole).toString();
        if (opt("--app", QString()) == QLatin1String("metrics:limits")) tipDetail = shotMetrics.limitsText();   // as DockItem.qml asks
    }
    if (scene == QLatin1String("menu")) {
        const int row = dock.model()->rowForKey(opt("--app", QStringLiteral("my.taos.dashboard")));
        const qreal along = row >= 0 && row < l.itemSlots.size() ? l.itemSlots[row].x() + l.itemSlots[row].y() / 2.0 : l.stripMain / 2.0;
        anchor = l.vertical ? QPointF(l.strip.center().x(), l.strip.y() + along) : QPointF(l.strip.x() + along, l.strip.center().y());
        dock.openMenu(row, anchor.x(), anchor.y());
        const QVariantList rows = dock.menuRows();
        for (int i = 0; i < rows.size(); ++i) {
            const QString id = rows[i].toMap().value(QStringLiteral("id")).toString();
            if (id.startsWith(QLatin1String("window-spaces:")) || (several && id == QLatin1String("window:1"))) subRow = i;   // several windows: the first window's controls
        }
    }
    if (scene == QLatin1String("strip-menu")) {
        // a right click on the gap between the System and Pinned zones
        const int gapAt = l.zoneRects.size() > 1 ? (l.zoneRects[0].x() + l.zoneRects[0].width() + l.zoneRects[1].x()) / 2 : l.stripMain / 2;
        anchor = l.vertical ? QPointF(l.strip.center().x(), l.strip.y() + (l.zoneRects.size() > 1 ? (l.zoneRects[0].bottom() + l.zoneRects[1].y()) / 2 : l.stripMain / 2))
                            : QPointF(l.strip.x() + gapAt, l.strip.center().y());
        dock.openStripMenu(anchor.x(), anchor.y());
        subRow = 0;   // Zones
    }
    const QString wallPath = opt("--wallpaper", QString());
    v.setInitialProperties({{QStringLiteral("overlay"), scene == QLatin1String("dock") ? QString() : scene == QLatin1String("strip-menu") ? QStringLiteral("menu") : scene},
                            {QStringLiteral("wallpaper"), wallPath.isEmpty() ? QString() : QFileInfo(wallPath).absoluteFilePath()},
                            {QStringLiteral("tipText"), tipText}, {QStringLiteral("tipDetail"), tipDetail},
                            {QStringLiteral("subRow"), a.contains(QLatin1String("--sub")) ? subRow : -1},
                            {QStringLiteral("sx"), pos.x()}, {QStringLiteral("sy"), pos.y()},
                            {QStringLiteral("sw"), l.surface.width()}, {QStringLiteral("sh"), l.surface.height()},
                            {QStringLiteral("ax"), (scene == QLatin1String("taskbar-menu") ? 0 : pos.x()) + anchor.x()},
                            {QStringLiteral("ay"), (scene == QLatin1String("taskbar-menu") ? 0 : pos.y()) + anchor.y()}});
    v.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_TESTS_DIR "/scene.qml")));
    if (v.status() != QQuickView::Ready) {
        for (const auto &e : v.errors()) fprintf(stderr, "qml: %s\n", qPrintable(e.toString()));
        return 1;
    }
    v.show();
    if (const QString id = opt("--drag", QString()); !id.isEmpty())
        QTimer::singleShot(500, [&, id] { shotDrag(&v, id, opt("--drag-by", QStringLiteral("-200")).toInt(), dock.vertical()); });
    if (tipRow >= 0) {   // centre the tip on the item's delegate, as DockItem.qml asks for it (slot.centre())
        QTimer::singleShot(400, [&] {
            std::function<QQuickItem *(QQuickItem *)> find = [&](QQuickItem *i) -> QQuickItem * {
                if (i->metaObject()->indexOfProperty("locationLetter") >= 0 && i->property("index").toInt() == tipRow) return i;
                for (QQuickItem *c : i->childItems()) if (QQuickItem *f = find(c)) return f;
                return nullptr;
            };
            if (QQuickItem *it = find(v.rootObject()))
                v.rootObject()->setProperty("ax", it->mapToItem(v.rootObject(), QPointF(it->width() / 2, 0)).x());
        });
    }
    if (pillMode == QLatin1String("card-seek")) QTimer::singleShot(500, [&] {
        std::function<bool(QQuickItem *)> ring = [&](QQuickItem *i) {
            if (i->objectName() == QLatin1String("pillMediaSeek")) return i->setProperty("focusedByKeys", true);
            for (QQuickItem *c : i->childItems()) if (ring(c)) return true;
            return false;
        };
        if (!ring(v.rootObject())) fprintf(stderr, "no position bar to focus\n");
    });
    if (const QString at = opt("--pointer", QString()); !at.isEmpty()) QTimer::singleShot(400, [&, at] {
        std::function<QQuickItem *(QQuickItem *)> find = [&](QQuickItem *i) -> QQuickItem * {
            if (i->objectName() == QLatin1String("dock")) return i;
            for (QQuickItem *c : i->childItems()) if (QQuickItem *f = find(c)) return f;
            return nullptr;
        };
        if (QQuickItem *d = find(v.rootObject())) d->setProperty("ptrMain", at.toDouble() * dock.layout().stripMain);
    });
    QTimer::singleShot(900, [&] {
        const QImage img = v.grabWindow();
        if (!img.save(a.at(1))) { fprintf(stderr, "cannot save %s\n", qPrintable(a.at(1))); app.exit(1); return; }
        printf("saved %s (%dx%d)\n", qPrintable(a.at(1)), img.width(), img.height());
        app.quit();
    });
    return app.exec();
}
#include "dockshot.moc"

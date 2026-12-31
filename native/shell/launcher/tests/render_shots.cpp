// SPDX-License-Identifier: AGPL-3.0-or-later
// Offscreen renders of the launcher for review:
//   taos-launcher-shots <out-dir> [theme] [dark|light] [style] [WIDTHxHEIGHT] [--home] [--apps <dir>] [--wallpaper <picture>] [--states]
// `--home` leaves the top 64 px to the bar, as the phone session does; `--states` adds all apps, search and actions.
// `style` forces a launcher style (centered anchored ring text phone); empty = the theme's own. Set TAOS_THEME_DIR to the
// shell's themes folder to render the shipped Workbench and Parallax themes. Not a test: it needs no compositor, only the
// offscreen Qt platform. Fixture apps (every kind: host, taOS, app group, web) and icons come from tests/fixtures.
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QGuiApplication>
#include <QIcon>
#include <QImage>
#include <QPainter>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QQuickWindow>
#include <QTimer>
#include <QtQml>

#include "actionmenu.h"
#include "appmenu.h"
#include "controller.h"
#include "glass.h"
#include "iconprovider.h"
#include "phone_overlay.h"
#include "providers_more.h"
#include "theme.h"
#include "thememanager.h"

using namespace taos;

static void settle(int ms) {
    QEventLoop l;
    QTimer::singleShot(ms, &l, &QEventLoop::quit);
    l.exec();
}

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    const QStringList a = app.arguments();
    if (a.size() < 2) { fprintf(stderr, "usage: taos-launcher-shots <out-dir> [theme] [dark|light] [style] [WIDTHxHEIGHT] [--home] [--apps <dir>] [--wallpaper <picture>] [--states]\n"); return 2; }
    const QString outDir = a[1];
    const QString theme = a.value(2, QStringLiteral("graphite"));
    const QString variant = a.value(3, QStringLiteral("dark"));
    const QString styleArg = a.value(4);
    QSize size(1280, 800);
    if (a.size() > 5 && a[5].contains(QLatin1Char('x'))) { const QStringList wh = a[5].split(QLatin1Char('x')); if (wh.size() == 2) size = QSize(wh[0].toInt(), wh[1].toInt()); }
    bool home = false;
    QString appsDir, wallpaper;
    bool states = false;
    for (int i = 2; i < a.size(); ++i) {
        if (a[i] == QLatin1String("--home")) home = true;
        else if (a[i] == QLatin1String("--apps") && i + 1 < a.size()) appsDir = a[++i];
        else if (a[i] == QLatin1String("--wallpaper") && i + 1 < a.size()) wallpaper = a[++i];
        else if (a[i] == QLatin1String("--states")) states = true;
    }
    const QString tag = QStringLiteral("%1-%2-%3").arg(styleArg.isEmpty() ? theme : styleArg, variant, a.size() > 5 && a[5].contains(QLatin1Char('x')) ? a[5] : QStringLiteral("desktop"));
    QDir().mkpath(outDir);
    QIcon::setThemeName(QStringLiteral("Adwaita"));
    QIcon::setThemeSearchPaths(QIcon::themeSearchPaths() << QStringLiteral(TAOS_LAUNCHER_FIXTURES) + QStringLiteral("/menu-theme") << QStringLiteral(TAOS_APP_ICONS_DIR));

    Theme th;
    ThemeManager::Options o;
    o.pinnedTheme = theme;
    o.pinnedVariant = variant;
    o.watch = false;
    o.appearancePath = outDir + QStringLiteral("/.appearance-unused.json");
    ThemeManager tm(&th, o);
    QString err;
    if (!tm.start(&err)) { fprintf(stderr, "theme: %s\n", qPrintable(err)); return 1; }
    Style style(&th);

    const QString fixtures = QStringLiteral(TAOS_LAUNCHER_FIXTURES);
    // every kind of app, with their icons: a copy of the fixture entries where the web apps' icon folder is filled in
    const QString work = outDir + QStringLiteral("/.work-") + tag;
    QDir(work).removeRecursively();
    QDir().mkpath(work + QStringLiteral("/apps"));
    const QString sourceApps = appsDir.isEmpty() ? (fixtures + QStringLiteral("/menu-apps")) : appsDir;
    for (const QString &f : QDir(sourceApps).entryList({ QStringLiteral("*.desktop") })) {
        QFile in(sourceApps + QStringLiteral("/") + f);
        if (!in.open(QIODevice::ReadOnly)) continue;
        QByteArray data = in.readAll();
        data.replace("/ICONDIR", (fixtures + QStringLiteral("/menu-icons")).toUtf8());
        QFile out(work + QStringLiteral("/apps/") + f);
        if (out.open(QIODevice::WriteOnly)) out.write(data);
    }
    auto frec = std::make_shared<search::Frecency>(work + QStringLiteral("/frecency.json"));
    for (const char *id : { "vlc", "vlc", "vlc", "libreoffice-writer", "libreoffice-writer", "zeal", "audacity", "steam" }) frec->record(QStringLiteral("app:") + QString::fromLatin1(id) + QStringLiteral(".desktop"));
    {
        QFile pf(work + QStringLiteral("/startmenu.json"));
        if (pf.open(QIODevice::WriteOnly)) {
            if (home)
                pf.write(R"({"pinned":["my.taos.messages.desktop","my.taos.decisions.desktop","my.taos.notifications.desktop","my.taos.activity.desktop","my.taos.taostask.desktop","my.taos.agents.desktop","my.taos.projects.desktop","my.taos.store.desktop","my.taos.settings.desktop","my.taos.phone.desktop","my.taos.sms.desktop","my.taos.camera.desktop"]})");
            else
                pf.write(R"({"pinned":["firefox.desktop","foot.desktop","my.taos.messages.desktop","my.taos.agents.desktop","my.taos.store.desktop","code.desktop","gimp.desktop","taos-appgroups-blender.desktop","taos-webapp-gh1.desktop","my.taos.dashboard.desktop","my.taos.settings.desktop","org.gnome.Nautilus.desktop"]})");
        }
    }
    auto apps = std::make_shared<search::AppsProvider>(frec, QStringList{ work + QStringLiteral("/apps") }, QStringLiteral("C"), QStringList{});
    search::SearchEngine engine;
    engine.addProvider(apps);
    engine.addProvider(std::make_shared<search::CommandsProvider>([](const QString &) { return true; }, frec));
    engine.addProvider(std::make_shared<search::CalcProvider>());
    auto cfg = std::make_shared<search::LauncherConfig>(work + QStringLiteral("/none.json"));
    engine.addProvider(std::make_shared<search::SettingsProvider>([](const QString &) { return false; }));
    auto agents = std::make_shared<search::FakeDirectory>(QList<search::Agent>{ { "a1", "Parker", "online" }, { "a2", "Quill", "busy" } });
    engine.addProvider(std::make_shared<search::MentionProvider>(agents, cfg, false));
    launcher::Controller c(&engine, frec);
    c.setSender(std::make_shared<search::FakeSender>());
    c.setLaunchDelay(0);
    c.setStyleOverride(styleArg);
    c.setHome(home);
    c.setMenu(std::make_shared<search::AppMenu>(apps, frec, search::AppMenu::Paths{ work + QStringLiteral("/startmenu.json"), QString() }, false),
              std::make_shared<search::ActionMenu>([](const QString &) { return true; }));
    qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Style", &style);
    qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Launcher", &c);
    QQmlEngine qml;
    qml.addImageProvider(QStringLiteral("icon"), new launcher::IconProvider());
    QQuickView view(&qml, nullptr);
    view.setColor(variant == QLatin1String("dark") ? QColor(0x2b, 0x35, 0x44) : QColor(0xb9, 0xc6, 0xd6));   // stands in for a wallpaper
    view.setResizeMode(QQuickView::SizeRootObjectToView);
    const int barH = home ? 64 : 0;
    view.resize(size - QSize(0, barH));
    view.setSource(QUrl(QStringLiteral("qrc:/taos/launcher/qml/Launcher.qml")));
    if (view.status() != QQuickView::Ready) {
        for (const auto &e : view.errors()) fprintf(stderr, "%s\n", qPrintable(e.toString()));
        return 1;
    }
    // The whole screen's wallpaper; the page shows the part under the bar.
    QImage paper;
    if (!wallpaper.isEmpty()) {
        paper = QImage(wallpaper).scaled(size, Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation);
        paper = paper.copy(QRect(QPoint((paper.width() - size.width()) / 2, (paper.height() - size.height()) / 2), size));
        if (paper.isNull()) { fprintf(stderr, "wallpaper: %s\n", qPrintable(wallpaper)); return 1; }
        paper.copy(0, barH, size.width(), size.height() - barH).save(work + QStringLiteral("/paper.png"));
        QQmlComponent pc(&qml);
        pc.setData("import QtQuick\nImage { z: -1 }", QUrl());
        auto *pic = qobject_cast<QQuickItem *>(pc.create());
        pic->setProperty("source", QUrl::fromLocalFile(work + QStringLiteral("/paper.png")));
        pic->setParent(&view);
        pic->setParentItem(view.contentItem());
    }
    const auto screen = [&](const QImage &page) {
        if (!home) return page;
        QImage out(size, QImage::Format_ARGB32_Premultiplied);
        out.fill(view.color());
        QPainter p(&out);
        if (!paper.isNull()) p.drawImage(0, 0, paper);
        p.drawImage(0, barH, page);
        p.end();
        return phoneshots::withPhoneGlass(out);
    };
    view.show();
    QQuickItem *root = view.rootObject();
    int failed = 0;
    const auto saveImage = [&](const QString &name, const QImage &img) {
        const QString f = outDir + QStringLiteral("/%1-%2.png").arg(name, tag);
        const bool good = phoneshots::isDrawn(img) && screen(img).save(f);
        if (!good) { ++failed; fprintf(stderr, "no picture: %s\n", qPrintable(f)); }
        else printf("%s\n", qPrintable(f));
    };
    const auto shot = [&](const QString &name, const QString &q, const std::function<void()> &after = {}) {
        QMetaObject::invokeMethod(root, "setSearchText", Q_ARG(QVariant, q));
        settle(450);
        if (after) { after(); settle(450); }
        saveImage(name, view.grabWindow());
    };
    settle(150);
    c.show();
    settle(600);
    auto *m = c.menuController();
    if (home) {
        // the phone home screen: no selection moved, no keyboard focus (home mode)
        saveImage(QStringLiteral("phone-home"), view.grabWindow());
        if (states) {
            const auto page = root->findChild<QQuickItem *>(QStringLiteral("phonePage"));
            page->setProperty("allOpen", true);
            settle(300);
            saveImage(QStringLiteral("phone-allapps"), view.grabWindow());
            page->setProperty("allOpen", false);
            shot(QStringLiteral("phone-context"), QString(), [&] { m->openContextFor(QStringLiteral("pinned"), 5); });
            m->closeContext();
            shot(QStringLiteral("phone-search"), QStringLiteral("ca"));
            shot(QStringLiteral("phone-actions"), QStringLiteral(">"));
        }
        return failed ? 1 : 0;
    }
    shot(QStringLiteral("menu-home"), QString(), [&] { m->move(0, 1); m->move(1, 0); });
    shot(QStringLiteral("menu-allapps-az"), QString(), [&] { m->setSort(QStringLiteral("az")); });
    m->setSort(QStringLiteral("category"));
    shot(QStringLiteral("menu-context"), QString(), [&] { m->openContextFor(QStringLiteral("pinned"), 7); m->move(0, 1); });
    m->closeContext();
    shot(QStringLiteral("menu-info"), QString(), [&] { m->openContextFor(QStringLiteral("pinned"), 7); m->runContext(m->contextLabels().indexOf(QStringLiteral("App info"))); });
    m->back();
    shot(QStringLiteral("menu-actions"), QStringLiteral(">"));
    shot(QStringLiteral("menu-actions-system"), QStringLiteral(">"), [&] { m->setActionIndex(5); m->enter(); });
    shot(QStringLiteral("menu-search"), QStringLiteral("fire"));
    shot(QStringLiteral("menu-search-calc"), QStringLiteral("12 * (3 + 4) / 2"));
    shot(QStringLiteral("menu-power"), QString(), [&] { m->openPower(); m->runPower(3); });
    return failed ? 1 : 0;
}

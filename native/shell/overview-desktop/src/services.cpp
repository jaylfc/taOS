// SPDX-License-Identifier: AGPL-3.0-or-later
#include "services.h"

#include <QtQml>

BoardServices::BoardServices(const Options &o) {
    ThemeManager::Options t;
    t.pinnedTheme = o.theme;
    t.pinnedVariant = o.variant;
    t.reduceMotion = o.reduceMotion;
    themes = std::make_unique<ThemeManager>(&theme, t);
    style = std::make_unique<Style>(&theme);
    feed = std::make_unique<ControllerFeed>(o.runtimeDir, local.hostname());
    actions = std::make_unique<QuickActions>(&view);
    wallpaper = std::make_unique<Wallpaper>(&theme);
    board = std::make_unique<BoardState>(BoardState::Sources{&local, &gpus, feed.get(), &apps, &pools, &weather, &widgets},
                                         BoardState::filePath(o.runtimeDir));
    QObject::connect(feed.get(), &ControllerFeed::workersChanged, &gpus, [this] { gpus.setNames(feed->ownGpuNames()); });
}

bool BoardServices::startTheme(QString *error) { return themes->start(error); }

void BoardServices::registerQml() {
    const char *uri = "Taos.OverviewDesktop";
    qmlRegisterSingletonInstance(uri, 1, 0, "Style", style.get());
    qmlRegisterSingletonInstance(uri, 1, 0, "Theme", &theme);
    qmlRegisterSingletonInstance(uri, 1, 0, "View", &view);
    qmlRegisterSingletonInstance(uri, 1, 0, "Local", &local);
    qmlRegisterSingletonInstance(uri, 1, 0, "Gpus", &gpus);
    qmlRegisterSingletonInstance(uri, 1, 0, "Feed", feed.get());
    qmlRegisterSingletonInstance(uri, 1, 0, "Apps", &apps);
    qmlRegisterSingletonInstance(uri, 1, 0, "Pools", &pools);
    qmlRegisterSingletonInstance(uri, 1, 0, "Weather", &weather);
    qmlRegisterSingletonInstance(uri, 1, 0, "Widgets", &widgets);
    qmlRegisterSingletonInstance(uri, 1, 0, "Board", board.get());
    qmlRegisterSingletonInstance(uri, 1, 0, "Actions", actions.get());
    qmlRegisterSingletonInstance(uri, 1, 0, "Wallpaper", wallpaper.get());
    // The login screen's weather glyphs are reused as they are; they read their colour from Taos.Greeter's Style.
    qmlRegisterSingletonInstance("Taos.Greeter", 1, 0, "Style", style.get());
}

void BoardServices::setActive(bool on) {
    local.setActive(on);
    gpus.setActive(on);
    feed->setActive(on);
    apps.setActive(on);
    pools.setActive(on);
    board->setActive(on);
}

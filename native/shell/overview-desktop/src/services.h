// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QString>
#include <memory>

#include "actions.h"
#include "appsfeed.h"
#include "boardstate.h"
#include "controllerfeed.h"
#include "desktopview.h"
#include "glass.h"
#include "gpus.h"
#include "localstats.h"
#include "pools.h"
#include "theme.h"
#include "thememanager.h"
#include "wallpaper.h"
#include "weathermodel.h"
#include "widgetconfig.h"

// Everything the board's faces read, made once and registered as the Taos.OverviewDesktop QML singletons.
// The session component and the offscreen renderer use the same set, so a screenshot shows the code that runs.
class BoardServices {
public:
    struct Options {
        QString runtimeDir;
        QString theme, variant;      // pinned (empty: the person's appearance.json)
        bool reduceMotion = false;
    };
    explicit BoardServices(const Options &o);
    bool startTheme(QString *error);
    void registerQml();
    // Visible board: every source runs; hidden: every timer and stream stops.
    void setActive(bool on);

    Theme theme;
    std::unique_ptr<ThemeManager> themes;
    std::unique_ptr<Style> style;
    DesktopView view;
    LocalStats local;
    Gpus gpus;
    std::unique_ptr<ControllerFeed> feed;
    AppsFeed apps;
    Pools pools;
    WeatherModel weather;
    WidgetConfigWatch widgets;
    std::unique_ptr<QuickActions> actions;
    std::unique_ptr<Wallpaper> wallpaper;
    std::unique_ptr<BoardState> board;
};

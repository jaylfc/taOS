// SPDX-License-Identifier: AGPL-3.0-or-later
#include "registerquicksettings.h"

#include <QtQml>

#include "audio.h"
#include "battery.h"
#include "bluezclient.h"
#include "brightness.h"
#include "displaycontroller.h"
#include "menuhost.h"
#include "network.h"
#include "nmclient.h"
#include "pluginfaces.h"
#include "quickhost.h"
#include "quicktools.h"
#include "quickswitch.h"
#include "theme.h"
#include "thememanager.h"
#include "toastsettings.h"

static void reg(const char *uri, const char *name, QObject *obj) {
    qmlRegisterSingletonInstance(uri, 1, 0, name, obj);
}

void registerQuickSettings(QQmlEngine *, Theme *theme, ThemeManager *themes, Network *network,
                           NmClient *nm, BluezClient *bluez, Audio *audio, Battery *battery,
                           DisplayController *display, PluginFaces *plugins, Brightness *brightness,
                           QuickTools *session, ToastSettings *notify, MenuHost *menuHost, QuickHost *host,
                           AutoRotation *rotation, NightLight *nightLight) {
    const auto regBoth = [&](const char *name, QObject *obj) {
        reg("Taos.QuickSettings", name, obj);
        reg("Taos.Dock", name, obj);
    };
    regBoth("Theme", theme);
    regBoth("Themes", themes);
    regBoth("Network", network);
    regBoth("Wifi", nm);
    regBoth("Bluetooth", bluez);
    regBoth("Audio", audio);
    regBoth("Battery", battery);
    regBoth("Brightness", brightness);
    regBoth("Session", session);
    regBoth("Notify", notify);
    regBoth("Host", host);
    if (rotation) regBoth("ScreenRotation", rotation);
    if (nightLight) regBoth("NightLight", nightLight);
    // The panel embeds the bar's menu bodies, which read Taos.Bar singletons.
    reg("Taos.Bar", "Theme", theme);
    reg("Taos.Bar", "Themes", themes);
    reg("Taos.Bar", "Network", network);
    reg("Taos.Bar", "Wifi", nm);
    reg("Taos.Bar", "Bluetooth", bluez);
    reg("Taos.Bar", "Audio", audio);
    reg("Taos.Bar", "Battery", battery);
    reg("Taos.Bar", "Brightness", brightness);
    reg("Taos.Bar", "Display", display);
    reg("Taos.Bar", "MenuHost", menuHost);
    reg("Taos.Bar", "Plugins", plugins);
}

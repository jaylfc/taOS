// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Registers quick settings and the objects it reads under Taos.QuickSettings (and the same
// objects under Taos.Dock so the dock's other QML keeps working).
#include <QQmlEngine>

class Audio;
class Battery;
class BluezClient;
class Brightness;
class DisplayController;
class MenuHost;
class Network;
class NmClient;
class PluginFaces;
class QuickHost;
class QuickTools;
class AutoRotation;
class NightLight;
class Theme;
class ThemeManager;
class ToastSettings;

void registerQuickSettings(QQmlEngine *engine, Theme *theme, ThemeManager *themes, Network *network,
                           NmClient *nm, BluezClient *bluez, Audio *audio, Battery *battery,
                           DisplayController *display, PluginFaces *plugins, Brightness *brightness,
                           QuickTools *session, ToastSettings *notify, MenuHost *menuHost, QuickHost *host,
                           AutoRotation *rotation = nullptr, NightLight *nightLight = nullptr);

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QObject>
#include <memory>

#include "aboutinfo.h"
#include "audio.h"
#include "barprefs.h"
#include "bluezclient.h"
#include "catalog.h"
#include "displaypage.h"
#include "filesettings.h"
#include "framesettings.h"
#include "glass.h"
#include "gpupage.h"
#include "navigator.h"
#include "nmclient.h"
#include "pluginfaces.h"
#include "powersettings.h"
#include "pulsebackend.h"
#include "saversettings.h"
#include "soundengine.h"
#include "theme.h"
#include "thememanager.h"
#include "toastsettings.h"
#include "updatepage.h"
#include "updateplan.h"
#include "defaultapps.h"

namespace TaosSettings {

// Everything a page needs, injected, so tests and renders run against temporary folders and fake engines and
// never against the owner's live state. `Options::real()` is the production wiring (the person's own files, the
// compositor's swaymsg, the sound server and the system bus).
struct Options {
    ThemeManager::Options theme;
    QString dockPath, desktopPath, framePath, powerPath;
    QString barPath;                       // empty: ~/.config/taos/bar.json (the top bar's menus and status icons)
    QString notificationsPath;             // empty: ToastSettings::defaultPath() (taos-toasts' notifications.json)
    QString supplyRoot = QStringLiteral("/sys/class/power_supply");   // where a battery shows (Lock and screen)
    QStringList lockCommand = {QStringLiteral("loginctl"), QStringLiteral("lock-session")};   // run by Lock now; tests never lock
    SwayRunner *sway = nullptr;            // borrowed; null: a real SwayMsg is created
    QString displayConf;                   // empty: DisplayConfigFile::defaultPath()
    QString drmRoot = QStringLiteral("/sys/class/drm");
    std::function<qint64()> displayClock;
    bool watch = true;                     // follow files
    bool watchOutputs = true;              // follow monitor events (swaymsg subscribe)
    AudioBackend *audioBackend = nullptr;  // borrowed; null: PulseBackend on the user's server
    QString pulseServer;
    QString soundSettingsPath;             // empty: ~/.config/taos/sounds.json
    QStringList soundRoots;                // folders that hold sounds/<theme>; empty: the installed ones
    QString soundDataHome, soundCacheHome; // imported sounds and decoded copies; empty: the person's XDG folders
    QString dbusAddress;                   // empty: the system bus
    QString sessionBusAddress;             // empty: the session bus (plugin engines and the plugin host)
    PluginRegistry::Paths plugins = PluginRegistry::Paths::defaults();  // the person's plugins
    QString osRoot, storagePath;
    UpdatePage::Programs updates;          // tests: a stand-in program, never pkexec
    bool useDbus = true;                   // false: no BlueZ and no NetworkManager
};

class SettingsContext : public QObject {
    Q_OBJECT
    Q_PROPERTY(QObject *catalog READ catalogObject CONSTANT)
    Q_PROPERTY(QObject *nav READ navObject CONSTANT)
    Q_PROPERTY(QObject *themes READ themesObject CONSTANT)
    Q_PROPERTY(QObject *dock READ dockObject CONSTANT)
    Q_PROPERTY(QObject *defaults READ defaultsObject CONSTANT)
    Q_PROPERTY(QObject *notifications READ notificationsObject CONSTANT)
    Q_PROPERTY(bool toastsInstalled READ toastsInstalled CONSTANT)
    Q_PROPERTY(QObject *desktop READ desktopObject CONSTANT)
    Q_PROPERTY(QObject *frame READ frameObject CONSTANT)
    Q_PROPERTY(QObject *bar READ barObject CONSTANT)
    Q_PROPERTY(QObject *power READ powerObject CONSTANT)
    Q_PROPERTY(QObject *saver READ saverObject CONSTANT)
    Q_PROPERTY(QObject *display READ displayObject CONSTANT)
    Q_PROPERTY(QObject *audio READ audioObject CONSTANT)
    Q_PROPERTY(QObject *sounds READ soundsObject CONSTANT)
    Q_PROPERTY(QObject *wifi READ wifiObject CONSTANT)
    Q_PROPERTY(QObject *bluetooth READ bluetoothObject CONSTANT)
    Q_PROPERTY(QObject *plugins READ pluginsObject CONSTANT)
    Q_PROPERTY(QObject *about READ aboutObject CONSTANT)
    Q_PROPERTY(QObject *gpu READ gpuObject CONSTANT)
    Q_PROPERTY(QObject *updates READ updatesObject CONSTANT)
    Q_PROPERTY(QObject *updatePlan READ updatePlanObject CONSTANT)
    Q_PROPERTY(QVariantList shortcuts READ shortcuts CONSTANT)
public:
    explicit SettingsContext(const Options &o, QObject *parent = nullptr);
    ~SettingsContext() override;

    Catalog *catalog() { return &m_catalog; }
    Navigator *nav() { return &m_nav; }
    ThemeManager *themes() { return m_themes.get(); }
    DockSettings *dock() { return &m_dock; }
    DefaultApps *defaults() { return &m_defaults; }
    ToastSettings *notifications() { return &m_notifications; }
    bool toastsInstalled() const;
    DesktopSettings *desktop() { return &m_desktop; }
    FrameSettings *frame() { return &m_frame; }
    PowerSettings *power() { return &m_power; }
    SaverSettings *saver() { return &m_saver; }
    DisplayPage *display() { return m_display.get(); }
    Audio *audio() { return m_audio.get(); }
    NmClient *wifi() { return m_nm.get(); }
    BluezClient *bluetooth() { return m_bluez.get(); }
    PluginFaces *plugins() { return m_plugins.get(); }
    AboutInfo *about() { return &m_about; }
    GpuPage *gpu() { return &m_gpu; }
    UpdatePage *updates() { return &m_updates; }
    UpdatePlan *updatePlan() { return &m_updatePlan; }
    Theme *theme() { return &m_theme; }
    Style *style() { return &m_style; }
    QVariantList shortcuts() const;

    QObject *catalogObject() { return &m_catalog; }
    QObject *navObject() { return &m_nav; }
    QObject *themesObject() { return m_themes.get(); }
    QObject *dockObject() { return &m_dock; }
    QObject *defaultsObject() { return &m_defaults; }
    QObject *notificationsObject() { return &m_notifications; }
    QObject *desktopObject() { return &m_desktop; }
    QObject *frameObject() { return &m_frame; }
    QObject *barObject() { return &m_bar; }
    QObject *powerObject() { return &m_power; }
    QObject *saverObject() { return &m_saver; }
    QObject *displayObject() { return m_display.get(); }
    QObject *audioObject() { return m_audio.get(); }
    QObject *soundsObject() { return m_sounds.get(); }
    SoundEngine *sounds() { return m_sounds.get(); }
    QObject *wifiObject() { return m_nm.get(); }
    QObject *bluetoothObject() { return m_bluez.get(); }
    QObject *pluginsObject() { return m_plugins.get(); }
    QObject *aboutObject() { return &m_about; }
    QObject *gpuObject() { return &m_gpu; }
    QObject *updatesObject() { return &m_updates; }
    QObject *updatePlanObject() { return &m_updatePlan; }

    // The page that is showing asks for the engines it needs, and lets go when it is hidden.
    // What the desktop would look like in one variant ("dark"|"light") with the theme, options and wallpaper chosen now:
    // {ground, surface, accent, text, wallpaper}. Read only, for the previews on Appearance.
    Q_INVOKABLE QVariantMap modePreview(const QString &variant) const;
    Q_INVOKABLE void setNetworkActive(bool on);
    // The first row of a list model whose boolean role `active` is true (-1: none). For the pickers.
    Q_INVOKABLE int activeRow(QObject *model) const;
    // Say `text` to assistive technology (a changed setting, a state change). `item` is any visible QML item or window.
    Q_INVOKABLE void announce(QObject *item, const QString &text) const;

private:
    Catalog m_catalog;
    Navigator m_nav;
    Theme m_theme;
    Style m_style;
    std::unique_ptr<ThemeManager> m_themes;
    DockSettings m_dock;
    DefaultApps m_defaults;
    ToastSettings m_notifications;
    DesktopSettings m_desktop;
    FrameSettings m_frame;
    BarPrefs m_bar;
    PowerSettings m_power;
    SaverSettings m_saver;   // Lock and screen > Screensaver (its client is the app's default one)
    std::unique_ptr<SwayRunner> m_ownSway;
    std::unique_ptr<DisplayPage> m_display;
    std::unique_ptr<AudioBackend> m_ownAudio;
    std::unique_ptr<Audio> m_audio;
    std::unique_ptr<SoundSettings> m_soundSettings;
    std::unique_ptr<SoundCatalog> m_soundCatalog;
    std::unique_ptr<SoundEngine> m_sounds;
    QDBusConnection m_bus;
    std::unique_ptr<NmClient> m_nm;
    std::unique_ptr<BluezClient> m_bluez;
    std::unique_ptr<PluginFaces> m_plugins;
    AboutInfo m_about;
    GpuPage m_gpu;   // Graphics cards & memory (its client is the app's default one)
    UpdatePage m_updates;
    UpdatePlan m_updatePlan;   // Software update for all machines on the controller
    bool m_dbus;
};

} // namespace TaosSettings

// SPDX-License-Identifier: AGPL-3.0-or-later
#include "context.h"

#include <QAbstractItemModel>
#include <QAccessible>
#include <QFont>
#include <QGuiApplication>
#include <QStandardPaths>
#include <QUrl>

#include "inputdevices.h"
#include "kscreenrunner.h"
#include "shortcuts.h"

using namespace Qt::StringLiterals;

namespace TaosSettings {

bool SettingsContext::toastsInstalled() const { return !QStandardPaths::findExecutable(u"taos-toasts"_s).isEmpty(); }

SettingsContext::SettingsContext(const Options &o, QObject *parent)
    : QObject(parent), m_catalog(), m_nav(&m_catalog), m_style(&m_theme),
      m_dock(o.dockPath.isEmpty() ? DockSettings::defaultPath() : o.dockPath, o.watch),
      m_defaults(o.watch),
      m_notifications(o.notificationsPath.isEmpty() ? ToastSettings::defaultPath() : o.notificationsPath, o.watch),
      m_desktop(o.desktopPath.isEmpty() ? DesktopSettings::defaultPath() : o.desktopPath, o.watch),
      m_frame(o.framePath.isEmpty() ? FrameSettings::defaultPath() : o.framePath,
              o.sessionBusAddress, o.watch),
      m_bar(o.barPath),
      m_power(o.powerPath.isEmpty() ? PowerSettings::defaultPath() : o.powerPath, o.watch, o.supplyRoot, o.lockCommand),
      m_bus(QDBusConnection::systemBus()), m_about(o.osRoot, o.storagePath), m_updates(o.updates), m_dbus(o.useDbus)
{
    // Inter is the taOS face: ask for it wherever a text names no family of its own (the title bar)
    QFont font = QGuiApplication::font();
    font.setFamilies({u"Inter"_s, u"Noto Sans"_s, u"DejaVu Sans"_s});
    QGuiApplication::setFont(font);
    // Catalog: the first-party sections and settings.
    {
        std::unique_ptr<Catalog> built(Catalog::withBuiltins());
        for (const SectionEntry &s : built->sectionList())
            m_catalog.addSection(s);
        for (const SettingEntry &s : built->settingList())
            m_catalog.addSetting(s);
    }
    m_catalog.setShortcutsApply(keyboardShortcutsApply);
    m_nav.navigate(m_catalog.sectionList().first().id);
    connect(&m_nav, &Navigator::subjectRequested, &m_gpu, &GpuPage::selectToken);

    m_themes = std::make_unique<ThemeManager>(&m_theme, o.theme);
    QString err;
    if (!m_themes->start(&err))
        qWarning("taos-settings: theme not loaded (%s)", qUtf8Printable(err));

    SwayRunner *sway = o.sway;
    if (!sway) {
        m_ownSway = makeOutputsRunner();
        sway = m_ownSway.get();
    }
    DisplayConfigFile cfg = o.displayConf.isEmpty() ? DisplayConfigFile() : DisplayConfigFile(o.displayConf);
    m_display = std::make_unique<DisplayPage>(sway, cfg, o.drmRoot, o.displayClock, o.watchOutputs);

    AudioBackend *backend = o.audioBackend;
    if (!backend) {
        m_ownAudio = std::make_unique<PulseBackend>(o.pulseServer);
        backend = m_ownAudio.get();
    }
    m_audio = std::make_unique<Audio>(backend);
    // Sounds: the same engine the bar runs, so the slider here gives the same feedback as the keys do.
    m_soundSettings = std::make_unique<SoundSettings>(o.soundSettingsPath);
    m_soundCatalog = std::make_unique<SoundCatalog>(o.soundRoots, o.soundDataHome, o.soundCacheHome);
    m_sounds = std::make_unique<SoundEngine>(backend, m_soundSettings.get(), m_soundCatalog.get());
    connect(m_audio.get(), &Audio::personChangedVolume, m_sounds.get(), &SoundEngine::volumeChangedByPerson);

    if (!o.dbusAddress.isEmpty())
        m_bus = QDBusConnection::connectToBus(o.dbusAddress, u"taos-settings-net"_s);
    m_nm = std::make_unique<NmClient>(m_bus);
    m_bluez = std::make_unique<BluezClient>(m_bus);
    // Plugins: their settings.panel sections, and the list to switch or remove them. Engines are on the session bus.
    m_plugins = std::make_unique<PluginFaces>(o.plugins, !o.useDbus ? QDBusConnection(u"none"_s)
                                              : o.sessionBusAddress.isEmpty() ? QDBusConnection::sessionBus()
                                              : QDBusConnection::connectToBus(o.sessionBusAddress, u"taos-settings-session"_s));
    if (o.useDbus) {
        m_nm->start();
        m_bluez->start();
    }
}

SettingsContext::~SettingsContext() = default;

QVariantList SettingsContext::shortcuts() const { return shellShortcuts(); }

QVariantMap SettingsContext::modePreview(const QString &variant) const
{
    const ThemeDef *def = m_themes->catalog().find(m_themes->themeId());
    if (!def || def->variants.isEmpty())
        return {};
    const ThemeDef shown = m_themes->catalog().shown(*def, m_themes->requested());
    const QString v = shown.hasVariant(variant) ? variant : shown.variants.first();
    const TokenSet colours = shown.colors.value(v);
    const ResolvedWallpaper rw = resolveWallpaper(m_themes->requested(), shown, m_themes->wallpaperCatalog());
    const QString file = !rw.file.isEmpty() ? rw.file : m_themes->wallpaperCatalog().previewFile(rw.id, v);
    return {{u"ground"_s, colours[ThemeTokens::Ground]},
            {u"surface"_s, colours[ThemeTokens::Surface]},
            {u"accent"_s, colours[ThemeTokens::Accent]},
            {u"text"_s, colours[ThemeTokens::Text]},
            {u"wallpaper"_s, file.isEmpty() ? QString() : QUrl::fromLocalFile(file).toString()}};
}

void SettingsContext::setNetworkActive(bool on)
{
    m_nm->setActive(on);
    m_bluez->setActive(on);
}

int SettingsContext::activeRow(QObject *model) const
{
    auto *m = qobject_cast<QAbstractItemModel *>(model);
    if (!m)
        return -1;
    const QHash<int, QByteArray> roles = m->roleNames();
    int role = -1;
    for (auto it = roles.begin(); it != roles.end(); ++it)
        if (it.value() == "active")
            role = it.key();
    if (role < 0)
        return -1;
    for (int i = 0; i < m->rowCount(); ++i)
        if (m->data(m->index(i, 0), role).toBool())
            return i;
    return -1;
}

void SettingsContext::announce(QObject *item, const QString &text) const
{
    if (!item || text.isEmpty() || !QAccessible::isActive())
        return;
    QAccessibleAnnouncementEvent ev(item, text);
    QAccessible::updateAccessibility(&ev);
}

} // namespace TaosSettings

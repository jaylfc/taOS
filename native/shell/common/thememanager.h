// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDateTime>
#include <QFileSystemWatcher>
#include <QObject>
#include <QTimer>
#include <QVariantList>
#include <functional>

#include "appearance.h"
#include "theme.h"
#include "themecatalog.h"
#include "wallpaperindex.h"

// ThemeManager: the choice of theme and mode, live. It reads appearance.json, watches it (and
// its folder, and the theme folders), resolves "auto" against the clock, and drives a Theme so
// every component bound to that Theme recolours at once. Also the model of the picker.
//
// Roles:
//  - Session: a person's session. Reads ~/.config/taos/appearance.json, writes it on a choice,
//    and keeps a world-readable copy at <mirrorDir>/<uid>.json when that folder exists and is
//    writable, so the greeter can show this person's choice before they log in.
//  - Greeter: runs before login as another user. Reads the system default (/etc/taos/appearance.json,
//    else graphite dark) and, per selected person, only <mirrorDir>/<uid>.json. Never reads a home folder.
class ThemeManager : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString themeId READ themeId NOTIFY appearanceChanged)
    Q_PROPERTY(QString themeName READ themeName NOTIFY appearanceChanged)
    Q_PROPERTY(QString paletteId READ paletteId NOTIFY appearanceChanged)
    Q_PROPERTY(QString paletteName READ paletteName NOTIFY appearanceChanged)
    Q_PROPERTY(QString mode READ mode NOTIFY appearanceChanged)
    Q_PROPERTY(QString variant READ variant NOTIFY appearanceChanged)
    Q_PROPERTY(QVariantList themes READ themes NOTIFY themesChanged)
    Q_PROPERTY(QVariantList palettes READ palettes NOTIFY themesChanged)
    Q_PROPERTY(QVariantList modes READ modes NOTIFY appearanceChanged)
    Q_PROPERTY(QString description READ description NOTIFY appearanceChanged)
    Q_PROPERTY(QString windowButtons READ windowButtons NOTIFY appearanceChanged)
    Q_PROPERTY(QString windowButtonsChoice READ windowButtonsChoice NOTIFY appearanceChanged)
    Q_PROPERTY(QVariantList options READ options NOTIFY appearanceChanged)
    Q_PROPERTY(QStringList notes READ notes NOTIFY appearanceChanged)
    Q_PROPERTY(QVariantList wallpapers READ wallpapers NOTIFY wallpapersChanged)
    Q_PROPERTY(QString wallpaperId READ wallpaperId NOTIFY appearanceChanged)
    Q_PROPERTY(bool wallpaperNamed READ wallpaperNamed NOTIFY appearanceChanged)
    Q_PROPERTY(bool wallpaperNameChoice READ wallpaperNameChoice NOTIFY appearanceChanged)
    Q_PROPERTY(QString wallpaperChoice READ wallpaperChoice NOTIFY appearanceChanged)
    Q_PROPERTY(QString themeWallpaperPreview READ themeWallpaperPreview NOTIFY appearanceChanged)
    Q_PROPERTY(QString themeWallpaperTitle READ themeWallpaperTitle NOTIFY appearanceChanged)
    Q_PROPERTY(bool lockWallpaperOwn READ lockWallpaperOwn NOTIFY appearanceChanged)
    Q_PROPERTY(bool lockWallpaperMissing READ lockWallpaperMissing NOTIFY appearanceChanged)
    Q_PROPERTY(QVariantList lockWallpapers READ lockWallpapers NOTIFY wallpapersChanged)
    Q_PROPERTY(bool lockWallpaperNamed READ lockWallpaperNamed NOTIFY appearanceChanged)
    Q_PROPERTY(bool lockWallpaperNameChoice READ lockWallpaperNameChoice NOTIFY appearanceChanged)
public:
    enum class Role { Session, Greeter };
    struct Options {
        Role role = Role::Session;
        QString appearancePath;                 // default: AppearanceFile::userPath()
        QString systemPath;                     // default: AppearanceFile::systemPath()
        QString mirrorDir;                      // default: AppearanceFile::mirrorDir()
        QStringList themeDirs;                  // default: ThemeCatalog::standardDirs(role == Session)
        QString builtinDir;                     // default: ThemeCatalog::builtinDir()
        QString wallpaperDir;                   // default: WallpaperCatalog::defaultDir()
        QString pinnedTheme;                    // set: wins over the file (command line, screenshots)
        QString pinnedVariant;                  // "dark" | "light" | "auto": wins over the file
        bool reduceMotion = false;
        int transitionMs = 150;
        bool watch = true;
        int uid = -1;                           // session: the mirror's name; default getuid()
        std::function<QDateTime()> clock;       // default: the system clock
    };
    explicit ThemeManager(Theme *theme, const Options &o, QObject *parent = nullptr);

    // Reads everything and shows it. Returns false only when no theme at all is usable.
    bool start(QString *error = nullptr);

    QString themeId() const { return m_shownId; }
    QString themeName() const;
    QString paletteId() const { return m_app.palette; }
    QString paletteName() const;
    QString mode() const { return m_app.mode; }
    QString variant() const { return m_variant; }
    QString description() const;
    const Appearance &requested() const { return m_app; }
    QVariantList themes() const;     // [{id,name,description,swatches:[css,css,css],current}]
    QVariantList palettes() const;   // [{id,name,description,swatches,current}], "" = the theme's own colours
    QVariantList modes() const;      // [{id,label,current}] dark, light, auto
    // One entry per picture: [{id,picture,title,preview,current}]. `picture` is the id with the taOS name; `id` is the
    // version (with or without the name) that choosing it sets, the same version as the one showing now.
    QVariantList wallpapers() const;
    bool wallpaperNamed() const;       // the picture showing now is the one with the taOS name on it
    bool wallpaperNameChoice() const;  // the picture showing now comes with and without the name
    QString wallpaperId() const { return m_theme->wallpaperId(); }
    QString wallpaperChoice() const; // "theme" or the wallpaper id chosen for the current theme
    QString themeWallpaperPreview() const;
    QString themeWallpaperTitle() const;
    const WallpaperEntry *shownWallpaper() const;   // null while a theme's own picture shows

    // The lock screen picture (thememanager_lock.cpp): the desktop's, or the person's own.
    bool lockWallpaperOwn() const { return !m_app.lockWallpaper.isEmpty(); }
    bool lockWallpaperMissing() const;   // an own picture is chosen and is not installed
    QString lockWallpaperId() const;     // what the lock screen shows; "" while it is a theme's own file
    QVariantList lockWallpapers() const; // like wallpapers(), for the own lock picture
    bool lockWallpaperNamed() const;
    bool lockWallpaperNameChoice() const;
    Q_INVOKABLE bool setLockWallpaperOwn(bool own);
    Q_INVOKABLE bool setLockWallpaper(const QString &id);
    Q_INVOKABLE bool setLockWallpaperNamed(bool named);
    // Greeter: the selected person's lock picture; "" when no copy of theirs was read.
    QString signInWallpaperId() const;
    const ThemeCatalog &catalog() const { return m_cat; }
    const WallpaperCatalog &wallpaperCatalog() const { return m_wallpapers; }
    // "Theme: Graphite + Ice, dark" (auto: "Theme: Graphite, auto, light now").
    QString announcementText() const;

    // Picker actions: apply live and save. False (with `error`) when the theme or palette is unknown or the file cannot be written.
    Q_INVOKABLE bool setTheme(const QString &id);
    Q_INVOKABLE bool setPalette(const QString &id);
    Q_INVOKABLE bool setMode(const QString &mode);
    // The side of the window buttons: "left", "right" or "theme" (follow the theme's windowButtons). Live and saved.
    Q_INVOKABLE bool setWindowButtons(const QString &choice);
    Q_INVOKABLE bool setWallpaper(const QString &choice);
    // Shows the same picture with or without the taOS name. False when it has only one version.
    Q_INVOKABLE bool setWallpaperNamed(bool named);
    QString windowButtons() const { return m_theme->windowButtons(); }                 // the side in effect
    QString windowButtonsChoice() const { return m_app.windowButtons.isEmpty() ? QStringLiteral("theme") : m_app.windowButtons; }
    Q_INVOKABLE bool choose(const QString &id, const QString &mode);
    // The options the showing theme offers: [{key,label,current,choices:[{id,label,available,note,current}]}].
    QVariantList options() const;
    // Say in plain words what a saved choice cannot show (for example "Window depth: On is not available on this system yet").
    QStringList notes() const { return m_notes; }
    // The same for the QML pickers: the showing theme, no error out parameter.
    Q_INVOKABLE bool chooseOption(const QString &key, const QString &choice) { return setOption(m_shownId, key, choice, nullptr); }
    Q_INVOKABLE bool setOption(const QString &themeId, const QString &key, const QString &choice, QString *error = nullptr);

    // Greeter: show this person's choice (their mirror file), else the system default.
    // `owner`: who must own the file, when it is not the person with that number.
    void previewUser(int uid, int owner = -1);
    // Re-read the files and the clock now (also what the watcher and the minute timer call).
    void reload();
    void rescanThemes();
    QString lastWriteError() const { return m_writeError; }
    // Why the wanted theme is not the one showing ("" when it is): a refused or missing theme leaves the previous one in place.
    QString lastError() const { return m_lastError; }

signals:
    void appearanceChanged();
    void themesChanged();
    void wallpapersChanged();
    void announce(const QString &text);   // spoken by the picker after a choice

private:
    Appearance readSource();
    bool saveChoice(const QString &failed);   // writes m_app and tells everybody; `failed` takes the reason
    QVariantList pictureList(const QString &current, bool named, const QString &variant) const;
    QString desktopPictureForLock() const;
    void showCurrent(bool announceIt);
    void rewatch();
    void emitAppearance();
    QString mirrorPath() const;
    void writeMirror();
    QDateTime now() const { return m_o.clock ? m_o.clock() : QDateTime::currentDateTime(); }

    Theme *m_theme;
    Options m_o;
    ThemeCatalog m_cat;
    WallpaperCatalog m_wallpapers;
    Appearance m_app;
    ThemeDef m_good;
    QStringList m_notes;
    bool m_haveGood = false;
    QString m_lastError;
    QString m_lastWallpaperWarning;
    QString m_shownId, m_variant = QStringLiteral("dark"), m_writeError;
    int m_previewUid = -1, m_previewOwner = -1;
    bool m_personShown = false;   // greeter: the selected person's copy was read
    QFileSystemWatcher m_watch;
    QTimer m_debounce, m_tick;
    bool m_started = false;
};

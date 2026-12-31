// SPDX-License-Identifier: AGPL-3.0-or-later
#include "thememanager.h"

#include <QDir>
#include <QFileInfo>
#include <QUrl>
#include <cstdio>
#include <unistd.h>

ThemeManager::ThemeManager(Theme *theme, const Options &o, QObject *parent) : QObject(parent), m_theme(theme), m_o(o) {
    if (m_o.appearancePath.isEmpty()) m_o.appearancePath = AppearanceFile::userPath();
    if (m_o.systemPath.isEmpty()) m_o.systemPath = AppearanceFile::systemPath();
    if (m_o.mirrorDir.isEmpty()) m_o.mirrorDir = AppearanceFile::mirrorDir();
    if (m_o.themeDirs.isEmpty()) m_o.themeDirs = ThemeCatalog::standardDirs(m_o.role == Role::Session);
    if (m_o.builtinDir.isEmpty()) m_o.builtinDir = ThemeCatalog::builtinDir();
    if (m_o.wallpaperDir.isEmpty()) m_o.wallpaperDir = WallpaperCatalog::defaultDir();
    if (m_o.uid < 0) m_o.uid = int(getuid());
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(25);
    connect(&m_debounce, &QTimer::timeout, this, [this] { reload(); });
    connect(&m_watch, &QFileSystemWatcher::fileChanged, this, [this] { m_debounce.start(); });
    connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] { m_debounce.start(); });
    // "auto" follows the clock; looking once a minute is cheap and survives suspend and clock changes.
    m_tick.setInterval(60 * 1000);
    connect(&m_tick, &QTimer::timeout, this, [this] {
        if (m_app.mode == QLatin1String("auto")) showCurrent(false);
    });
}

bool ThemeManager::start(QString *error) {
    m_theme->setTransitionMs(0);  // the first paint is not a fade
    m_cat.scan(m_o.themeDirs, m_o.builtinDir);
    m_wallpapers.load(m_o.wallpaperDir);
    m_app = readSource();
    const bool ok = [&] {
        const ThemeDef *d = m_cat.resolve(m_app.theme);
        if (!d) {
            if (error) *error = QStringLiteral("no usable theme is installed");
            return false;
        }
        return true;
    }();
    if (!ok) return false;
    showCurrent(false);
    m_theme->setTransitionMs(m_o.transitionMs);
    m_started = true;
    if (m_o.watch) rewatch();
    m_tick.start();
    if (m_o.role == Role::Session) writeMirror();
    emit themesChanged();
    emit wallpapersChanged();
    return true;
}

Appearance ThemeManager::readSource() {
    Appearance a;
    if (m_o.role == Role::Session) {
        if (QFileInfo::exists(m_o.appearancePath)) AppearanceFile::read(m_o.appearancePath, &a);
        else AppearanceFile::read(m_o.systemPath, &a);  // a new person starts from the system default
    } else {
        AppearanceFile::read(m_o.systemPath, &a);
        Appearance u;
        m_personShown = m_previewUid >= 0 && AppearanceFile::readPublic(
            m_o.mirrorDir + QLatin1Char('/') + QString::number(m_previewUid) + QStringLiteral(".json"), m_previewOwner, &u);
        if (m_personShown) a = u;
    }
    // Command line and environment win over the file, field by field.
    if (!m_o.pinnedTheme.isEmpty() && validThemeId(m_o.pinnedTheme)) a.theme = m_o.pinnedTheme;
    if (AppearanceFile::validMode(m_o.pinnedVariant)) a.mode = m_o.pinnedVariant;
    return a;
}

void ThemeManager::showCurrent(bool announceIt) {
    const ThemeDef *d = m_cat.find(m_app.theme);
    if (!d) {
        // Wanted but missing or refused (a broken edit, a deleted folder). Once something is showing, that stays:
        // a bad theme can never leave the shell without one. Only start-up falls back to the default theme.
        if (m_started && m_haveGood) {
            QString why = QStringLiteral("it is not installed");
            for (const auto &r : m_cat.refused()) if (r.id == m_app.theme) why = r.message;
            const QString msg = tr("Theme '%1' was not applied (%2); '%3' stays.").arg(m_app.theme, why, m_good.id);
            if (msg != m_lastError) fprintf(stderr, "taos-theme: %s\n", qPrintable(msg));
            m_lastError = msg;
            return;
        }
        d = m_cat.resolve(m_app.theme);
        if (!d) return;
    }
    m_lastError.clear();
    QStringList notes;
    const ThemeDef eff = m_cat.shown(*d, m_app, &notes);
    m_notes = notes;
    m_good = eff;
    m_haveGood = true;
    d = &m_good;
    const QString oldVariant = m_variant, oldId = m_shownId;
    const QString oldWpId = m_theme->wallpaperId(), oldWpPath = m_theme->wallpaperPath();
    QString v = AppearanceFile::resolveVariant(m_app.mode, now());
    if (!d->hasVariant(v)) {
        const QString fallback = d->hasVariant(QStringLiteral("dark")) ? QStringLiteral("dark") : d->variants.value(0);
        if (!fallback.isEmpty() && fallback != v) {
            notes << tr("This theme is %1 only; %2 colours are showing.").arg(fallback, fallback);
            m_notes = notes;
            v = fallback;
        }
    }
    const ResolvedWallpaper rw = resolveWallpaper(m_app, *d, m_wallpapers);
    if (!rw.warning.isEmpty() && rw.warning != m_lastWallpaperWarning) {
        fprintf(stderr, "%s\n", qPrintable(rw.warning));
    }
    m_lastWallpaperWarning = rw.warning;
    m_theme->apply(*d, v, m_o.reduceMotion, rw.id, rw.file);
    m_theme->setWindowButtonsOverride(m_app.windowButtons);
    m_shownId = m_theme->id();
    m_variant = m_theme->variant();
    if (m_variant != oldVariant || m_shownId != oldId ||
        m_theme->wallpaperId() != oldWpId || m_theme->wallpaperPath() != oldWpPath || announceIt)
        emitAppearance();
    if (announceIt) emit announce(announcementText());
}

void ThemeManager::reload() {
    if (!m_started) return;
    const QStringList before = [&] { QStringList l; for (const ThemeDef &d : m_cat.themes()) l << d.id + d.source; return l; }();
    m_cat.scan(m_o.themeDirs, m_o.builtinDir);
    m_wallpapers.load(m_o.wallpaperDir);
    QStringList after;
    for (const ThemeDef &d : m_cat.themes()) after << d.id + d.source;
    if (before != after) emit themesChanged();
    const Appearance a = readSource();
    const bool modeOrThemeChanged = a != m_app;
    m_app = a;
    showCurrent(false);
    if (modeOrThemeChanged) emitAppearance();
    if (modeOrThemeChanged && m_o.role == Role::Session) writeMirror();
    if (m_o.watch) rewatch();
}

void ThemeManager::rescanThemes() {
    m_cat.scan(m_o.themeDirs, m_o.builtinDir);
    m_wallpapers.load(m_o.wallpaperDir);
    emit themesChanged();
    emit wallpapersChanged();
    showCurrent(false);
}

void ThemeManager::rewatch() {
    // Watch the file, its folder (the file is replaced by a rename, and may not exist yet), and
    // the theme folders. When the folder does not exist yet, the nearest folder that does.
    QStringList want;
    auto addExisting = [&](QString p) {
        QFileInfo fi(p);
        while (!fi.exists() && fi.absoluteDir().absolutePath() != fi.absoluteFilePath()) fi = QFileInfo(fi.absolutePath());
        if (fi.exists()) want << fi.absoluteFilePath();
    };
    const QString file = m_o.role == Role::Session ? m_o.appearancePath : m_o.systemPath;
    if (QFileInfo::exists(file)) want << QFileInfo(file).absoluteFilePath();
    addExisting(QFileInfo(file).absolutePath());
    if (m_o.role == Role::Session)
        for (const QString &d : std::as_const(m_o.themeDirs)) addExisting(d);
    const QStringList have = m_watch.files() + m_watch.directories();
    QStringList add;
    for (const QString &w : std::as_const(want)) if (!have.contains(w)) add << w;
    if (!add.isEmpty()) m_watch.addPaths(add);
}

QString ThemeManager::mirrorPath() const { return m_o.mirrorDir + QLatin1Char('/') + QString::number(m_o.uid) + QStringLiteral(".json"); }

void ThemeManager::writeMirror() {
    // Best effort: only when the folder exists and is writable by this person.
    const QFileInfo dir(m_o.mirrorDir);
    if (!dir.isDir() || !dir.isWritable()) return;
    AppearanceFile::write(mirrorPath(), m_app, nullptr, true);
}

void ThemeManager::previewUser(int uid, int owner) {
    if (m_o.role != Role::Greeter) return;
    m_previewUid = uid;
    m_previewOwner = owner < 0 ? uid : owner;
    reload();
}

void ThemeManager::emitAppearance() {
    emit appearanceChanged();
    emit themesChanged();  // the chips' current mark and swatches follow the variant
    emit wallpapersChanged();
}

QString ThemeManager::themeName() const {
    const ThemeDef *d = m_cat.find(m_shownId);
    return d ? d->name : m_shownId;
}

QString ThemeManager::description() const {
    const ThemeDef *d = m_cat.find(m_shownId);
    return d ? d->description : QString();
}

QVariantList ThemeManager::themes() const {
    QVariantList out;
    for (const ThemeDef &d : m_cat.themes()) {
        QVariantMap m;
        m.insert(QStringLiteral("id"), d.id);
        m.insert(QStringLiteral("name"), d.name);
        m.insert(QStringLiteral("description"), d.description);
        QVariantList sw;
        const QString v = d.hasVariant(m_variant) ? m_variant : d.variants.value(0);
        for (const QColor &c : d.swatches.value(v)) sw << c;
        m.insert(QStringLiteral("swatches"), sw);
        m.insert(QStringLiteral("current"), d.id == m_shownId);
        out << m;
    }
    return out;
}

QVariantList ThemeManager::palettes() const {
    QVariantList out;
    auto add = [&](const QString &id, const QString &name, const QString &description, const QVariantList &sw) {
        QVariantMap m;
        m.insert(QStringLiteral("id"), id);
        m.insert(QStringLiteral("name"), name);
        m.insert(QStringLiteral("description"), description);
        m.insert(QStringLiteral("swatches"), sw);
        m.insert(QStringLiteral("current"), m_app.palette == id);
        out << m;
    };
    // "Theme's own colours" first.
    QVariantList own;
    if (m_haveGood) {
        const ThemeDef *base = m_cat.find(m_shownId);
        const QString v = (base && base->hasVariant(m_variant)) ? m_variant : (base && !base->variants.isEmpty() ? base->variants.value(0) : QString());
        if (base && !v.isEmpty()) for (const QColor &c : base->swatches.value(v)) own << c;
    }
    add(QString(), tr("Theme's own colours"), tr("The colours the theme was made with."), own);
    for (const PaletteDef &p : m_cat.palettes()) {
        QVariantList sw;
        const QString v = p.hasVariant(m_variant) ? m_variant : (p.variants.isEmpty() ? QString() : p.variants.value(0));
        if (!v.isEmpty()) for (const QColor &c : p.swatches.value(v)) sw << c;
        add(p.id, p.name, p.description, sw);
    }
    return out;
}

QString ThemeManager::paletteName() const {
    if (m_app.palette.isEmpty()) return tr("Theme's own colours");
    const PaletteDef *p = m_cat.findPalette(m_app.palette);
    return p ? p->name : m_app.palette;
}

QVariantList ThemeManager::modes() const {
    static const struct { const char *id; const char *label; } kModes[] = {{"dark", "Dark"}, {"light", "Light"}, {"auto", "Auto"}};
    QVariantList out;
    for (const auto &m : kModes) {
        QVariantMap v;
        v.insert(QStringLiteral("id"), QString::fromLatin1(m.id));
        v.insert(QStringLiteral("label"), tr(m.label));
        v.insert(QStringLiteral("current"), m_app.mode == QLatin1String(m.id));
        out << v;
    }
    return out;
}

QString ThemeManager::announcementText() const {
    const QString pal = m_app.palette.isEmpty() ? QString() : tr(", palette %1").arg(paletteName());
    if (m_app.mode == QLatin1String("auto"))
        return tr("Theme: %1%2, auto, %3 now").arg(themeName(), pal, m_variant == QLatin1String("light") ? tr("light") : tr("dark"));
    return tr("Theme: %1%2, %3").arg(themeName(), pal, m_variant == QLatin1String("light") ? tr("light") : tr("dark"));
}

bool ThemeManager::choose(const QString &id, const QString &mode) {
    QString theme = id;
    QString palette = m_app.palette;
    if (isLegacyPaletteId(id)) { theme = QString::fromLatin1(ThemeCatalog::kDefaultId); palette = id; }
    if (!m_cat.find(theme) || !AppearanceFile::validMode(mode)) return false;
    Appearance a = m_app;   // every other choice of the person stays
    a.theme = theme;
    a.palette = palette;
    a.mode = mode;
    m_writeError.clear();
    m_app = a;
    showCurrent(true);  // live first, then the file: the screen must not wait for the disk
    if (m_o.role == Role::Session) {
        if (!AppearanceFile::write(m_o.appearancePath, a, &m_writeError)) {
            emit announce(tr("Could not save the theme: %1").arg(m_writeError));
            return false;
        }
        writeMirror();
        if (m_o.watch) rewatch();
    }
    emitAppearance();
    return true;
}

bool ThemeManager::setPalette(const QString &id) {
    const QString want = (id == QLatin1String("theme") || id.isEmpty()) ? QString() : id;
    if (!want.isEmpty() && !m_cat.findPalette(want)) return false;
    m_writeError.clear();
    m_app.palette = want;
    showCurrent(false);
    if (m_o.role == Role::Session) {
        if (!AppearanceFile::write(m_o.appearancePath, m_app, &m_writeError)) {
            emit announce(tr("Could not save the palette: %1").arg(m_writeError));
            return false;
        }
        writeMirror();
        if (m_o.watch) rewatch();
    }
    emit announce(tr("Palette: %1").arg(paletteName()));
    emitAppearance();
    return true;
}

bool ThemeManager::setWindowButtons(const QString &choice) {
    if (choice != QLatin1String("theme") && !validButtonSide(choice)) return false;
    m_writeError.clear();
    m_app.windowButtons = choice == QLatin1String("theme") ? QString() : choice;
    showCurrent(false);
    return saveChoice(tr("Could not save the setting: %1"));
}

QString ThemeManager::wallpaperChoice() const {
    const QString tid = m_shownId.isEmpty() ? m_app.theme : m_shownId;
    const QString pick = m_app.wallpaper.value(tid);
    return (!pick.isEmpty() && m_wallpapers.hasId(pick)) ? pick : QStringLiteral("theme");
}

QString ThemeManager::themeWallpaperPreview() const {
    if (!m_haveGood) return {};
    Appearance noOverride = m_app;
    noOverride.wallpaper.remove(m_good.id);
    const ResolvedWallpaper rw = resolveWallpaper(noOverride, m_good, m_wallpapers);
    const QString file = !rw.file.isEmpty() ? rw.file : m_wallpapers.previewFile(rw.id, m_variant);
    return file.isEmpty() ? QString() : QUrl::fromLocalFile(file).toString();
}

QString ThemeManager::themeWallpaperTitle() const {
    if (!m_haveGood) return tr("Follow theme");
    Appearance noOverride = m_app;
    noOverride.wallpaper.remove(m_good.id);
    const ResolvedWallpaper rw = resolveWallpaper(noOverride, m_good, m_wallpapers);
    if (!rw.file.isEmpty()) return m_good.name;
    if (const WallpaperEntry *e = m_wallpapers.find(rw.id)) return e->title;
    return tr("Follow theme");
}

const WallpaperEntry *ThemeManager::shownWallpaper() const {
    if (!m_haveGood) return nullptr;
    const ResolvedWallpaper rw = resolveWallpaper(m_app, m_good, m_wallpapers);
    return rw.file.isEmpty() ? m_wallpapers.find(rw.id) : nullptr;
}

bool ThemeManager::wallpaperNamed() const {
    const WallpaperEntry *e = shownWallpaper();
    return !e || e->plainOf.isEmpty();
}

bool ThemeManager::wallpaperNameChoice() const {
    const WallpaperEntry *e = shownWallpaper();
    return e && (m_wallpapers.hasId(e->plainOf) || m_wallpapers.plainFor(e->id));
}

bool ThemeManager::setWallpaperNamed(bool named) {
    if (!wallpaperNameChoice()) return false;
    if (named == wallpaperNamed()) return true;
    const WallpaperEntry *e = shownWallpaper();
    return setWallpaper(named ? e->plainOf : m_wallpapers.plainFor(e->id)->id);
}

QVariantList ThemeManager::wallpapers() const {
    return pictureList(wallpaperChoice(), wallpaperNamed(), m_variant);
}

bool ThemeManager::setWallpaper(const QString &choice) {
    const QString tid = m_shownId.isEmpty() ? m_app.theme : m_shownId;
    if (choice != QLatin1String("theme") && !m_wallpapers.hasId(choice)) return false;
    m_writeError.clear();
    if (choice == QLatin1String("theme")) m_app.wallpaper.remove(tid);
    else m_app.wallpaper.insert(tid, choice);
    showCurrent(false);
    return saveChoice(tr("Could not save the wallpaper: %1"));
}

bool ThemeManager::setTheme(const QString &id) { return choose(id, m_app.mode); }
bool ThemeManager::setMode(const QString &mode) { return choose(m_shownId.isEmpty() ? m_app.theme : m_shownId, mode); }

// A choice inside the showing theme: applied live and saved. "" or an unknown key/choice is refused with `error`.
bool ThemeManager::setOption(const QString &themeId, const QString &key, const QString &choice, QString *error) {
    const ThemeDef *d = m_cat.find(themeId);
    const ThemeOption *opt = nullptr;
    if (d) for (const ThemeOption &o : d->options) if (o.key == key) opt = &o;
    if (!opt || !opt->find(choice)) {
        if (error) *error = !d ? tr("no theme called '%1'").arg(themeId) : !opt ? tr("%1 has no option '%2'").arg(d->name, key) : tr("'%1' is not a choice of %2").arg(choice, opt->label);
        return false;
    }
    m_app.options[themeId].insert(key, choice);
    if (themeId == m_app.theme) showCurrent(false);
    if (m_o.role == Role::Session) {
        QString e;
        if (!AppearanceFile::write(m_o.appearancePath, m_app, &e)) { if (error) *error = e; return false; }
        writeMirror();
        if (m_o.watch) rewatch();
    }
    emitAppearance();
    return true;
}

QVariantList ThemeManager::options() const {
    QVariantList out;
    // options come from the base theme (not the palette overlay)
    const ThemeDef *d = m_cat.find(m_app.theme);
    if (!d) return out;
    const QMap<QString, QString> chosen = m_app.options.value(d->id);
    for (const ThemeOption &o : d->options) {
        QVariantMap m;
        m.insert(QStringLiteral("key"), o.key);
        m.insert(QStringLiteral("label"), o.label);
        const QString cur = o.find(chosen.value(o.key)) ? chosen.value(o.key) : o.defaultChoice;
        m.insert(QStringLiteral("current"), cur);
        QVariantList cs;
        for (const ThemeChoice &c : o.choices) {
            QVariantMap cm;
            cm.insert(QStringLiteral("id"), c.id);
            cm.insert(QStringLiteral("label"), c.label);
            cm.insert(QStringLiteral("available"), c.available);
            cm.insert(QStringLiteral("note"), c.note);
            cm.insert(QStringLiteral("current"), c.id == cur);
            cs << cm;
        }
        m.insert(QStringLiteral("choices"), cs);
        out << m;
    }
    return out;
}

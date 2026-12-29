// SPDX-License-Identifier: AGPL-3.0-or-later
// ThemeManager: the lock screen picture (the desktop's, or the person's own) and the saving of a picture choice.
#include <QUrl>

#include "thememanager.h"

bool ThemeManager::saveChoice(const QString &failed) {
    if (m_o.role == Role::Session) {
        if (!AppearanceFile::write(m_o.appearancePath, m_app, &m_writeError)) {
            emit announce(failed.arg(m_writeError));
            return false;
        }
        writeMirror();
        if (m_o.watch) rewatch();
    }
    emitAppearance();
    return true;
}

QVariantList ThemeManager::pictureList(const QString &current, bool named, const QString &variant) const {
    QVariantList out;
    for (const WallpaperEntry &e : m_wallpapers.entries()) {
        if (m_wallpapers.hasId(e.plainOf)) continue;   // shown as a version of its picture
        const WallpaperEntry *plain = m_wallpapers.plainFor(e.id);
        const QString id = plain && !named ? plain->id : e.id;
        QVariantMap m;
        m.insert(QStringLiteral("id"), id);
        m.insert(QStringLiteral("picture"), e.id);
        m.insert(QStringLiteral("title"), e.title);
        const QString file = m_wallpapers.previewFile(id, variant);
        m.insert(QStringLiteral("preview"), file.isEmpty() ? QString() : QUrl::fromLocalFile(file).toString());
        m.insert(QStringLiteral("current"), current == id);
        out << m;
    }
    return out;
}

// The lock screen's clock stands where the taOS name is, so it takes the desktop picture without the name.
QString ThemeManager::desktopPictureForLock() const {
    if (!m_haveGood) return {};
    // The sign-in screen does not have a person's own themes: their pick is still found under their theme's name.
    QString id = m_o.role == Role::Greeter ? m_app.wallpaper.value(m_app.theme) : QString();
    if (!m_wallpapers.hasId(id)) id = resolveWallpaper(m_app, m_good, m_wallpapers).id;
    const WallpaperEntry *plain = m_wallpapers.plainFor(id);
    return plain ? plain->id : id;
}

bool ThemeManager::lockWallpaperMissing() const {
    return lockWallpaperOwn() && ownLockWallpaper(m_app, m_wallpapers).isEmpty();
}

QString ThemeManager::lockWallpaperId() const {
    const QString own = ownLockWallpaper(m_app, m_wallpapers);
    return own.isEmpty() ? desktopPictureForLock() : own;
}

QString ThemeManager::signInWallpaperId() const { return m_personShown ? lockWallpaperId() : QString(); }

QVariantList ThemeManager::lockWallpapers() const {
    return pictureList(m_app.lockWallpaper, lockWallpaperNamed(), QStringLiteral("dark"));
}

bool ThemeManager::lockWallpaperNamed() const {
    const WallpaperEntry *e = m_wallpapers.find(lockWallpaperId());
    return e && e->plainOf.isEmpty() && m_wallpapers.plainFor(e->id);
}

bool ThemeManager::lockWallpaperNameChoice() const {
    const WallpaperEntry *e = m_wallpapers.find(lockWallpaperId());
    return e && (m_wallpapers.hasId(e->plainOf) || m_wallpapers.plainFor(e->id));
}

bool ThemeManager::setLockWallpaperOwn(bool own) {
    if (own == lockWallpaperOwn()) return true;
    QString id;
    if (own) {
        // It starts as what the lock screen shows now (a theme's own file has no id: the default picture then).
        id = lockWallpaperId();
        if (id.isEmpty()) {
            const WallpaperEntry *plain = m_wallpapers.plainFor(m_wallpapers.defaultId());
            id = plain ? plain->id : m_wallpapers.defaultId();
        }
        if (id.isEmpty()) return false;
    }
    m_writeError.clear();
    m_app.lockWallpaper = id;
    return saveChoice(tr("Could not save the lock screen picture: %1"));
}

bool ThemeManager::setLockWallpaper(const QString &id) {
    Appearance next = m_app;
    next.lockWallpaper = id;
    if (ownLockWallpaper(next, m_wallpapers).isEmpty()) return false;
    m_writeError.clear();
    m_app = next;
    return saveChoice(tr("Could not save the lock screen picture: %1"));
}

bool ThemeManager::setLockWallpaperNamed(bool named) {
    if (!lockWallpaperOwn() || !lockWallpaperNameChoice()) return false;
    if (named == lockWallpaperNamed()) return true;
    const WallpaperEntry *e = m_wallpapers.find(lockWallpaperId());
    return setLockWallpaper(named ? e->plainOf : m_wallpapers.plainFor(e->id)->id);
}

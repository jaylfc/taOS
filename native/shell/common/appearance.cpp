// SPDX-License-Identifier: AGPL-3.0-or-later
#include "appearance.h"

#include <QRegularExpression>

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#include "themedef.h"

namespace AppearanceFile {

QString userPath() {
    const QString e = qEnvironmentVariable("TAOS_APPEARANCE");
    if (!e.isEmpty()) return e;
    const QString xdg = qEnvironmentVariable("XDG_CONFIG_HOME");
    return (xdg.isEmpty() ? QDir::homePath() + QStringLiteral("/.config") : xdg) + QStringLiteral("/taos/appearance.json");
}

QString systemPath() {
    const QString e = qEnvironmentVariable("TAOS_SYSTEM_APPEARANCE");
    return e.isEmpty() ? QStringLiteral("/etc/taos/appearance.json") : e;
}

QString mirrorDir() {
    const QString e = qEnvironmentVariable("TAOS_APPEARANCE_MIRROR_DIR");
    return e.isEmpty() ? QStringLiteral("/var/lib/taos/appearance") : e;
}

bool validMode(const QString &m) {
    return m == QLatin1String("dark") || m == QLatin1String("light") || m == QLatin1String("auto");
}

static bool parse(const QByteArray &data, const QString &path, Appearance *out, QString *error) {
    QJsonParseError pe;
    const QJsonDocument d = QJsonDocument::fromJson(data, &pe);
    if (pe.error != QJsonParseError::NoError || !d.isObject()) {
        if (error) *error = QStringLiteral("%1 is not a JSON object").arg(path);
        return false;
    }
    QString theme = d.object().value(QStringLiteral("theme")).toString();
    const QString mode = d.object().value(QStringLiteral("mode")).toString();
    QString palette = d.object().value(QStringLiteral("palette")).toString();
    // Old files stored a colour set as the theme id.
    const QString legacyTheme = isLegacyPaletteId(theme) ? theme : QString();
    if (!legacyTheme.isEmpty()) {
        if (palette.isEmpty()) palette = legacyTheme;
        theme = QStringLiteral("graphite");
    }
    if (validThemeId(theme)) out->theme = theme;
    if (validThemeId(palette)) out->palette = palette;
    if (validMode(mode)) out->mode = mode;
    const QString side = d.object().value(QStringLiteral("windowButtons")).toString();
    if (validButtonSide(side)) out->windowButtons = side;
    static const QRegularExpression idRe(QStringLiteral("^[a-z][a-zA-Z0-9]{0,23}$"));
    const QJsonObject opts = d.object().value(QStringLiteral("options")).toObject();
    for (auto t = opts.begin(); t != opts.end(); ++t) {
        if (!validThemeId(t.key())) continue;
        // What showed with the old colour set stays: its choices win over those made earlier for graphite.
        if (!legacyTheme.isEmpty() && t.key() == QLatin1String("graphite") && opts.contains(legacyTheme)) continue;
        const QString key = t.key() == legacyTheme ? QStringLiteral("graphite") : t.key();
        const QJsonObject m = t.value().toObject();
        for (auto k = m.begin(); k != m.end(); ++k)
            if (idRe.match(k.key()).hasMatch() && idRe.match(k.value().toString()).hasMatch())
                out->options[key].insert(k.key(), k.value().toString());
    }
    const QJsonObject wps = d.object().value(QStringLiteral("wallpaper")).toObject();
    for (auto t = wps.begin(); t != wps.end(); ++t) {
        const QString wid = t.value().toString();
        if (validThemeId(t.key()) && validThemeId(wid)) {
            if (!legacyTheme.isEmpty() && t.key() == QLatin1String("graphite") && wps.contains(legacyTheme)) continue;
            out->wallpaper.insert(t.key() == legacyTheme ? QStringLiteral("graphite") : t.key(), wid);
        }
    }
    const QString lock = d.object().value(QStringLiteral("lockWallpaper")).toString();
    if (validThemeId(lock)) out->lockWallpaper = lock;   // an id, never a path
    return true;
}

static constexpr qint64 kMaxBytes = 64 * 1024;

bool read(const QString &path, Appearance *out, QString *error) {
    *out = Appearance();
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) {
        if (error) *error = QStringLiteral("cannot read %1").arg(path);
        return false;
    }
    return parse(f.read(kMaxBytes), path, out, error);
}

bool readPublic(const QString &path, int owner, Appearance *out) {
    *out = Appearance();
    const int fd = ::open(QFile::encodeName(path).constData(), O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
    if (fd < 0) return false;
    struct stat st;
    QFile f;
    if (::fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) || int(st.st_uid) != owner
        || !f.open(fd, QIODevice::ReadOnly, QFileDevice::AutoCloseHandle)) {
        ::close(fd);
        return false;
    }
    return parse(f.read(kMaxBytes), path, out, nullptr);
}

bool write(const QString &path, const Appearance &a, QString *error, bool worldReadable) {
    if (!QDir().mkpath(QFileInfo(path).absolutePath())) {
        if (error) *error = QStringLiteral("cannot create the folder for %1").arg(path);
        return false;
    }
    QSaveFile f(path);
    f.setDirectWriteFallback(false);
    if (!f.open(QIODevice::WriteOnly)) {
        if (error) *error = QStringLiteral("cannot write %1").arg(path);
        return false;
    }
    QJsonObject o;
    o.insert(QStringLiteral("theme"), a.theme);
    if (validThemeId(a.palette)) o.insert(QStringLiteral("palette"), a.palette);
    o.insert(QStringLiteral("mode"), a.mode);
    if (validButtonSide(a.windowButtons)) o.insert(QStringLiteral("windowButtons"), a.windowButtons);
    QJsonObject opts;
    for (auto t = a.options.cbegin(); t != a.options.cend(); ++t) {
        QJsonObject m;
        for (auto k = t.value().cbegin(); k != t.value().cend(); ++k) m.insert(k.key(), k.value());
        if (!m.isEmpty()) opts.insert(t.key(), m);
    }
    if (!opts.isEmpty()) o.insert(QStringLiteral("options"), opts);
    QJsonObject wps;
    for (auto t = a.wallpaper.cbegin(); t != a.wallpaper.cend(); ++t) {
        if (validThemeId(t.key()) && validThemeId(t.value())) wps.insert(t.key(), t.value());
    }
    if (!wps.isEmpty()) o.insert(QStringLiteral("wallpaper"), wps);
    if (validThemeId(a.lockWallpaper)) o.insert(QStringLiteral("lockWallpaper"), a.lockWallpaper);
    f.write(QJsonDocument(o).toJson(QJsonDocument::Indented));
    if (!f.commit()) {
        if (error) *error = QStringLiteral("cannot save %1").arg(path);
        return false;
    }
    if (worldReadable)
        QFile::setPermissions(path, QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ReadGroup | QFileDevice::ReadOther);
    return true;
}

QString resolveVariant(const QString &mode, const QDateTime &now) {
    if (mode == QLatin1String("light")) return QStringLiteral("light");
    if (mode == QLatin1String("auto")) {
        const int h = now.time().hour();
        return (h >= kAutoLightFromHour && h < kAutoLightToHour) ? QStringLiteral("light") : QStringLiteral("dark");
    }
    return QStringLiteral("dark");
}

QDateTime nextVariantChange(const QString &mode, const QDateTime &now) {
    if (mode != QLatin1String("auto") || !now.isValid()) return {};
    const QDate today = now.date();
    const QDateTime morning(today, QTime(kAutoLightFromHour, 0, 0), now.timeZone());
    if (now < morning) return morning;
    const QDateTime evening(today, QTime(kAutoLightToHour, 0, 0), now.timeZone());
    if (now < evening) return evening;
    return QDateTime(today.addDays(1), QTime(kAutoLightFromHour, 0, 0), now.timeZone());
}

}  // namespace AppearanceFile

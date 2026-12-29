// SPDX-License-Identifier: AGPL-3.0-or-later
#include "wallpaperindex.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <cmath>

#include "appearance.h"
#include "themedef.h"

QString WallpaperCatalog::defaultDir() {
    QString e = qEnvironmentVariable("TAOS_WALLPAPER_DIR");
    if (e.isEmpty()) e = qEnvironmentVariable("TAOS_WALLPAPERS_DIR");
    return e.isEmpty() ? QStringLiteral("/usr/share/taos/wallpapers") : e;
}

bool WallpaperCatalog::load(const QString &dir) {
    m_dir = dir;
    m_defaultId.clear();
    m_entries.clear();
    QFile f(QDir(dir).filePath(QStringLiteral("index.json")));
    if (!f.open(QIODevice::ReadOnly)) return false;
    QJsonParseError pe;
    const QJsonDocument doc = QJsonDocument::fromJson(f.read(256 * 1024), &pe);
    if (pe.error != QJsonParseError::NoError || !doc.isObject()) return false;
    const QJsonObject root = doc.object();
    m_defaultId = root.value(QStringLiteral("default")).toString();
    for (const QJsonValue &v : root.value(QStringLiteral("wallpapers")).toArray()) {
        const QJsonObject o = v.toObject();
        WallpaperEntry e;
        e.id = o.value(QStringLiteral("id")).toString();
        e.title = o.value(QStringLiteral("title")).toString();
        e.plainOf = o.value(QStringLiteral("plainOf")).toString();
        e.isDefault = o.value(QStringLiteral("default")).toBool(false);
        if (e.id.isEmpty()) continue;
        if (e.title.isEmpty()) e.title = e.id;
        for (const QJsonValue &vv : o.value(QStringLiteral("variants")).toArray()) {
            const QString vs = vv.toString();
            if (!vs.isEmpty()) e.variants << vs;
        }
        const QJsonObject filesObj = o.value(QStringLiteral("files")).toObject();
        for (auto vit = filesObj.begin(); vit != filesObj.end(); ++vit) {
            const QJsonObject szObj = vit.value().toObject();
            QMap<QString, QString> bySize;
            for (auto sit = szObj.begin(); sit != szObj.end(); ++sit) {
                const QString rel = sit.value().toString();
                if (!rel.isEmpty()) bySize.insert(sit.key(), rel);
            }
            if (!bySize.isEmpty()) e.files.insert(vit.key(), bySize);
        }
        if (e.isDefault && m_defaultId.isEmpty()) m_defaultId = e.id;
        m_entries << e;
    }
    if (m_defaultId.isEmpty() && !m_entries.isEmpty()) m_defaultId = m_entries.first().id;
    return !m_entries.isEmpty();
}

const WallpaperEntry *WallpaperCatalog::find(const QString &id) const {
    for (const WallpaperEntry &e : m_entries) {
        if (e.id == id) return &e;
    }
    return nullptr;
}

const WallpaperEntry *WallpaperCatalog::plainFor(const QString &id) const {
    for (const WallpaperEntry &e : m_entries) {
        if (!id.isEmpty() && e.plainOf == id) return &e;
    }
    return nullptr;
}

static bool parseSize(const QString &s, int *w, int *h) {
    const int x = s.indexOf(QLatin1Char('x'));
    if (x <= 0) return false;
    bool ok1 = false, ok2 = false;
    const int pw = s.left(x).toInt(&ok1);
    const int ph = s.mid(x + 1).toInt(&ok2);
    if (!ok1 || !ok2 || pw <= 0 || ph <= 0) return false;
    *w = pw;
    *h = ph;
    return true;
}

QString WallpaperCatalog::fileFor(const QString &id, const QString &variant, const QSize &targetSize) const {
    const WallpaperEntry *e = find(id);
    if (!e) return {};
    const QMap<QString, QString> bySize = e->files.contains(variant)
        ? e->files.value(variant)
        : (e->files.contains(QStringLiteral("dark")) ? e->files.value(QStringLiteral("dark")) : QMap<QString, QString>{});
    if (bySize.isEmpty()) return {};

    const int tw = targetSize.width() > 0 ? targetSize.width() : 3840;
    const int th = targetSize.height() > 0 ? targetSize.height() : 2160;
    const QString exactKey = QStringLiteral("%1x%2").arg(tw).arg(th);
    if (bySize.contains(exactKey)) {
        const QString p = QDir(m_dir).filePath(bySize.value(exactKey));
        if (QFileInfo::exists(p)) return p;
    }

    const bool wantPortrait = th > tw;
    const double wantAspect = double(tw) / double(th);
    QString bestRel;
    bool bestSameOrient = false;
    double bestAspectDiff = 1e9;
    bool bestBigEnough = false;
    qint64 bestArea = 0;

    for (auto it = bySize.cbegin(); it != bySize.cend(); ++it) {
        int cw = 0, ch = 0;
        if (!parseSize(it.key(), &cw, &ch)) continue;
        const bool sameOrient = (ch > cw) == wantPortrait;
        const double aspectDiff = std::fabs((double(cw) / double(ch)) - wantAspect);
        const bool bigEnough = cw >= tw && ch >= th;
        const qint64 area = qint64(cw) * qint64(ch);
        bool better = bestRel.isEmpty();
        if (!better && sameOrient != bestSameOrient) better = sameOrient;
        else if (!better && std::fabs(aspectDiff - bestAspectDiff) > 1e-4) better = aspectDiff < bestAspectDiff;
        else if (!better && bigEnough != bestBigEnough) better = bigEnough;
        else if (!better) better = bigEnough ? (area < bestArea) : (area > bestArea);
        if (better) {
            bestRel = it.value();
            bestSameOrient = sameOrient;
            bestAspectDiff = aspectDiff;
            bestBigEnough = bigEnough;
            bestArea = area;
        }
    }
    return bestRel.isEmpty() ? QString() : QDir(m_dir).filePath(bestRel);
}

QString WallpaperCatalog::previewFile(const QString &id, const QString &variant) const {
    return fileFor(id, variant, QSize(1920, 1080));
}

QString ownLockWallpaper(const Appearance &a, const WallpaperCatalog &catalog) {
    // The lock screen's text is light, so it always shows the dark version.
    const QFileInfo file(catalog.fileFor(a.lockWallpaper, QStringLiteral("dark")));
    return file.isFile() && file.isReadable() ? a.lockWallpaper : QString();
}

ResolvedWallpaper resolveWallpaper(const Appearance &a, const ThemeDef &theme, const WallpaperCatalog &catalog) {
    ResolvedWallpaper res;
    QStringList warnings;

    // 1. Person's stored pick for this theme.
    const QString pick = a.wallpaper.value(theme.id);
    if (!pick.isEmpty()) {
        if (catalog.hasId(pick)) {
            res.id = pick;
            return res;
        }
        warnings << QStringLiteral("taos-theme: wallpaper '%1' for theme '%2' is not installed; falling through").arg(pick, theme.id);
    }

    // 2. Theme's own skin.wallpaper file, or skin.wallpaperId.
    if (!theme.skin.wallpaper.isEmpty() && !theme.builtin && !theme.source.startsWith(QLatin1Char(':'))) {
        res.file = QFileInfo(theme.source).absolutePath() + QLatin1Char('/') + theme.skin.wallpaper;
        res.warning = warnings.join(QLatin1Char('\n'));
        return res;
    }
    if (!theme.skin.wallpaperId.isEmpty()) {
        if (catalog.hasId(theme.skin.wallpaperId)) {
            res.id = theme.skin.wallpaperId;
            res.warning = warnings.join(QLatin1Char('\n'));
            return res;
        }
        warnings << QStringLiteral("taos-theme: theme '%1' asks for wallpaper '%2' which is not installed; falling through")
                        .arg(theme.id, theme.skin.wallpaperId);
    }

    // 3. Index default.
    res.id = catalog.defaultId();
    res.warning = warnings.join(QLatin1Char('\n'));
    return res;
}

// SPDX-License-Identifier: AGPL-3.0-or-later
#include "soundstore.h"

#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QSaveFile>
#include <QSettings>
#include <QStandardPaths>

#include "wavfile.h"

namespace SoundEvents {
const QVector<SoundEventDef> &all() {
    static const QVector<SoundEventDef> v = {
        {"volume", "audio-volume-change", "Volume change"},
        {"notification", "message-new-instant", "Notification"},
        {"error", "dialog-error", "Error"},
        {"screenshot", "screen-capture", "Screenshot"},
        {"deviceAdded", "device-added", "Device connected"},
        {"deviceRemoved", "device-removed", "Device removed"},
        {"trash", "trash-empty", "Empty Trash"},
        {"login", "service-login", "Sign in"},
    };
    return v;
}
const SoundEventDef *find(const QString &id) {
    for (const SoundEventDef &d : all()) if (id == QLatin1String(d.id)) return &d;
    return nullptr;
}
}  // namespace SoundEvents

// ---- settings --------------------------------------------------------------------------

QString SoundSettings::defaultPath() {
    const QString cfg = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation);
    return cfg + QStringLiteral("/taos/sounds.json");
}

SoundSettings::SoundSettings(const QString &path, QObject *parent) : QObject(parent), m_path(path.isEmpty() ? defaultPath() : path) {
    reload();
    connect(&m_watch, &QFileSystemWatcher::fileChanged, this, [this] {
        reload();
        if (!m_watch.files().contains(m_path) && QFileInfo::exists(m_path)) m_watch.addPath(m_path);  // an atomic save replaces the file
    });
    connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] {
        reload();
        if (!m_watch.files().contains(m_path) && QFileInfo::exists(m_path)) m_watch.addPath(m_path);
    });
    QDir().mkpath(QFileInfo(m_path).absolutePath());  // so a change made by another process (the CLI) can be seen
    m_watch.addPath(QFileInfo(m_path).absolutePath());
    if (QFileInfo::exists(m_path)) m_watch.addPath(m_path);
}

bool SoundSettings::validKey(const QString &k) {
    static const QStringList plain = {"theme", "alert", "alertVolume", "volumeFeedback", "allowOnLock", "respectDnd"};
    if (plain.contains(k)) return true;
    return k.startsWith(QLatin1String("event.")) && SoundEvents::find(k.mid(6));
}

QString SoundSettings::text(const QString &k, const QString &fb) const {
    const QJsonValue v = m_obj.value(k);
    return v.isString() && !v.toString().isEmpty() ? v.toString() : fb;
}
int SoundSettings::number(const QString &k, int fb) const {
    const QJsonValue v = m_obj.value(k);
    return v.isDouble() ? std::max(0, std::min(100, v.toInt())) : fb;
}
bool SoundSettings::flag(const QString &k, bool fb) const {
    const QJsonValue v = m_obj.value(k);
    return v.isBool() ? v.toBool() : fb;
}

QString SoundSettings::set(const QString &key, const QString &value) {
    if (!validKey(key)) return QStringLiteral("unknown setting \"%1\"").arg(key);
    QJsonValue v;
    if (key == QLatin1String("alertVolume")) {
        bool ok = false;
        const int n = value.toInt(&ok);
        if (!ok || n < 0 || n > 100) return QStringLiteral("alert volume is a number from 0 to 100");
        v = n;
    } else if (key == QLatin1String("theme") || key == QLatin1String("alert")) {
        if (value.isEmpty() || value.contains('/') || value.contains(QLatin1String(".."))) return QStringLiteral("not a valid name");
        v = value;
    } else {
        const QString l = value.toLower();
        if (l == QLatin1String("on") || l == QLatin1String("true") || l == QLatin1String("1") || l == QLatin1String("yes")) v = true;
        else if (l == QLatin1String("off") || l == QLatin1String("false") || l == QLatin1String("0") || l == QLatin1String("no")) v = false;
        else return QStringLiteral("use on or off");
    }
    const QJsonObject before = m_obj;
    m_obj.insert(key, v);
    const QString err = save();
    if (!err.isEmpty()) m_obj = before;
    return err;
}

QString SoundSettings::unset(const QString &key) {
    if (!validKey(key)) return QStringLiteral("unknown setting \"%1\"").arg(key);
    const QJsonObject before = m_obj;
    m_obj.remove(key);
    const QString err = save();
    if (!err.isEmpty()) m_obj = before;
    return err;
}

QString SoundSettings::reset() {
    const QJsonObject before = m_obj;
    m_obj = QJsonObject();
    const QString err = save();
    if (!err.isEmpty()) m_obj = before;
    return err;
}

QString SoundSettings::reload() {
    QFile f(m_path);
    QJsonObject o;
    if (f.exists()) {
        if (!f.open(QIODevice::ReadOnly)) return f.errorString();
        QJsonParseError pe;
        const QJsonDocument d = QJsonDocument::fromJson(f.readAll(), &pe);
        if (pe.error != QJsonParseError::NoError || !d.isObject()) return QStringLiteral("sounds.json is damaged: %1").arg(pe.errorString());
        o = d.object();
    }
    // Only keys this version knows are used; the rest stay in the file untouched.
    if (o != m_obj) { m_obj = o; emit changed(); }
    return {};
}

QString SoundSettings::save() {
    QDir().mkpath(QFileInfo(m_path).absolutePath());
    QSaveFile f(m_path);
    if (!f.open(QIODevice::WriteOnly)) return QStringLiteral("could not save: %1").arg(f.errorString());
    f.write(QJsonDocument(m_obj).toJson(QJsonDocument::Indented));
    if (!f.commit()) return QStringLiteral("could not save: %1").arg(f.errorString());
    emit changed();
    return {};
}

// ---- catalog ---------------------------------------------------------------------------

static QStringList realRoots() {
    QStringList r;
    const QByteArray env = qgetenv("TAOS_SOUNDS_ROOT");
    if (!env.isEmpty()) r << QString::fromLocal8Bit(env);
    r << QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    r << QDir(QCoreApplication::applicationDirPath()).absoluteFilePath(QStringLiteral("../share"));
    for (const QString &d : QStandardPaths::standardLocations(QStandardPaths::GenericDataLocation)) r << d;
    r << QStringLiteral("/usr/share") << QStringLiteral("/usr/local/share");
    r.removeDuplicates();
    return r;
}

SoundCatalog::SoundCatalog(const QStringList &roots, const QString &dataHome, const QString &cacheHome)
    : m_roots(roots.isEmpty() ? realRoots() : roots),
      m_dataHome(dataHome.isEmpty() ? QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) : dataHome),
      m_cacheHome(cacheHome.isEmpty() ? QStandardPaths::writableLocation(QStandardPaths::GenericCacheLocation) : cacheHome) {}

static bool readTheme(const QString &dir, const QString &id, SoundTheme *t) {
    const QString f = dir + QStringLiteral("/index.theme");
    if (!QFileInfo::exists(f)) return false;
    QSettings s(f, QSettings::IniFormat);
    s.beginGroup(QStringLiteral("Sound Theme"));
    t->id = id;
    t->dir = dir;
    t->name = s.value(QStringLiteral("Name"), id).toString();
    t->comment = s.value(QStringLiteral("Comment")).toString();
    t->defaultAlert = s.value(QStringLiteral("X-Taos-DefaultAlert")).toString();
    t->inherits = s.value(QStringLiteral("Inherits")).toStringList();
    return true;
}

QList<SoundTheme> SoundCatalog::themes() const {
    QList<SoundTheme> out;
    QStringList seen;
    for (const QString &root : m_roots) {
        const QDir d(root + QStringLiteral("/sounds"));
        for (const QString &id : d.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name)) {
            if (id == QLatin1String("sf2") || id == QLatin1String("sf3") || seen.contains(id)) continue;
            SoundTheme t;
            if (readTheme(d.filePath(id), id, &t)) { out << t; seen << id; }
        }
    }
    // taOS first, then the rest by name.
    std::sort(out.begin(), out.end(), [](const SoundTheme &a, const SoundTheme &b) {
        if ((a.id == QLatin1String("taos")) != (b.id == QLatin1String("taos"))) return a.id == QLatin1String("taos");
        return a.name.toLower() < b.name.toLower();
    });
    return out;
}

bool SoundCatalog::theme(const QString &id, SoundTheme *out) const {
    if (id.isEmpty() || id.contains('/') || id.contains(QLatin1String(".."))) return false;
    for (const QString &root : m_roots)
        if (readTheme(root + QStringLiteral("/sounds/") + id, id, out)) return true;
    return false;
}

static QString probeFile(const QString &themeDir, const QString &fd) {
    const QSettings s(themeDir + QStringLiteral("/index.theme"), QSettings::IniFormat);
    QStringList dirs = s.value(QStringLiteral("Sound Theme/Directories")).toStringList();
    if (dirs.isEmpty()) dirs << QStringLiteral("stereo");
    for (const QString &sub : dirs) {
        if (sub.contains(QLatin1String(".."))) continue;
        for (const char *ext : {".wav", ".oga", ".ogg"}) {
            const QString p = themeDir + '/' + sub + '/' + fd + QLatin1String(ext);
            if (QFileInfo(p).isFile()) return p;
        }
    }
    return {};
}

QString SoundCatalog::findEvent(const QString &themeId, const QString &fd) const {
    QStringList queue{themeId}, seen;
    while (!queue.isEmpty() && seen.size() < 8) {
        const QString id = queue.takeFirst();
        if (seen.contains(id)) continue;
        seen << id;
        SoundTheme t;
        if (!theme(id, &t)) continue;
        const QString p = probeFile(t.dir, fd);
        if (!p.isEmpty()) return p;
        queue << t.inherits;
    }
    return {};
}

QString SoundCatalog::importedDir() const { return m_dataHome + QStringLiteral("/taos/sounds/imported"); }

QList<AlertInfo> SoundCatalog::alerts(const QString &themeId) const {
    QList<AlertInfo> out;
    auto scan = [&](const QString &dir, const QString &kind) {
        for (const QFileInfo &fi : QDir(dir).entryInfoList({QStringLiteral("*.wav")}, QDir::Files, QDir::Name)) {
            AlertInfo a;
            a.id = fi.completeBaseName();
            a.path = fi.absoluteFilePath();
            a.kind = kind;
            QString n = a.id;
            n.replace('-', ' ').replace('_', ' ');
            a.name = n.left(1).toUpper() + n.mid(1);
            out << a;
        }
    };
    SoundTheme t;
    if (theme(QStringLiteral("taos"), &t)) scan(t.dir + QStringLiteral("/alerts"), QStringLiteral("builtin"));
    if (themeId != QLatin1String("taos") && theme(themeId, &t)) scan(t.dir + QStringLiteral("/alerts"), QStringLiteral("theme"));
    scan(importedDir(), QStringLiteral("imported"));
    return out;
}

QString SoundCatalog::alertPath(const QString &themeId, const QString &alertId) const {
    for (const AlertInfo &a : alerts(themeId)) if (a.id == alertId) return a.path;
    return {};
}

bool SoundCatalog::load(const QString &path, QVector<qint16> *pcm, QString *error) const {
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) { if (error) *error = f.errorString(); return false; }
    if (f.size() > 8 * 1024 * 1024) { if (error) *error = QStringLiteral("sound file too large"); return false; }
    if (path.endsWith(QLatin1String(".wav"), Qt::CaseInsensitive)) return Wav::parse(f.readAll(), pcm, error);
    // Another format (Ogg in Debian's theme): decode once in the sandbox, keep the result.
    f.close();
    const QFileInfo fi(path);
    const QString key = QString::fromLatin1(QCryptographicHash::hash((path + QString::number(fi.size()) + QString::number(fi.lastModified().toSecsSinceEpoch())).toUtf8(),
                                                                       QCryptographicHash::Sha1).toHex());
    const QString cached = m_cacheHome + QStringLiteral("/taos/sounds/") + key + QStringLiteral(".wav");
    QFile c(cached);
    if (c.open(QIODevice::ReadOnly)) return Wav::parse(c.readAll(), pcm, error);
    if (!SoundDecode::decode(path, pcm, 10000, error)) return false;
    Wav::limitPeak(pcm);
    QDir().mkpath(QFileInfo(cached).absolutePath());
    QSaveFile o(cached);
    if (o.open(QIODevice::WriteOnly)) { o.write(Wav::write(*pcm)); o.commit(); }
    return true;
}

QString SoundCatalog::import(const QString &src, QString *error) const {
    auto fail = [&](const QString &m) { if (error) *error = m; return QString(); };
    const QFileInfo fi(src);
    if (!fi.isFile()) return fail(QStringLiteral("that file does not exist"));
    if (fi.size() > kMaxImportBytes) return fail(QStringLiteral("that file is bigger than 5 MB"));
    QVector<qint16> pcm;
    QString err;
    if (!SoundDecode::decode(src, &pcm, kMaxImportMs, &err)) return fail(err);
    const int ms = Wav::durationMs(pcm);
    if (ms > kMaxImportMs) return fail(QStringLiteral("that sound is longer than 5 seconds"));
    if (ms < kMinImportMs) return fail(QStringLiteral("that sound is too short to hear"));
    Wav::limitPeak(&pcm);
    QString id = fi.completeBaseName().toLower();
    id.replace(QRegularExpression(QStringLiteral("[^a-z0-9]+")), QStringLiteral("-"));
    id = id.left(40);
    while (id.startsWith('-')) id.remove(0, 1);
    while (id.endsWith('-')) id.chop(1);
    if (id.isEmpty()) id = QStringLiteral("sound");
    QDir().mkpath(importedDir());
    QString final = id;
    for (int n = 2; QFileInfo::exists(importedDir() + '/' + final + QStringLiteral(".wav")) || !alertPath(QStringLiteral("taos"), final).isEmpty(); ++n)
        final = id + '-' + QString::number(n);
    QSaveFile o(importedDir() + '/' + final + QStringLiteral(".wav"));
    if (!o.open(QIODevice::WriteOnly)) return fail(QStringLiteral("could not save the sound: %1").arg(o.errorString()));
    o.write(Wav::write(pcm));
    if (!o.commit()) return fail(QStringLiteral("could not save the sound: %1").arg(o.errorString()));
    return final;
}

QString SoundCatalog::removeImported(const QString &id) const {
    if (id.isEmpty() || id.contains('/') || id.contains(QLatin1String(".."))) return QStringLiteral("not a valid name");
    QFile f(importedDir() + '/' + id + QStringLiteral(".wav"));
    if (!f.exists()) return QStringLiteral("that is not an imported sound");
    return f.remove() ? QString() : f.errorString();
}

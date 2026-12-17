// SPDX-License-Identifier: AGPL-3.0-or-later
#include "iconsettings.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>

namespace {
const QStringList kSizes{QStringLiteral("small"), QStringLiteral("medium"), QStringLiteral("large")};
const QStringList kSorts{QStringLiteral("name"), QStringLiteral("kind"), QStringLiteral("date"), QStringLiteral("none")};
const QStringList kClicks{QStringLiteral("double"), QStringLiteral("single")};
const QStringList kStarts{QStringLiteral("top-right"), QStringLiteral("top-left")};
const QStringList kLabels{QStringLiteral("shadow"), QStringLiteral("plate")};

QString pick(const QJsonObject &o, const char *key, const QStringList &allowed, const QString &def) {
    const QString v = o.value(QLatin1String(key)).toString();
    return allowed.contains(v) ? v : def;
}
bool flag(const QJsonObject &o, const char *key, bool def) {
    const QJsonValue v = o.value(QLatin1String(key));
    return v.isBool() ? v.toBool() : def;
}
bool parseBool(const QString &v, bool *out) {
    const QString l = v.toLower();
    if (l == u"true" || l == u"on" || l == u"yes" || l == u"1") { *out = true; return true; }
    if (l == u"false" || l == u"off" || l == u"no" || l == u"0") { *out = false; return true; }
    return false;
}
}  // namespace

QString IconSettingsFile::path() {
    const QString env = qEnvironmentVariable("TAOS_DESKTOP_ICONS_CONFIG");
    if (!env.isEmpty()) return env;
    QString base = qEnvironmentVariable("XDG_CONFIG_HOME");
    if (base.isEmpty()) base = QDir::homePath() + QStringLiteral("/.config");
    return base + QStringLiteral("/taos/desktop-icons.json");
}

bool IconSettingsFile::read(const QString &path, IconSettings *out, QString *error) {
    *out = IconSettings();
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) { if (error) *error = f.errorString(); return false; }
    QJsonParseError pe{};
    const QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &pe);
    if (!doc.isObject()) { if (error) *error = pe.errorString(); return false; }
    const QJsonObject o = doc.object();
    out->enabled = flag(o, "enabled", true);
    out->show = flag(o, "show", true);
    out->iconSize = pick(o, "iconSize", kSizes, out->iconSize);
    out->sort = pick(o, "sort", kSorts, out->sort);
    out->keepArranged = flag(o, "keepArranged", false);
    out->click = pick(o, "click", kClicks, out->click);
    out->start = pick(o, "start", kStarts, out->start);
    out->labels = pick(o, "labels", kLabels, out->labels);
    out->showHome = flag(o, "showHome", true);
    out->showTrash = flag(o, "showTrash", true);
    const QJsonObject pos = o.value(QLatin1String("positions")).toObject();
    for (auto it = pos.begin(); it != pos.end(); ++it) {
        const QJsonObject items = it.value().toObject();
        QHash<QString, QPoint> cells;
        for (auto i = items.begin(); i != items.end(); ++i) {
            const QJsonArray a = i.value().toArray();
            if (a.size() != 2 || !a.at(0).isDouble() || !a.at(1).isDouble()) continue;
            const int c = a.at(0).toInt(-1), r = a.at(1).toInt(-1);
            if (c < 0 || r < 0 || c > 999 || r > 999) continue;
            cells.insert(i.key(), QPoint(c, r));
        }
        if (!cells.isEmpty()) out->positions.insert(it.key(), cells);
    }
    return true;
}

bool IconSettingsFile::write(const QString &path, const IconSettings &s, QString *error) {
    QJsonObject o{{QStringLiteral("enabled"), s.enabled}, {QStringLiteral("show"), s.show}, {QStringLiteral("iconSize"), s.iconSize}, {QStringLiteral("sort"), s.sort},
                  {QStringLiteral("keepArranged"), s.keepArranged}, {QStringLiteral("click"), s.click},
                  {QStringLiteral("start"), s.start}, {QStringLiteral("labels"), s.labels},
                  {QStringLiteral("showHome"), s.showHome}, {QStringLiteral("showTrash"), s.showTrash}};
    QJsonObject pos;
    for (auto it = s.positions.begin(); it != s.positions.end(); ++it) {
        QJsonObject items;
        for (auto i = it.value().begin(); i != it.value().end(); ++i) items.insert(i.key(), QJsonArray{i.value().x(), i.value().y()});
        pos.insert(it.key(), items);
    }
    o.insert(QStringLiteral("positions"), pos);
    if (!QDir().mkpath(QFileInfo(path).absolutePath())) { if (error) *error = QStringLiteral("cannot create the settings folder"); return false; }
    QSaveFile f(path);   // temp file beside the target, flushed and renamed over it on commit
    if (!f.open(QIODevice::WriteOnly)) { if (error) *error = f.errorString(); return false; }
    f.write(QJsonDocument(o).toJson(QJsonDocument::Indented));
    if (!f.commit()) { if (error) *error = f.errorString(); return false; }
    return true;
}

QStringList IconSettingsFile::keys() {
    return {QStringLiteral("enabled"), QStringLiteral("show"), QStringLiteral("iconSize"), QStringLiteral("sort"), QStringLiteral("keepArranged"),
            QStringLiteral("click"), QStringLiteral("start"), QStringLiteral("labels"), QStringLiteral("showHome"),
            QStringLiteral("showTrash")};
}

bool IconSettingsFile::setKey(IconSettings *s, const QString &key, const QString &value, QString *error) {
    auto choose = [&](const QStringList &allowed, QString *field) {
        if (!allowed.contains(value)) { if (error) *error = key + QStringLiteral(" must be one of: ") + allowed.join(u", "); return false; }
        *field = value;
        return true;
    };
    auto boolean = [&](bool *field) {
        if (!parseBool(value, field)) { if (error) *error = key + QStringLiteral(" must be true or false"); return false; }
        return true;
    };
    if (key == u"enabled") return boolean(&s->enabled);
    if (key == u"show") return boolean(&s->show);
    if (key == u"iconSize") return choose(kSizes, &s->iconSize);
    if (key == u"sort") return choose(kSorts, &s->sort);
    if (key == u"keepArranged") return boolean(&s->keepArranged);
    if (key == u"click") return choose(kClicks, &s->click);
    if (key == u"start") return choose(kStarts, &s->start);
    if (key == u"labels") return choose(kLabels, &s->labels);
    if (key == u"showHome") return boolean(&s->showHome);
    if (key == u"showTrash") return boolean(&s->showTrash);
    if (error) *error = QStringLiteral("unknown key '%1' (keys: %2)").arg(key, keys().join(u' '));
    return false;
}

QString IconSettingsFile::getKey(const IconSettings &s, const QString &key, bool *ok) {
    if (ok) *ok = true;
    auto b = [](bool v) { return v ? QStringLiteral("true") : QStringLiteral("false"); };
    if (key == u"enabled") return b(s.enabled);
    if (key == u"show") return b(s.show);
    if (key == u"iconSize") return s.iconSize;
    if (key == u"sort") return s.sort;
    if (key == u"keepArranged") return b(s.keepArranged);
    if (key == u"click") return s.click;
    if (key == u"start") return s.start;
    if (key == u"labels") return s.labels;
    if (key == u"showHome") return b(s.showHome);
    if (key == u"showTrash") return b(s.showTrash);
    if (ok) *ok = false;
    return QString();
}

LiveIconSettings::LiveIconSettings(const QString &path, bool watch, QObject *parent)
    : QObject(parent), m_path(path.isEmpty() ? IconSettingsFile::path() : path) {
    IconSettingsFile::read(m_path, &m_s);   // missing file: the defaults
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(100);
    connect(&m_debounce, &QTimer::timeout, this, &LiveIconSettings::reload);
    if (watch) {
        connect(&m_watch, &QFileSystemWatcher::fileChanged, this, [this] { m_debounce.start(); });
        connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] { m_debounce.start(); });
        rewatch();
    }
}

void LiveIconSettings::rewatch() {
    const QString dir = QFileInfo(m_path).absolutePath();
    QDir().mkpath(dir);
    if (!m_watch.directories().contains(dir)) m_watch.addPath(dir);
    if (QFileInfo::exists(m_path) && !m_watch.files().contains(m_path)) m_watch.addPath(m_path);
}

void LiveIconSettings::reload() {
    IconSettings s;
    IconSettingsFile::read(m_path, &s);
    rewatch();
    if (s == m_s) return;
    m_s = s;
    emit changed();
}

bool LiveIconSettings::update(const std::function<void(IconSettings *)> &change, QString *error) {
    IconSettings s;
    IconSettingsFile::read(m_path, &s);   // start from the file: another writer (the CLI) may have changed it
    change(&s);
    if (!IconSettingsFile::write(m_path, s, error)) return false;
    rewatch();
    if (s != m_s) { m_s = s; emit changed(); }
    return true;
}

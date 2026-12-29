// SPDX-License-Identifier: AGPL-3.0-or-later
#include "toastsettings.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QSaveFile>
#include <algorithm>

using namespace Qt::StringLiterals;

static const QStringList kPositions = {u"top-right"_s, u"top-left"_s, u"bottom-right"_s, u"bottom-left"_s};
static const QStringList kOutputs = {u"primary"_s, u"all"_s};
constexpr int kTimeoutMin = 2, kTimeoutMax = 60, kTimeoutDefault = 6;
constexpr int kMaxMin = 1, kMaxMax = 8, kMaxDefault = 4;

QString ToastSettings::defaultPath()
{
    const QString env = qEnvironmentVariable("TAOS_TOASTS_CONFIG");
    if (!env.isEmpty())
        return env;
    QString base = qEnvironmentVariable("XDG_CONFIG_HOME");
    if (base.isEmpty())
        base = QDir::homePath() + u"/.config"_s;
    return base + u"/taos/notifications.json"_s;
}

QStringList ToastSettings::keys() { return {u"position"_s, u"timeout"_s, u"maxVisible"_s, u"dnd"_s, u"outputs"_s}; }

ToastSettings::ToastSettings(const QString &path, bool watch, QObject *parent) : QObject(parent), m_path(path)
{
    reload();
    if (!watch)
        return;
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(80);
    connect(&m_debounce, &QTimer::timeout, this, &ToastSettings::reload);
    connect(&m_watch, &QFileSystemWatcher::fileChanged, &m_debounce, qOverload<>(&QTimer::start));
    connect(&m_watch, &QFileSystemWatcher::directoryChanged, &m_debounce, qOverload<>(&QTimer::start));
    rewatch();
}

void ToastSettings::rewatch()
{
    const QString dir = QFileInfo(m_path).absolutePath();
    QDir().mkpath(dir);
    if (!m_watch.directories().contains(dir))
        m_watch.addPath(dir);
    if (QFile::exists(m_path) && !m_watch.files().contains(m_path))
        m_watch.addPath(m_path); // an atomic write replaces the file: watch the new one
}

void ToastSettings::reload()
{
    QJsonObject obj;
    QString err;
    QFile f(m_path);
    if (f.exists()) {
        if (!f.open(QIODevice::ReadOnly)) {
            err = u"cannot read %1"_s.arg(m_path);
        } else {
            QJsonParseError pe;
            const QJsonDocument d = QJsonDocument::fromJson(f.readAll(), &pe);
            if (pe.error != QJsonParseError::NoError || !d.isObject())
                err = u"%1 is not a JSON object; using the defaults"_s.arg(m_path);
            else
                obj = d.object();
        }
    }
    if (m_watch.directories().size() || m_watch.files().size())
        rewatch();
    if (obj == m_obj && err == m_error)
        return;
    m_obj = obj;
    m_error = err;
    Q_EMIT changed();
}

QString ToastSettings::position() const
{
    const QString p = m_obj.value(u"position"_s).toString();
    return kPositions.contains(p) ? p : kPositions.first();
}

int ToastSettings::timeout() const
{
    const int t = m_obj.value(u"timeout"_s).toInt(kTimeoutDefault);
    return t < kTimeoutMin || t > kTimeoutMax ? kTimeoutDefault : t;
}

int ToastSettings::maxVisible() const
{
    const int n = m_obj.value(u"maxVisible"_s).toInt(kMaxDefault);
    return n < kMaxMin || n > kMaxMax ? kMaxDefault : n;
}

bool ToastSettings::dnd() const { return m_obj.value(u"dnd"_s).toBool(false); }

QStringList ToastSettings::muted() const
{
    QStringList out;
    for (const QJsonValue &v : m_obj.value(u"muted"_s).toArray())
        if (v.isString() && !v.toString().isEmpty())
            out << v.toString();
    return out;
}

QString ToastSettings::outputs() const
{
    const QString o = m_obj.value(u"outputs"_s).toString();
    return kOutputs.contains(o) ? o : kOutputs.first();
}

QVariantList ToastSettings::apps() const
{
    const QStringList m = muted();
    QList<QVariantMap> rows;
    const QJsonObject apps = m_obj.value(u"apps"_s).toObject();
    for (auto it = apps.begin(); it != apps.end(); ++it)
        rows << QVariantMap{{u"key"_s, it.key()}, {u"name"_s, it.value().toString().isEmpty() ? it.key() : it.value().toString()},
                            {u"muted"_s, m.contains(it.key())}};
    std::sort(rows.begin(), rows.end(), [](const QVariantMap &a, const QVariantMap &b) {
        return a.value(u"name"_s).toString().compare(b.value(u"name"_s).toString(), Qt::CaseInsensitive) < 0;
    });
    QVariantList out;
    for (const QVariantMap &r : rows)
        out << r;
    return out;
}

bool ToastSettings::merge(const QJsonObject &patch)
{
    // Read what is on disk now (another writer may have changed it), change only the given keys, write atomically.
    QJsonObject obj;
    QFile in(m_path);
    if (in.exists() && in.open(QIODevice::ReadOnly)) {
        const QJsonDocument d = QJsonDocument::fromJson(in.readAll());
        if (d.isObject())
            obj = d.object();
    }
    for (auto it = patch.begin(); it != patch.end(); ++it)
        obj.insert(it.key(), it.value());
    QDir().mkpath(QFileInfo(m_path).absolutePath());
    QSaveFile f(m_path);
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(obj).toJson(QJsonDocument::Indented)) < 0 || !f.commit()) {
        m_error = u"cannot save %1: %2"_s.arg(m_path, f.errorString());
        Q_EMIT changed();
        return false;
    }
    m_error.clear();
    m_obj = obj;
    Q_EMIT changed();
    return true;
}

bool ToastSettings::set(const QString &key, const QVariant &value)
{
    const auto refuse = [this](const QString &why) {
        m_error = why;
        Q_EMIT changed();
        return false;
    };
    if (key == u"position"_s) {
        if (!kPositions.contains(value.toString()))
            return refuse(u"position must be one of: %1"_s.arg(kPositions.join(u", "_s)));
        return merge({{key, value.toString()}});
    }
    if (key == u"outputs"_s) {
        if (!kOutputs.contains(value.toString()))
            return refuse(u"outputs must be primary or all"_s);
        return merge({{key, value.toString()}});
    }
    if (key == u"timeout"_s || key == u"maxVisible"_s) {
        bool ok = false;
        const int n = value.toString().toInt(&ok);
        const int lo = key == u"timeout"_s ? kTimeoutMin : kMaxMin, hi = key == u"timeout"_s ? kTimeoutMax : kMaxMax;
        if (!ok || n < lo || n > hi)
            return refuse(u"%1 must be a whole number from %2 to %3"_s.arg(key).arg(lo).arg(hi));
        return merge({{key, n}});
    }
    if (key == u"dnd"_s) {
        const QString s = value.toString().toLower();
        if (value.typeId() == QMetaType::Bool)
            return merge({{key, value.toBool()}});
        if (s == u"true"_s || s == u"on"_s || s == u"1"_s)
            return merge({{key, true}});
        if (s == u"false"_s || s == u"off"_s || s == u"0"_s)
            return merge({{key, false}});
        return refuse(u"dnd must be on or off"_s);
    }
    return refuse(u"unknown setting %1 (known: %2)"_s.arg(key, keys().join(u", "_s)));
}

bool ToastSettings::setMuted(const QString &appKey, bool on)
{
    if (appKey.trimmed().isEmpty()) {
        m_error = u"no app given"_s;
        Q_EMIT changed();
        return false;
    }
    QStringList m = muted();
    if (on == m.contains(appKey))
        return true;
    if (on)
        m << appKey;
    else
        m.removeAll(appKey);
    return merge({{u"muted"_s, QJsonArray::fromStringList(m)}});
}

bool ToastSettings::noteApp(const QString &appKey, const QString &name)
{
    if (appKey.isEmpty())
        return false;
    QJsonObject apps = m_obj.value(u"apps"_s).toObject();
    if (apps.contains(appKey))
        return true;
    // Read the list on disk so an app another writer added is not lost, then add this one.
    QFile in(m_path);
    if (in.exists() && in.open(QIODevice::ReadOnly))
        apps = QJsonDocument::fromJson(in.readAll()).object().value(u"apps"_s).toObject();
    if (apps.size() >= 500)
        return false; // bounded: a misbehaving app inventing names cannot grow the file without end
    apps.insert(appKey, name.left(128));
    return merge({{u"apps"_s, apps}});
}

QString ToastSettings::valueText(const QString &key) const
{
    if (key == u"position"_s) return position();
    if (key == u"timeout"_s) return QString::number(timeout());
    if (key == u"maxVisible"_s) return QString::number(maxVisible());
    if (key == u"dnd"_s) return dnd() ? u"on"_s : u"off"_s;
    if (key == u"outputs"_s) return outputs();
    if (key == u"muted"_s) return muted().join(u' ');
    return QString();
}

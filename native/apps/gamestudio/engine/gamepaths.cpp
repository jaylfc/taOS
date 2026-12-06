// SPDX-License-Identifier: AGPL-3.0-or-later
#include "gamepaths.h"

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QSaveFile>
#include <QStandardPaths>

using namespace Qt::StringLiterals;

namespace Taos::Game {

QString gameDataDir()
{
    const QString env = qEnvironmentVariable("TAOS_GAME_DIR");
    if (!env.isEmpty())
        return env;
    return QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + u"/taos/game"_s;
}

namespace {
struct ToolSpec { const char *env; QStringList names; };
ToolSpec specOf(const QString &tool)
{
    if (tool == u"godot"_s) return {"TAOS_GAME_GODOT", {u"godot4"_s, u"godot"_s}};
    if (tool == u"blender"_s) return {"TAOS_GAME_BLENDER", {u"blender"_s}};
    if (tool == u"blender-mcp"_s) return {"TAOS_GAME_BLENDER_MCP", {u"blender-mcp"_s}};
    return {nullptr, {}};
}
QString licenceFile(const QString &dataDir, const QString &id) { return dataDir + u"/licences/"_s + id + u".json"_s; }
} // namespace

QString findTool(const QString &tool)
{
    const ToolSpec s = specOf(tool);
    if (!s.env)
        return {};
    if (qEnvironmentVariableIsSet(s.env)) {
        const QString v = qEnvironmentVariable(s.env);
        // an override that names nothing, or a file that is not there, means "not installed"
        return !v.isEmpty() && QFileInfo(v).isExecutable() ? v : QString();
    }
    for (const QString &n : s.names) {
        const QString p = QStandardPaths::findExecutable(n);
        if (!p.isEmpty())
            return p;
    }
    return {};
}

QJsonObject toolsReport(const QString &dataDir)
{
    QJsonObject out;
    for (const QString &t : {u"godot"_s, u"blender"_s, u"blender-mcp"_s}) {
        const QString p = findTool(t);
        QJsonObject o{{u"found"_s, !p.isEmpty()}, {u"path"_s, p}};
        if (t == u"blender-mcp"_s) {
            o.insert(u"licence"_s, u"GPL-3.0"_s);
            o.insert(u"accepted"_s, licenceAccepted(dataDir, t));
        }
        out.insert(t, o);
    }
    return out;
}

qint64 processStartTicks(qint64 pid)
{
    if (pid <= 0)
        return 0;
    QFile f(u"/proc/%1/stat"_s.arg(pid));
    if (!f.open(QIODevice::ReadOnly))
        return 0;
    const QByteArray stat = f.readAll();
    // the command name may hold spaces and brackets: the fields are counted after the last ")"
    const int close = stat.lastIndexOf(')');
    if (close < 0)
        return 0;
    const QList<QByteArray> rest = stat.mid(close + 2).split(' ');
    if (rest.size() < 20)
        return 0;
    if (rest.at(0) == "Z")       // a zombie is a process that has ended
        return 0;
    return rest.at(19).toLongLong();   // field 22 overall
}

bool licenceAccepted(const QString &dataDir, const QString &id)
{
    bool ok = false;
    const QJsonObject o = readJsonFile(licenceFile(dataDir, id), &ok, nullptr);
    return ok && !o.value(u"acceptedAt"_s).toString().isEmpty();
}

Outcome acceptLicence(const QString &dataDir, const QString &id, const QString &who)
{
    if (id != u"blender-mcp"_s)
        return Outcome::fail(u"There is no licence called %1 to accept."_s.arg(id));
    const QJsonObject o{{u"id"_s, id}, {u"licence"_s, u"GPL-3.0"_s}, {u"acceptedBy"_s, who}, {u"acceptedAt"_s, isoNow()}};
    QString err;
    if (!writeJsonAtomic(licenceFile(dataDir, id), o, &err))
        return Outcome::fail(u"The acceptance could not be saved: %1"_s.arg(err));
    return Outcome::good(o);
}

bool writeJsonAtomic(const QString &path, const QJsonObject &o, QString *error)
{
    if (!QDir().mkpath(QFileInfo(path).absolutePath())) {
        if (error) *error = u"the folder %1 could not be made"_s.arg(QFileInfo(path).absolutePath());
        return false;
    }
    QSaveFile f(path);
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(o).toJson(QJsonDocument::Indented)) < 0 || !f.commit()) {
        if (error) *error = f.errorString();
        return false;
    }
    return true;
}

QJsonObject readJsonFile(const QString &path, bool *ok, QString *error)
{
    if (ok) *ok = false;
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) {
        if (error) *error = f.exists() ? f.errorString() : u"there is no file %1"_s.arg(QFileInfo(path).fileName());
        return {};
    }
    QJsonParseError pe;
    const QJsonDocument d = QJsonDocument::fromJson(f.readAll(), &pe);
    if (pe.error != QJsonParseError::NoError || !d.isObject()) {
        if (error) *error = u"%1 is not readable (%2)"_s.arg(QFileInfo(path).fileName(), pe.error != QJsonParseError::NoError ? pe.errorString() : u"not an object"_s);
        return {};
    }
    if (ok) *ok = true;
    return d.object();
}

QString slugify(const QString &title)
{
    QString out;
    bool dash = false;
    for (const QChar c : title.toLower()) {
        if ((c >= u'a' && c <= u'z') || (c >= u'0' && c <= u'9')) {
            if (dash && !out.isEmpty())
                out += u'-';
            dash = false;
            out += c;
        } else {
            dash = true;
        }
    }
    out.truncate(48);
    while (out.endsWith(u'-'))
        out.chop(1);
    return out.isEmpty() ? u"game"_s : out;
}

QString isoNow() { return QDateTime::currentDateTimeUtc().toString(Qt::ISODate); }

} // namespace Taos::Game

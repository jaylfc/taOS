// SPDX-License-Identifier: AGPL-3.0-or-later
#include "projects.h"

#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QSaveFile>

#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Game {

namespace {
bool safeId(const QString &id)
{
    return !id.isEmpty() && id == slugify(id);
}
bool writeText(const QString &path, const QString &text, QString *error)
{
    QSaveFile f(path);
    if (!f.open(QIODevice::WriteOnly) || f.write(text.toUtf8()) < 0 || !f.commit()) {
        if (error) *error = f.errorString();
        return false;
    }
    return true;
}
} // namespace

QJsonArray TemplateCatalog::all()
{
    static const QJsonArray cached = [] {
        QFile f(u":/taos-game/catalog/templates.json"_s);
        if (!f.open(QIODevice::ReadOnly))
            return QJsonArray();
        return QJsonDocument::fromJson(f.readAll()).object().value(u"templates"_s).toArray();
    }();
    return cached;
}

QJsonObject TemplateCatalog::byId(const QString &id)
{
    for (const QJsonValue &v : all())
        if (v.toObject().value(u"id"_s).toString() == id)
            return v.toObject();
    return {};
}

ProjectStore::ProjectStore(const QString &dataDir) : m_dir(dataDir) {}

QString ProjectStore::projectDir(const QString &id) const
{
    return m_dir + u"/projects/"_s + id;
}

QJsonArray ProjectStore::list() const
{
    QList<QJsonObject> rows;
    const QDir root(m_dir + u"/projects"_s);
    for (const QString &name : root.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
        bool ok = false;
        QString err;
        QJsonObject o = readJsonFile(root.filePath(name) + u"/game.json"_s, &ok, &err);
        if (!ok)
            o = QJsonObject{{u"id"_s, name}, {u"title"_s, name}, {u"unreadable"_s, true}, {u"error"_s, err}};
        else
            o.insert(u"id"_s, name);   // the folder is the id, whatever the file says
        rows << o;
    }
    std::stable_sort(rows.begin(), rows.end(), [](const QJsonObject &a, const QJsonObject &b) {
        return a.value(u"opened"_s).toString() > b.value(u"opened"_s).toString();
    });
    QJsonArray out;
    for (const QJsonObject &o : std::as_const(rows))
        out.append(o);
    return out;
}

Outcome ProjectStore::create(const QString &title, const QString &templateId, const QString &prompt) const
{
    const QString name = title.simplified();
    if (name.isEmpty())
        return Outcome::fail(u"A project needs a name."_s);
    const QJsonObject tpl = TemplateCatalog::byId(templateId);
    if (tpl.isEmpty())
        return Outcome::fail(u"There is no template called %1."_s.arg(templateId));
    const QString base = slugify(name);
    QString id = base;
    for (int n = 2; QDir(projectDir(id)).exists(); ++n)
        id = u"%1-%2"_s.arg(base).arg(n);
    const QString dir = projectDir(id);
    if (!QDir().mkpath(dir + u"/assets"_s) || !QDir().mkpath(dir + u"/.taos"_s))
        return Outcome::fail(u"The project folder could not be made in %1."_s.arg(m_dir));
    const QString now = isoNow();
    const QJsonObject game{
        {u"version"_s, 1}, {u"id"_s, id}, {u"title"_s, name}, {u"template"_s, templateId},
        {u"templateTitle"_s, tpl.value(u"title"_s)}, {u"genre"_s, tpl.value(u"genre"_s)},
        {u"dimension"_s, tpl.value(u"dimension"_s)}, {u"prompt"_s, prompt.trimmed()}, {u"created"_s, now},
        {u"opened"_s, now}, {u"engine"_s, u"godot-4"_s}, {u"channel"_s, QString()}, {u"revision"_s, 1},
        {u"level"_s, tpl.value(u"level"_s)}};
    return save(id, game, true);
}

Outcome ProjectStore::get(const QString &id) const
{
    if (!safeId(id) || !QDir(projectDir(id)).exists())
        return Outcome::fail(u"There is no project called %1."_s.arg(id));
    bool ok = false;
    QString err;
    QJsonObject o = readJsonFile(projectDir(id) + u"/game.json"_s, &ok, &err);
    if (!ok)
        return Outcome::fail(u"The project %1 cannot be read: %2."_s.arg(id, err));
    o.insert(u"id"_s, id);
    return Outcome::good(o);
}

Outcome ProjectStore::open(const QString &id) const
{
    Outcome r = get(id);
    if (!r.ok)
        return r;
    r.value.insert(u"opened"_s, isoNow());
    return save(id, r.value, false);
}

Outcome ProjectStore::setChannel(const QString &id, const QString &channelId) const
{
    Outcome r = get(id);
    if (!r.ok)
        return r;
    r.value.insert(u"channel"_s, channelId);
    return save(id, r.value, false);
}

Outcome ProjectStore::setLevel(const QString &id, const Level &level) const
{
    QString why;
    if (!level.valid(&why))
        return Outcome::fail(why);
    Outcome r = get(id);
    if (!r.ok)
        return r;
    r.value.insert(u"level"_s, level.toJson());
    r.value.insert(u"revision"_s, r.value.value(u"revision"_s).toInt() + 1);
    return save(id, r.value, true);
}

Outcome ProjectStore::save(const QString &id, const QJsonObject &game, bool rewriteScene) const
{
    const QString dir = projectDir(id);
    QString err;
    if (rewriteScene) {
        // the scene first: if it cannot be written, game.json still describes what is on disk
        if (!writeText(dir + u"/main.tscn"_s, godotScene(Level::fromJson(game.value(u"level"_s).toObject())), &err)
            || !writeText(dir + u"/project.godot"_s, godotProjectFile(game.value(u"title"_s).toString()), &err))
            return Outcome::fail(u"The project files could not be written: %1."_s.arg(err));
    }
    if (!writeJsonAtomic(dir + u"/game.json"_s, game, &err))
        return Outcome::fail(u"The project could not be saved: %1."_s.arg(err));
    return Outcome::good(game);
}

} // namespace Taos::Game

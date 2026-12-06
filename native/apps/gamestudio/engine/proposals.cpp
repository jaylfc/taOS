// SPDX-License-Identifier: AGPL-3.0-or-later
#include "proposals.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QRegularExpression>

#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Game {

namespace {
bool safeProposalId(const QString &id)
{
    static const QRegularExpression re(u"^p-[0-9]{1,6}$"_s);
    return re.match(id).hasMatch();
}
} // namespace

QString ProposalStore::dir(const QString &projectId) const
{
    return m_projects->projectDir(projectId) + u"/.taos/proposals"_s;
}

QString ProposalStore::reference(const QString &projectId, const QString &id)
{
    return u"taos-game://proposal/%1/%2"_s.arg(projectId, id);
}

bool ProposalStore::parseReference(const QString &text, QString *projectId, QString *id)
{
    static const QRegularExpression re(u"taos-game://proposal/([a-z0-9][a-z0-9-]*)/(p-[0-9]{1,6})"_s);
    const QRegularExpressionMatch m = re.match(text);
    if (!m.hasMatch())
        return false;
    if (projectId) *projectId = m.captured(1);
    if (id) *id = m.captured(2);
    return true;
}

Outcome ProposalStore::create(const QString &projectId, const QJsonObject &draft) const
{
    const Outcome proj = m_projects->get(projectId);
    if (!proj.ok)
        return proj;
    const QString title = draft.value(u"title"_s).toString().simplified();
    if (title.isEmpty())
        return Outcome::fail(u"A proposal needs a title."_s);
    const QString kind = draft.value(u"kind"_s).toString();
    const QString d = dir(projectId);
    if (!QDir().mkpath(d))
        return Outcome::fail(u"The proposals folder could not be made."_s);
    int next = 1;
    for (const QString &f : QDir(d).entryList({u"p-*.json"_s}, QDir::Files))
        next = qMax(next, f.mid(2, f.size() - 7).toInt() + 1);
    const QString id = u"p-%1"_s.arg(next);

    QJsonObject p{{u"version"_s, 1}, {u"id"_s, id}, {u"project"_s, projectId}, {u"title"_s, title},
                  {u"summary"_s, draft.value(u"summary"_s).toString()}, {u"agent"_s, draft.value(u"agent"_s).toString()},
                  {u"kind"_s, kind}, {u"state"_s, u"open"_s}, {u"created"_s, isoNow()},
                  {u"checks"_s, draft.value(u"checks"_s).toArray()}};
    if (kind == u"level"_s) {
        const Level after = Level::fromJson(draft.value(u"level"_s).toObject());
        QString why;
        if (!after.valid(&why))
            return Outcome::fail(u"This change cannot be applied: %1"_s.arg(why));
        const Level before = Level::fromJson(proj.value.value(u"level"_s).toObject());
        const QJsonObject diff = levelDiff(before, after);
        p.insert(u"level"_s, after.toJson());
        p.insert(u"before"_s, before.toJson());
        p.insert(u"diff"_s, diff);
        QJsonArray files = draft.value(u"files"_s).toArray();
        if (files.isEmpty())
            files = {QJsonObject{{u"path"_s, u"main.tscn"_s}, {u"added"_s, diff.value(u"added"_s)}, {u"removed"_s, diff.value(u"removed"_s)}}};
        p.insert(u"files"_s, files);
    } else if (kind == u"asset"_s) {
        QJsonObject a = draft.value(u"asset"_s).toObject();
        const QFileInfo src(a.value(u"file"_s).toString());
        if (!src.isFile())
            return Outcome::fail(u"The file of the proposed asset is not there."_s);
        // the made files move into the proposal, so they are still there when the person decides
        const QString keep = d + u'/' + id;
        if (!QDir().mkpath(keep) || !QFile::copy(src.absoluteFilePath(), keep + u'/' + src.fileName()))
            return Outcome::fail(u"The proposed asset could not be kept for review."_s);
        a.insert(u"file"_s, keep + u'/' + src.fileName());
        a.insert(u"bytes"_s, src.size());
        QJsonArray shots;
        for (const QJsonValue &v : a.value(u"turntable"_s).toArray()) {
            const QFileInfo pic(v.toString());
            if (pic.isFile() && QFile::copy(pic.absoluteFilePath(), keep + u'/' + pic.fileName()))
                shots.append(keep + u'/' + pic.fileName());
        }
        a.insert(u"turntable"_s, shots);
        if (a.value(u"name"_s).toString().isEmpty())
            a.insert(u"name"_s, src.completeBaseName());
        p.insert(u"asset"_s, a);
        QJsonArray files = draft.value(u"files"_s).toArray();
        if (files.isEmpty())
            files = {QJsonObject{{u"path"_s, u"assets/"_s + src.fileName()}, {u"added"_s, 1}, {u"removed"_s, 0}}};
        p.insert(u"files"_s, files);
    } else {
        return Outcome::fail(u"A proposal of kind \"%1\" is not known (level or asset)."_s.arg(kind));
    }
    QString err;
    if (!writeJsonAtomic(d + u'/' + id + u".json"_s, p, &err))
        return Outcome::fail(u"The proposal could not be saved: %1."_s.arg(err));
    return Outcome::good(p);
}

QJsonArray ProposalStore::list(const QString &projectId) const
{
    QList<QJsonObject> rows;
    for (const QString &f : QDir(dir(projectId)).entryList({u"p-*.json"_s}, QDir::Files)) {
        const Outcome r = get(projectId, f.chopped(5));
        if (r.ok)
            rows << r.value;
    }
    std::sort(rows.begin(), rows.end(), [](const QJsonObject &a, const QJsonObject &b) {
        return a.value(u"id"_s).toString().mid(2).toInt() > b.value(u"id"_s).toString().mid(2).toInt();
    });
    QJsonArray out;
    for (const QJsonObject &o : std::as_const(rows))
        out.append(o);
    return out;
}

Outcome ProposalStore::get(const QString &projectId, const QString &id) const
{
    if (!safeProposalId(id) || projectId != slugify(projectId))
        return Outcome::fail(u"There is no proposal called %1."_s.arg(id));
    bool ok = false;
    QString err;
    const QJsonObject o = readJsonFile(dir(projectId) + u'/' + id + u".json"_s, &ok, &err);
    if (!ok)
        return Outcome::fail(u"There is no proposal called %1 in this project."_s.arg(id));
    return Outcome::good(o);
}

Outcome ProposalStore::accept(const QString &projectId, const QString &id, const QString &who) const
{
    return decide(projectId, id, who, true);
}

Outcome ProposalStore::reject(const QString &projectId, const QString &id, const QString &who) const
{
    return decide(projectId, id, who, false);
}

Outcome ProposalStore::decide(const QString &projectId, const QString &id, const QString &who, bool accept) const
{
    Outcome r = get(projectId, id);
    if (!r.ok)
        return r;
    QJsonObject p = r.value;
    const QString state = p.value(u"state"_s).toString();
    const QString target = accept ? u"accepted"_s : u"rejected"_s;
    if (state == target) {
        p.insert(u"already"_s, true);
        return Outcome::good(p);
    }
    if (state != u"open"_s)
        return Outcome::fail(u"This proposal was already %1, so it cannot be %2."_s.arg(state, target));
    if (accept) {
        if (p.value(u"kind"_s).toString() == u"level"_s) {
            const Outcome applied = m_projects->setLevel(projectId, Level::fromJson(p.value(u"level"_s).toObject()));
            if (!applied.ok)
                return Outcome::fail(u"The change could not be applied: %1"_s.arg(applied.error));
        } else {
            const QJsonObject a = p.value(u"asset"_s).toObject();
            const QString agent = p.value(u"agent"_s).toString();
            const QString tool = a.value(u"tool"_s).toString(u"Blender"_s);
            QJsonObject recipe{{u"tool"_s, tool}, {u"agent"_s, agent}, {u"prompt"_s, a.value(u"prompt"_s)}};
            for (const QString &k : {u"shape"_s, u"toolVersion"_s})
                if (a.contains(k))
                    recipe.insert(k, a.value(k));
            const Outcome added = m_assets->import(projectId, a.value(u"file"_s).toString(), {
                {u"name"_s, a.value(u"name"_s)}, {u"licence"_s, a.value(u"licence"_s).toString(u"own"_s)},
                {u"source"_s, u"made-here"_s}, {u"author"_s, agent.isEmpty() ? who : agent},
                {u"credit"_s, u"Made with %1 by %2"_s.arg(tool, agent.isEmpty() ? who : agent)},
                {u"recipe"_s, recipe}, {u"pictures"_s, a.value(u"turntable"_s)}});
            if (!added.ok)
                return Outcome::fail(u"The asset could not be added: %1"_s.arg(added.error));
            p.insert(u"assetId"_s, added.value.value(u"id"_s));
        }
    }
    p.insert(u"state"_s, target);
    p.insert(u"decidedBy"_s, who);
    p.insert(u"decided"_s, isoNow());
    QString err;
    if (!writeJsonAtomic(dir(projectId) + u'/' + id + u".json"_s, p, &err))
        return Outcome::fail(accept ? u"The change was applied, but the proposal could not be marked as accepted: %1."_s.arg(err)
                                    : u"The proposal could not be marked as rejected: %1."_s.arg(err));
    p.insert(u"already"_s, false);
    return Outcome::good(p);
}

QImage ProposalStore::picture(const QString &projectId, const QString &id, const QString &which, const QSize &pixels) const
{
    const Outcome r = get(projectId, id);
    if (!r.ok || r.value.value(u"kind"_s).toString() != u"level"_s)
        return {};
    return renderLevel(Level::fromJson(r.value.value(which == u"before"_s ? u"before"_s : u"level"_s).toObject()), pixels);
}

} // namespace Taos::Game

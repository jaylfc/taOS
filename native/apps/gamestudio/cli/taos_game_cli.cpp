// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-game: the command line face of the Game Studio engine. Everything the app does goes through the same
// engine, so a person at a terminal and an agent can do it too. Every command prints one JSON object.
//   taos-game [--dir <folder>] projects list | create --title T [--template ID] [--prompt P] | open ID | show ID
//   taos-game templates list
//   taos-game assets list PROJECT | import PROJECT FILE [--licence L] [--author A] [--source S] [--credit C]
//                  | create PROJECT --name N [--prompt P] [--shape S] [--agent A] | open-in-blender PROJECT ASSET
//                  | report PROJECT
//   taos-game preview start | status | stop PROJECT
//   taos-game proposals list PROJECT | show PROJECT ID | create PROJECT --from FILE | accept PROJECT ID [--by WHO]
//                  | reject PROJECT ID [--by WHO]
//   taos-game tools | tools accept blender-mcp [--by WHO]
// Exit codes: 0 done, 1 the engine refused or failed (the reason is in "error"), 2 the command was not understood.
#include <QCoreApplication>
#include <QFile>
#include <QHash>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QTextStream>

#include "assets.h"
#include "creator.h"
#include "preview.h"
#include "projects.h"
#include "proposals.h"

using namespace Qt::StringLiterals;
using namespace Taos::Game;

namespace {
int print(const QJsonObject &o, int code = 0)
{
    QTextStream(stdout) << QJsonDocument(o).toJson(QJsonDocument::Indented);
    return code;
}
int finish(const Outcome &r, const QString &key = QString())
{
    if (!r.ok) {
        QTextStream(stderr) << "taos-game: " << r.error << "\n";
        return print({{u"ok"_s, false}, {u"error"_s, r.error}}, 1);
    }
    QJsonObject o{{u"ok"_s, true}};
    if (key.isEmpty()) {
        for (auto it = r.value.begin(); it != r.value.end(); ++it)
            o.insert(it.key(), it.value());
    } else {
        o.insert(key, r.value);
    }
    return print(o);
}
int usage(const QString &why)
{
    QTextStream(stderr) << "taos-game: " << why << "\n"
                        << "usage: taos-game [--dir <folder>] projects|templates|assets|preview|proposals|tools ...\n";
    print({{u"ok"_s, false}, {u"error"_s, why}});
    return 2;
}
} // namespace

int main(int argc, char *argv[])
{
    // pictures (covers, snapshots) are drawn with QImage, which needs no display
    qputenv("QT_QPA_PLATFORM", qEnvironmentVariableIsSet("QT_QPA_PLATFORM") ? qgetenv("QT_QPA_PLATFORM") : "offscreen");
    QGuiApplication app(argc, argv);
    QStringList args = app.arguments().mid(1);
    QHash<QString, QString> opt;
    QStringList pos;
    for (int i = 0; i < args.size(); ++i) {
        const QString a = args[i];
        if (a.startsWith(u"--"_s)) {
            const int eq = a.indexOf(u'=');
            if (eq > 0)
                opt.insert(a.mid(2, eq - 2), a.mid(eq + 1));
            else if (i + 1 < args.size())
                opt.insert(a.mid(2), args[++i]);
            else
                return usage(u"%1 needs a value"_s.arg(a));
        } else {
            pos << a;
        }
    }
    if (pos.isEmpty())
        return usage(u"no command given"_s);
    const QString dataDir = opt.contains(u"dir"_s) ? opt.value(u"dir"_s) : gameDataDir();
    const ProjectStore projects(dataDir);
    const AssetStore assets(&projects);
    const ProposalStore proposals(&projects, &assets);
    const QString group = pos.value(0), verb = pos.value(1), a1 = pos.value(2), a2 = pos.value(3);
    const QString who = opt.value(u"by"_s, qEnvironmentVariable("USER", u"person"_s));

    if (group == u"projects"_s) {
        if (verb == u"list"_s)
            return print({{u"ok"_s, true}, {u"projects"_s, projects.list()}});
        if (verb == u"create"_s) {
            if (!opt.contains(u"title"_s))
                return usage(u"projects create needs --title"_s);
            return finish(projects.create(opt.value(u"title"_s), opt.value(u"template"_s, u"platformer"_s), opt.value(u"prompt"_s)), u"project"_s);
        }
        if (verb == u"open"_s || verb == u"show"_s) {
            if (a1.isEmpty())
                return usage(u"projects %1 needs a project id"_s.arg(verb));
            return finish(verb == u"open"_s ? projects.open(a1) : projects.get(a1), u"project"_s);
        }
        return usage(u"projects: list, create, open or show"_s);
    }
    if (group == u"templates"_s) {
        if (verb == u"list"_s)
            return print({{u"ok"_s, true}, {u"templates"_s, TemplateCatalog::all()}});
        return usage(u"templates: list"_s);
    }
    if (group == u"assets"_s) {
        if (a1.isEmpty())
            return usage(u"assets %1 needs a project id"_s.arg(verb));
        if (verb == u"list"_s) {
            const Outcome p = projects.get(a1);
            if (!p.ok)
                return finish(p);
            return print({{u"ok"_s, true}, {u"assets"_s, assets.list(a1)}});
        }
        if (verb == u"report"_s) {
            const Outcome p = projects.get(a1);
            if (!p.ok)
                return finish(p);
            return print({{u"ok"_s, true}, {u"report"_s, assets.licenceReport(a1)}});
        }
        if (verb == u"import"_s) {
            if (a2.isEmpty())
                return usage(u"assets import needs a file"_s);
            QJsonObject prov{{u"licence"_s, opt.value(u"licence"_s, u"unknown"_s)}, {u"source"_s, opt.value(u"source"_s, u"imported"_s)}};
            if (opt.contains(u"author"_s)) prov.insert(u"author"_s, opt.value(u"author"_s));
            if (opt.contains(u"credit"_s)) prov.insert(u"credit"_s, opt.value(u"credit"_s));
            return finish(assets.import(a1, a2, prov), u"asset"_s);
        }
        if (verb == u"create"_s) {
            if (!opt.contains(u"name"_s))
                return usage(u"assets create needs --name"_s);
            AssetRequest r;
            r.name = opt.value(u"name"_s);
            r.prompt = opt.value(u"prompt"_s);
            r.shape = opt.value(u"shape"_s, shapeForPrompt(r.prompt + u' ' + r.name));
            r.agent = opt.value(u"agent"_s);
            return finish(createAssetProposal(proposals, projects, a1, r), u"proposal"_s);
        }
        if (verb == u"open-in-blender"_s) {
            if (a2.isEmpty())
                return usage(u"assets open-in-blender needs an asset id"_s);
            return finish(openInBlender(assets, projects, a1, a2));
        }
        return usage(u"assets: list, import, create, open-in-blender or report"_s);
    }
    if (group == u"preview"_s) {
        if (a1.isEmpty())
            return usage(u"preview %1 needs a project id"_s.arg(verb));
        if (verb == u"start"_s) return finish(previewStart(projects, a1), u"preview"_s);
        if (verb == u"status"_s) return finish(previewStatus(projects, a1), u"preview"_s);
        if (verb == u"stop"_s) return finish(previewStop(projects, a1), u"preview"_s);
        return usage(u"preview: start, status or stop"_s);
    }
    if (group == u"proposals"_s) {
        if (a1.isEmpty())
            return usage(u"proposals %1 needs a project id"_s.arg(verb));
        if (verb == u"list"_s) {
            const Outcome p = projects.get(a1);
            if (!p.ok)
                return finish(p);
            return print({{u"ok"_s, true}, {u"proposals"_s, proposals.list(a1)}});
        }
        if (verb == u"create"_s) {
            bool ok = false;
            QString err;
            const QJsonObject draft = readJsonFile(opt.value(u"from"_s), &ok, &err);
            if (!ok)
                return finish(Outcome::fail(u"The proposal file could not be read: %1"_s.arg(err)));
            Outcome r = proposals.create(a1, draft);
            if (r.ok)
                r.value.insert(u"reference"_s, ProposalStore::reference(a1, r.value.value(u"id"_s).toString()));
            return finish(r, u"proposal"_s);
        }
        if (a2.isEmpty())
            return usage(u"proposals %1 needs a proposal id"_s.arg(verb));
        if (verb == u"show"_s) return finish(proposals.get(a1, a2), u"proposal"_s);
        if (verb == u"accept"_s) return finish(proposals.accept(a1, a2, who), u"proposal"_s);
        if (verb == u"reject"_s) return finish(proposals.reject(a1, a2, who), u"proposal"_s);
        return usage(u"proposals: list, show, create, accept or reject"_s);
    }
    if (group == u"tools"_s) {
        if (verb == u"accept"_s) {
            if (a1 != BlenderBridge::licenceId())
                return usage(u"tools accept: the only licence to accept is blender-mcp"_s);
            const Outcome r = acceptLicence(dataDir, a1, who);
            if (!r.ok)
                return finish(r);
        } else if (!verb.isEmpty()) {
            return usage(u"tools: no argument, or accept blender-mcp"_s);
        }
        return print({{u"ok"_s, true}, {u"tools"_s, toolsReport(dataDir)}});
    }
    return usage(u"unknown command %1"_s.arg(group));
}

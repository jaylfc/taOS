// SPDX-License-Identifier: AGPL-3.0-or-later
// The taos-game engine with no display: templates, levels, projects, assets and their provenance, proposals, and
// the real taos-game command line run as a process against a private folder.
#include <QJsonDocument>
#include <QProcess>
#include <QSet>
#include <QTemporaryDir>
#include <QtTest>

#include "assets.h"
#include "projects.h"
#include "proposals.h"

using namespace Qt::StringLiterals;
using namespace Taos::Game;

namespace {
QJsonObject item(const char *kind, int x, int y, int w, int h)
{
    return {{u"kind"_s, QString::fromLatin1(kind)}, {u"x"_s, x}, {u"y"_s, y}, {u"w"_s, w}, {u"h"_s, h}};
}
QString writeFile(const QString &path, const QByteArray &bytes)
{
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly))
        return {};
    f.write(bytes);
    return path;
}
QByteArray readFile(const QString &path)
{
    QFile f(path);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
}
struct Cli
{
    int code = -1;
    QJsonObject out;
    QByteArray err;
};
Cli cli(const QString &dir, const QStringList &args)
{
    QProcess p;
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(u"TAOS_GAME_GODOT"_s, QString());
    env.insert(u"TAOS_GAME_BLENDER"_s, QString());
    env.insert(u"TAOS_GAME_BLENDER_MCP"_s, QString());
    p.setProcessEnvironment(env);
    p.start(QStringLiteral(GAME_CLI), QStringList{u"--dir"_s, dir} + args);
    Cli r;
    if (!p.waitForFinished(20000))
        return r;
    r.code = p.exitCode();
    r.out = QJsonDocument::fromJson(p.readAllStandardOutput()).object();
    r.err = p.readAllStandardError();
    return r;
}
} // namespace

class TstGameEngine : public QObject
{
    Q_OBJECT
private Q_SLOTS:
    void slugs()
    {
        QCOMPARE(slugify(u"Rooftop Fox!"_s), u"rooftop-fox"_s);
        QCOMPARE(slugify(u"  --  "_s), u"game"_s);
        QCOMPARE(slugify(u"../../etc/passwd"_s), u"etc-passwd"_s);
    }

    void templatesAreWhole()
    {
        const QJsonArray all = TemplateCatalog::all();
        QCOMPARE(all.size(), 8);
        QSet<QString> ids;
        for (const QJsonValue &v : all) {
            const QJsonObject t = v.toObject();
            const QString id = t.value(u"id"_s).toString();
            QVERIFY2(!ids.contains(id), qPrintable(id));
            ids.insert(id);
            QVERIFY(!t.value(u"title"_s).toString().isEmpty());
            QVERIFY(t.value(u"summary"_s).toString().size() > 30);
            QVERIFY(!t.value(u"starter"_s).toString().isEmpty());
            QString why;
            const Level l = Level::fromJson(t.value(u"level"_s).toObject());
            QVERIFY2(l.valid(&why), qPrintable(id + u": "_s + why));
            QCOMPARE(l.count(u"player"_s), 1);
        }
        QCOMPARE(TemplateCatalog::byId(u"runner"_s).value(u"title"_s).toString(), u"Endless Runner"_s);
        QVERIFY(TemplateCatalog::byId(u"nope"_s).isEmpty());
    }

    void levelRules()
    {
        Level l;
        l.items = {item("ground", 0, 16, 32, 2), item("player", 2, 14, 1, 2)};
        QString why;
        QVERIFY2(l.valid(&why), qPrintable(why));
        Level outside = l;
        outside.items.append(item("block", 30, 3, 5, 1));
        QVERIFY(!outside.valid(&why));
        QVERIFY2(why.contains(u"outside"_s), qPrintable(why));
        Level odd = l;
        odd.items.append(item("lava", 1, 1, 1, 1));
        QVERIFY(!odd.valid(&why));
        QVERIFY2(why.contains(u"lava"_s), qPrintable(why));
        Level huge = l;
        huge.width = 4000;
        QVERIFY(!huge.valid(&why));
        // a round trip keeps everything
        const Level back = Level::fromJson(l.toJson());
        QCOMPARE(back.items, l.items);
        QCOMPARE(back.width, 32);
        QCOMPARE(back.view, u"side"_s);
    }

    void levelDiffCounts()
    {
        Level a, b;
        a.items = {item("ground", 0, 16, 32, 2), item("block", 5, 12, 4, 1), item("player", 2, 14, 1, 2)};
        b.items = {item("ground", 0, 16, 32, 2), item("block", 9, 10, 4, 1), item("pickup", 10, 8, 1, 1), item("player", 2, 14, 1, 2)};
        const QJsonObject d = levelDiff(a, b);
        QCOMPARE(d.value(u"added"_s).toInt(), 2);
        QCOMPARE(d.value(u"removed"_s).toInt(), 1);
        QCOMPARE(d.value(u"unchanged"_s).toInt(), 2);
    }

    void levelPictureAndScene()
    {
        const Level l = Level::fromJson(TemplateCatalog::byId(u"platformer"_s).value(u"level"_s).toObject());
        const QImage img = renderLevel(l, QSize(640, 360));
        QCOMPARE(img.size(), QSize(640, 360));
        QSet<QRgb> colours;
        for (int y = 0; y < img.height(); y += 6)
            for (int x = 0; x < img.width(); x += 6)
                colours.insert(img.pixel(x, y));
        QVERIFY2(colours.size() >= 5, qPrintable(QString::number(colours.size())));
        const QString scene = godotScene(l);
        QVERIFY(scene.startsWith(u"[gd_scene"_s));
        QCOMPARE(scene.count(u"[node name=\"Player"_s), 1);
        QCOMPARE(scene.count(u"type=\"ColorRect\""_s), l.items.size());
        const QString proj = godotProjectFile(u"Rooftop \"Fox\""_s);
        QVERIFY(proj.contains(u"config_version=5"_s));
        QVERIFY(proj.contains(u"run/main_scene=\"res://main.tscn\""_s));
        QVERIFY2(proj.contains(u"config/name=\"Rooftop \\\"Fox\\\"\""_s), qPrintable(proj));
    }

    void projectsCreateListOpen()
    {
        QTemporaryDir tmp;
        const ProjectStore store(tmp.path());
        QCOMPARE(store.list().size(), 0);
        const Outcome a = store.create(u"Rooftop Fox"_s, u"runner"_s, u"A fox on rooftops"_s);
        QVERIFY2(a.ok, qPrintable(a.error));
        QCOMPARE(a.value.value(u"id"_s).toString(), u"rooftop-fox"_s);
        QCOMPARE(a.value.value(u"template"_s).toString(), u"runner"_s);
        QCOMPARE(a.value.value(u"prompt"_s).toString(), u"A fox on rooftops"_s);
        QCOMPARE(a.value.value(u"engine"_s).toString(), u"godot-4"_s);
        const QString dir = store.projectDir(u"rooftop-fox"_s);
        QVERIFY(QFile::exists(dir + u"/game.json"_s));
        QVERIFY(readFile(dir + u"/project.godot"_s).contains("config/name=\"Rooftop Fox\""));
        QVERIFY(readFile(dir + u"/main.tscn"_s).startsWith("[gd_scene"));
        QVERIFY(QDir(dir + u"/assets"_s).exists());

        // the same title again is a second project, never an overwrite
        const Outcome b = store.create(u"Rooftop Fox"_s, u"platformer"_s, QString());
        QVERIFY2(b.ok, qPrintable(b.error));
        QCOMPARE(b.value.value(u"id"_s).toString(), u"rooftop-fox-2"_s);
        QCOMPARE(store.get(u"rooftop-fox"_s).value.value(u"template"_s).toString(), u"runner"_s);

        QVERIFY(!store.create(u"  "_s, u"runner"_s, QString()).ok);
        const Outcome bad = store.create(u"X"_s, u"no-such-template"_s, QString());
        QVERIFY(!bad.ok);
        QVERIFY2(bad.error.contains(u"no-such-template"_s), qPrintable(bad.error));
        QVERIFY(!store.get(u"missing"_s).ok);
        QVERIFY(!store.get(u"../rooftop-fox"_s).ok);

        // most recently opened first
        QTest::qWait(1100);
        QVERIFY(store.open(u"rooftop-fox"_s).ok);
        const QJsonArray list = store.list();
        QCOMPARE(list.size(), 2);
        QCOMPARE(list.at(0).toObject().value(u"id"_s).toString(), u"rooftop-fox"_s);
        QCOMPARE(list.at(1).toObject().value(u"id"_s).toString(), u"rooftop-fox-2"_s);

        QVERIFY(store.setChannel(u"rooftop-fox"_s, u"ch-9"_s).ok);
        QCOMPARE(ProjectStore(tmp.path()).get(u"rooftop-fox"_s).value.value(u"channel"_s).toString(), u"ch-9"_s);
    }

    void unreadableProjectIsListedNotDropped()
    {
        QTemporaryDir tmp;
        const ProjectStore store(tmp.path());
        QVERIFY(store.create(u"Good"_s, u"puzzle"_s, QString()).ok);
        QVERIFY(QDir(tmp.path()).mkpath(u"projects/broken"_s));
        QVERIFY(!writeFile(tmp.path() + u"/projects/broken/game.json"_s, "{ not json").isEmpty());
        const QJsonArray list = store.list();
        QCOMPARE(list.size(), 2);
        int unreadable = 0;
        for (const QJsonValue &v : list) {
            const QJsonObject p = v.toObject();
            if (p.value(u"unreadable"_s).toBool()) {
                ++unreadable;
                QCOMPARE(p.value(u"id"_s).toString(), u"broken"_s);
                QVERIFY(!p.value(u"error"_s).toString().isEmpty());
            }
        }
        QCOMPARE(unreadable, 1);
        QVERIFY(!store.get(u"broken"_s).ok);
    }

    void licenceClasses()
    {
        QCOMPARE(licenceClass(u"CC0-1.0"_s), u"free"_s);
        QCOMPARE(licenceClass(u"CC-BY-4.0"_s), u"free"_s);
        QCOMPARE(licenceClass(u"own"_s), u"free"_s);
        QCOMPARE(licenceClass(u"MIT"_s), u"free"_s);
        QCOMPARE(licenceClass(u"CC-BY-SA-4.0"_s), u"share-alike"_s);
        QCOMPARE(licenceClass(u"GPL-3.0-or-later"_s), u"share-alike"_s);
        QCOMPARE(licenceClass(u"CC-BY-NC-4.0"_s), u"non-commercial"_s);
        QCOMPARE(licenceClass(u"unknown"_s), u"unknown"_s);
        QCOMPARE(licenceClass(QString()), u"unknown"_s);
        QCOMPARE(licenceClass(u"Some Custom Terms"_s), u"unknown"_s);
        QCOMPARE(licenceLabel(u"CC0-1.0"_s), u"CC0"_s);
        QCOMPARE(licenceLabel(u"own"_s), u"Your own work"_s);
        QCOMPARE(licenceLabel(u"unknown"_s), u"No licence stated"_s);
        QCOMPARE(assetKind(u"crate.GLB"_s), u"model"_s);
        QCOMPARE(assetKind(u"tiles.png"_s), u"image"_s);
        QCOMPARE(assetKind(u"jump.ogg"_s), u"audio"_s);
        QCOMPARE(assetKind(u"notes.txt"_s), u"other"_s);
        QVERIFY(knownLicences().size() >= 6);
    }

    void assetsImportWithProvenance()
    {
        QTemporaryDir tmp, outside;
        const ProjectStore store(tmp.path());
        const AssetStore assets(&store);
        QVERIFY(store.create(u"Fox"_s, u"runner"_s, QString()).ok);
        const QString src = writeFile(outside.path() + u"/Roof Tiles.png"_s, "PNGDATA-1");
        const Outcome a = assets.import(u"fox"_s, src, {{u"licence"_s, u"CC0-1.0"_s}, {u"author"_s, u"Kay"_s}, {u"source"_s, u"pack"_s}});
        QVERIFY2(a.ok, qPrintable(a.error));
        QCOMPARE(a.value.value(u"id"_s).toString(), u"roof-tiles.png"_s);
        QCOMPARE(a.value.value(u"kind"_s).toString(), u"image"_s);
        QCOMPARE(a.value.value(u"licence"_s).toString(), u"CC0-1.0"_s);
        QCOMPARE(a.value.value(u"licenceClass"_s).toString(), u"free"_s);
        QCOMPARE(a.value.value(u"licenceLabel"_s).toString(), u"CC0"_s);
        QCOMPARE(a.value.value(u"author"_s).toString(), u"Kay"_s);
        QCOMPARE(a.value.value(u"source"_s).toString(), u"pack"_s);
        QCOMPARE(a.value.value(u"bytes"_s).toInt(), 9);
        QVERIFY(!a.value.value(u"added"_s).toString().isEmpty());
        // the person's file is still where it was, unchanged
        QCOMPARE(readFile(src), QByteArray("PNGDATA-1"));
        const QString dir = store.projectDir(u"fox"_s) + u"/assets"_s;
        QCOMPARE(readFile(dir + u"/roof-tiles.png"_s), QByteArray("PNGDATA-1"));
        QVERIFY(QFile::exists(dir + u"/roof-tiles.png.provenance.json"_s));

        // a second file of the same name never replaces the first
        writeFile(src, "PNGDATA-TWO");
        const Outcome b = assets.import(u"fox"_s, src, {});
        QVERIFY2(b.ok, qPrintable(b.error));
        QCOMPARE(b.value.value(u"id"_s).toString(), u"roof-tiles-2.png"_s);
        QCOMPARE(b.value.value(u"licence"_s).toString(), u"unknown"_s);
        QCOMPARE(b.value.value(u"licenceClass"_s).toString(), u"unknown"_s);
        QCOMPARE(readFile(dir + u"/roof-tiles.png"_s), QByteArray("PNGDATA-1"));

        // a file dropped into the folder by hand has no record: it is listed, as unknown
        writeFile(dir + u"/loose.ogg"_s, "OGG");
        const QJsonArray list = assets.list(u"fox"_s);
        QCOMPARE(list.size(), 3);
        bool sawLoose = false;
        for (const QJsonValue &v : list) {
            const QJsonObject o = v.toObject();
            QVERIFY(!o.value(u"id"_s).toString().endsWith(u".provenance.json"_s));
            if (o.value(u"id"_s).toString() == u"loose.ogg"_s) {
                sawLoose = true;
                QCOMPARE(o.value(u"licenceClass"_s).toString(), u"unknown"_s);
                QCOMPARE(o.value(u"kind"_s).toString(), u"audio"_s);
                QCOMPARE(o.value(u"recorded"_s).toBool(), false);
            }
        }
        QVERIFY(sawLoose);

        QVERIFY(!assets.import(u"fox"_s, outside.path() + u"/missing.png"_s, {}).ok);
        QVERIFY(!assets.import(u"nope"_s, src, {}).ok);
        QVERIFY(!assets.get(u"fox"_s, u"../game.json"_s).ok);
        QCOMPARE(assets.get(u"fox"_s, u"roof-tiles.png"_s).value.value(u"author"_s).toString(), u"Kay"_s);

        const QJsonObject report = assets.licenceReport(u"fox"_s);
        QCOMPARE(report.value(u"total"_s).toInt(), 3);
        QCOMPARE(report.value(u"free"_s).toInt(), 1);
        QCOMPARE(report.value(u"unknown"_s).toInt(), 2);
        QCOMPARE(report.value(u"canShare"_s).toBool(), false);
        QCOMPARE(report.value(u"blocking"_s).toArray().size(), 2);
    }

    void proposalReferences()
    {
        const QString ref = ProposalStore::reference(u"fox"_s, u"p-3"_s);
        QCOMPARE(ref, u"taos-game://proposal/fox/p-3"_s);
        QString p, id;
        QVERIFY(ProposalStore::parseReference(u"I moved the ledges. "_s + ref + u" Have a look."_s, &p, &id));
        QCOMPARE(p, u"fox"_s);
        QCOMPARE(id, u"p-3"_s);
        QVERIFY(!ProposalStore::parseReference(u"no reference here"_s, &p, &id));
        QVERIFY(!ProposalStore::parseReference(u"taos-game://proposal/../x"_s, &p, &id));
    }

    void proposalAcceptChangesTheProject()
    {
        QTemporaryDir tmp;
        const ProjectStore store(tmp.path());
        const AssetStore assets(&store);
        const ProposalStore proposals(&store, &assets);
        QVERIFY(store.create(u"Fox"_s, u"runner"_s, QString()).ok);
        const Level before = Level::fromJson(store.get(u"fox"_s).value.value(u"level"_s).toObject());
        Level after = before;
        after.items.append(item("pickup", 4, 9, 1, 1));
        after.items.append(item("block", 26, 9, 4, 1));
        const QByteArray sceneBefore = readFile(store.projectDir(u"fox"_s) + u"/main.tscn"_s);

        const Outcome made = proposals.create(u"fox"_s, {{u"title"_s, u"Add a high ledge"_s}, {u"summary"_s, u"A ledge and a gem near the end."_s},
            {u"agent"_s, u"alpha"_s}, {u"kind"_s, u"level"_s}, {u"level"_s, after.toJson()},
            {u"checks"_s, QJsonArray{QJsonObject{{u"name"_s, u"Scene loads"_s}, {u"state"_s, u"passed"_s}}}}});
        QVERIFY2(made.ok, qPrintable(made.error));
        const QString id = made.value.value(u"id"_s).toString();
        QCOMPARE(id, u"p-1"_s);
        QCOMPARE(made.value.value(u"state"_s).toString(), u"open"_s);
        QCOMPARE(made.value.value(u"diff"_s).toObject().value(u"added"_s).toInt(), 2);
        QCOMPARE(made.value.value(u"diff"_s).toObject().value(u"removed"_s).toInt(), 0);
        QCOMPARE(made.value.value(u"files"_s).toArray().at(0).toObject().value(u"path"_s).toString(), u"main.tscn"_s);
        // nothing changed yet
        QCOMPARE(readFile(store.projectDir(u"fox"_s) + u"/main.tscn"_s), sceneBefore);
        QVERIFY(!proposals.picture(u"fox"_s, id, u"before"_s, QSize(320, 180)).isNull());
        QVERIFY(proposals.picture(u"fox"_s, id, u"before"_s, QSize(320, 180)) != proposals.picture(u"fox"_s, id, u"after"_s, QSize(320, 180)));
        QVERIFY(proposals.picture(u"fox"_s, u"p-77"_s, u"before"_s, QSize(320, 180)).isNull());

        const Outcome ok = proposals.accept(u"fox"_s, id, u"jo"_s);
        QVERIFY2(ok.ok, qPrintable(ok.error));
        QCOMPARE(ok.value.value(u"state"_s).toString(), u"accepted"_s);
        QCOMPARE(ok.value.value(u"decidedBy"_s).toString(), u"jo"_s);
        QCOMPARE(ok.value.value(u"already"_s).toBool(), false);
        QCOMPARE(Level::fromJson(store.get(u"fox"_s).value.value(u"level"_s).toObject()).items.size(), before.items.size() + 2);
        QVERIFY(readFile(store.projectDir(u"fox"_s) + u"/main.tscn"_s) != sceneBefore);
        // twice is fine and changes nothing
        const Outcome again = proposals.accept(u"fox"_s, id, u"jo"_s);
        QVERIFY2(again.ok, qPrintable(again.error));
        QCOMPARE(again.value.value(u"already"_s).toBool(), true);
        QCOMPARE(Level::fromJson(store.get(u"fox"_s).value.value(u"level"_s).toObject()).items.size(), before.items.size() + 2);
        // but it cannot be rejected any more
        const Outcome no = proposals.reject(u"fox"_s, id, u"jo"_s);
        QVERIFY(!no.ok);
        QVERIFY2(no.error.contains(u"accepted"_s), qPrintable(no.error));
        QVERIFY(!proposals.accept(u"fox"_s, u"p-77"_s, u"jo"_s).ok);
    }

    void proposalRejectLeavesTheProjectAlone()
    {
        QTemporaryDir tmp;
        const ProjectStore store(tmp.path());
        const AssetStore assets(&store);
        const ProposalStore proposals(&store, &assets);
        QVERIFY(store.create(u"Fox"_s, u"runner"_s, QString()).ok);
        Level after = Level::fromJson(store.get(u"fox"_s).value.value(u"level"_s).toObject());
        after.items.removeAt(0);
        const QByteArray sceneBefore = readFile(store.projectDir(u"fox"_s) + u"/main.tscn"_s);
        const QString id = proposals.create(u"fox"_s, {{u"title"_s, u"Remove the first roof"_s}, {u"kind"_s, u"level"_s}, {u"level"_s, after.toJson()}})
                               .value.value(u"id"_s).toString();
        QVERIFY(proposals.reject(u"fox"_s, id, u"jo"_s).ok);
        QCOMPARE(proposals.reject(u"fox"_s, id, u"jo"_s).value.value(u"already"_s).toBool(), true);
        QCOMPARE(readFile(store.projectDir(u"fox"_s) + u"/main.tscn"_s), sceneBefore);
        QVERIFY(!proposals.accept(u"fox"_s, id, u"jo"_s).ok);
        QCOMPARE(proposals.list(u"fox"_s).size(), 1);
        QCOMPARE(proposals.get(u"fox"_s, id).value.value(u"state"_s).toString(), u"rejected"_s);

        // a proposal the engine cannot apply is refused when it is made, not when it is accepted
        Level broken = after;
        broken.items.append(item("block", 40, 40, 2, 2));
        QVERIFY(!proposals.create(u"fox"_s, {{u"title"_s, u"Bad"_s}, {u"kind"_s, u"level"_s}, {u"level"_s, broken.toJson()}}).ok);
        QVERIFY(!proposals.create(u"fox"_s, {{u"kind"_s, u"level"_s}, {u"level"_s, after.toJson()}}).ok);   // no title
        QVERIFY(!proposals.create(u"fox"_s, {{u"title"_s, u"Odd"_s}, {u"kind"_s, u"spell"_s}}).ok);
    }

    void assetProposalAcceptAddsTheAssetWithItsRecipe()
    {
        QTemporaryDir tmp, made;
        const ProjectStore store(tmp.path());
        const AssetStore assets(&store);
        const ProposalStore proposals(&store, &assets);
        QVERIFY(store.create(u"Fox"_s, u"runner"_s, QString()).ok);
        const QString glb = writeFile(made.path() + u"/crate.glb"_s, "glTF-bytes");
        const QString shot = writeFile(made.path() + u"/turntable-0.png"_s, "PNG");
        const Outcome p = proposals.create(u"fox"_s, {{u"title"_s, u"A wooden crate"_s}, {u"agent"_s, u"alpha"_s}, {u"kind"_s, u"asset"_s},
            {u"asset"_s, QJsonObject{{u"file"_s, glb}, {u"name"_s, u"Wooden crate"_s}, {u"tool"_s, u"Blender"_s},
                                     {u"prompt"_s, u"a wooden crate"_s}, {u"turntable"_s, QJsonArray{shot}}}}});
        QVERIFY2(p.ok, qPrintable(p.error));
        QCOMPARE(assets.list(u"fox"_s).size(), 0);
        const Outcome ok = proposals.accept(u"fox"_s, p.value.value(u"id"_s).toString(), u"jo"_s);
        QVERIFY2(ok.ok, qPrintable(ok.error));
        const QJsonArray list = assets.list(u"fox"_s);
        QCOMPARE(list.size(), 1);
        const QJsonObject a = list.at(0).toObject();
        QCOMPARE(a.value(u"kind"_s).toString(), u"model"_s);
        QCOMPARE(a.value(u"name"_s).toString(), u"Wooden crate"_s);
        QCOMPARE(a.value(u"source"_s).toString(), u"made-here"_s);
        QCOMPARE(a.value(u"credit"_s).toString(), u"Made with Blender by alpha"_s);
        QCOMPARE(a.value(u"licence"_s).toString(), u"own"_s);
        QCOMPARE(a.value(u"recipe"_s).toObject().value(u"prompt"_s).toString(), u"a wooden crate"_s);
        QCOMPARE(a.value(u"recipe"_s).toObject().value(u"agent"_s).toString(), u"alpha"_s);
        QCOMPARE(a.value(u"pictures"_s).toArray().size(), 1);
        QVERIFY(QFile::exists(a.value(u"pictures"_s).toArray().at(0).toString()));
        // accepting again does not add it twice
        QVERIFY(proposals.accept(u"fox"_s, p.value.value(u"id"_s).toString(), u"jo"_s).ok);
        QCOMPARE(assets.list(u"fox"_s).size(), 1);
    }

    // ---- the real command line ---------------------------------------------------------------------------------
    void cliProjectsAndAssets()
    {
        QTemporaryDir tmp, outside;
        Cli r = cli(tmp.path(), {u"projects"_s, u"list"_s});
        QCOMPARE(r.code, 0);
        QCOMPARE(r.out.value(u"projects"_s).toArray().size(), 0);
        r = cli(tmp.path(), {u"projects"_s, u"create"_s, u"--title"_s, u"Harbour Lap"_s, u"--template"_s, u"racing"_s, u"--prompt"_s, u"dusk"_s});
        QCOMPARE(r.code, 0);
        QCOMPARE(r.out.value(u"project"_s).toObject().value(u"id"_s).toString(), u"harbour-lap"_s);
        r = cli(tmp.path(), {u"projects"_s, u"list"_s});
        QCOMPARE(r.out.value(u"projects"_s).toArray().size(), 1);
        r = cli(tmp.path(), {u"projects"_s, u"open"_s, u"harbour-lap"_s});
        QCOMPARE(r.code, 0);
        QVERIFY(!r.out.value(u"project"_s).toObject().value(u"opened"_s).toString().isEmpty());
        r = cli(tmp.path(), {u"templates"_s, u"list"_s});
        QCOMPARE(r.out.value(u"templates"_s).toArray().size(), 8);

        const QString src = writeFile(outside.path() + u"/buoy.png"_s, "PNG!");
        r = cli(tmp.path(), {u"assets"_s, u"import"_s, u"harbour-lap"_s, src, u"--licence"_s, u"CC-BY-4.0"_s, u"--author"_s, u"Ada"_s});
        QCOMPARE(r.code, 0);
        QCOMPARE(r.out.value(u"asset"_s).toObject().value(u"licenceClass"_s).toString(), u"free"_s);
        r = cli(tmp.path(), {u"assets"_s, u"list"_s, u"harbour-lap"_s});
        QCOMPARE(r.out.value(u"assets"_s).toArray().size(), 1);
        QCOMPARE(r.out.value(u"assets"_s).toArray().at(0).toObject().value(u"author"_s).toString(), u"Ada"_s);
        r = cli(tmp.path(), {u"assets"_s, u"report"_s, u"harbour-lap"_s});
        QCOMPARE(r.out.value(u"report"_s).toObject().value(u"canShare"_s).toBool(), true);

        // refusals: a reason on stderr, ok false, exit 1; a command that is not understood exits 2
        r = cli(tmp.path(), {u"projects"_s, u"open"_s, u"nope"_s});
        QCOMPARE(r.code, 1);
        QCOMPARE(r.out.value(u"ok"_s).toBool(), false);
        QVERIFY(r.err.contains("nope"));
        r = cli(tmp.path(), {u"assets"_s, u"list"_s, u"nope"_s});
        QCOMPARE(r.code, 1);
        r = cli(tmp.path(), {u"projects"_s, u"create"_s});
        QCOMPARE(r.code, 2);
        r = cli(tmp.path(), {u"dance"_s});
        QCOMPARE(r.code, 2);
    }

    void cliProposalsAndTools()
    {
        QTemporaryDir tmp;
        QCOMPARE(cli(tmp.path(), {u"projects"_s, u"create"_s, u"--title"_s, u"Fox"_s, u"--template"_s, u"runner"_s}).code, 0);
        Level after = Level::fromJson(TemplateCatalog::byId(u"runner"_s).value(u"level"_s).toObject());
        after.items.append(item("pickup", 4, 9, 1, 1));
        const QString file = writeFile(tmp.path() + u"/draft.json"_s, QJsonDocument(QJsonObject{{u"title"_s, u"One more gem"_s},
            {u"agent"_s, u"alpha"_s}, {u"kind"_s, u"level"_s}, {u"level"_s, after.toJson()}}).toJson());
        Cli r = cli(tmp.path(), {u"proposals"_s, u"create"_s, u"fox"_s, u"--from"_s, file});
        QCOMPARE(r.code, 0);
        QCOMPARE(r.out.value(u"proposal"_s).toObject().value(u"reference"_s).toString(), u"taos-game://proposal/fox/p-1"_s);
        r = cli(tmp.path(), {u"proposals"_s, u"list"_s, u"fox"_s});
        QCOMPARE(r.out.value(u"proposals"_s).toArray().size(), 1);
        r = cli(tmp.path(), {u"proposals"_s, u"accept"_s, u"fox"_s, u"p-1"_s, u"--by"_s, u"jo"_s});
        QCOMPARE(r.code, 0);
        QCOMPARE(r.out.value(u"proposal"_s).toObject().value(u"state"_s).toString(), u"accepted"_s);
        r = cli(tmp.path(), {u"proposals"_s, u"reject"_s, u"fox"_s, u"p-1"_s});
        QCOMPARE(r.code, 1);
        r = cli(tmp.path(), {u"proposals"_s, u"show"_s, u"fox"_s, u"p-9"_s});
        QCOMPARE(r.code, 1);

        r = cli(tmp.path(), {u"tools"_s});
        QCOMPARE(r.code, 0);
        const QJsonObject tools = r.out.value(u"tools"_s).toObject();
        QCOMPARE(tools.value(u"godot"_s).toObject().value(u"found"_s).toBool(), false);
        QCOMPARE(tools.value(u"blender"_s).toObject().value(u"found"_s).toBool(), false);
        QCOMPARE(tools.value(u"blender-mcp"_s).toObject().value(u"accepted"_s).toBool(), false);
        QCOMPARE(tools.value(u"blender-mcp"_s).toObject().value(u"licence"_s).toString(), u"GPL-3.0"_s);
        r = cli(tmp.path(), {u"tools"_s, u"accept"_s, u"blender-mcp"_s, u"--by"_s, u"jo"_s});
        QCOMPARE(r.code, 0);
        QCOMPARE(r.out.value(u"tools"_s).toObject().value(u"blender-mcp"_s).toObject().value(u"accepted"_s).toBool(), true);
        // with no engine binary the preview is the snapshot, and it says so
        r = cli(tmp.path(), {u"preview"_s, u"start"_s, u"fox"_s});
        QCOMPARE(r.code, 0);
        QCOMPARE(r.out.value(u"preview"_s).toObject().value(u"kind"_s).toString(), u"snapshot"_s);
        QVERIFY(QFile::exists(r.out.value(u"preview"_s).toObject().value(u"frame"_s).toString()));
        r = cli(tmp.path(), {u"preview"_s, u"status"_s, u"fox"_s});
        QCOMPARE(r.out.value(u"preview"_s).toObject().value(u"state"_s).toString(), u"live"_s);
        r = cli(tmp.path(), {u"preview"_s, u"stop"_s, u"fox"_s});
        QCOMPARE(r.code, 0);
        r = cli(tmp.path(), {u"preview"_s, u"status"_s, u"fox"_s});
        QCOMPARE(r.out.value(u"preview"_s).toObject().value(u"state"_s).toString(), u"idle"_s);
    }
};

QTEST_MAIN(TstGameEngine)
#include "tst_game_engine.moc"

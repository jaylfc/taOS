// SPDX-License-Identifier: AGPL-3.0-or-later
// Making assets with Blender, against a stand-in Blender (fake_blender.sh) and a stand-in bridge server: the
// headless path, a creation filed as a proposal, the provenance an accepted asset carries, "Open in Blender", and
// the bridge that only starts after its licence was accepted.
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "creator.h"

using namespace Qt::StringLiterals;
using namespace Taos::Game;

class TstGameCreator : public QObject
{
    Q_OBJECT
    static bool waitFor(const std::function<bool()> &c, int ms = 8000)
    {
        QElapsedTimer t;
        t.start();
        while (!c() && t.elapsed() < ms)
            QTest::qWait(20);
        return c();
    }

private Q_SLOTS:
    void init()
    {
        qputenv("FAKE_BLENDER_MODE", "ok");
        qputenv("TAOS_GAME_BLENDER", FAKE_BLENDER);
        qputenv("TAOS_GAME_BLENDER_MCP", FAKE_BLENDER_MCP);
    }

    void shapes()
    {
        QCOMPARE(shapeForPrompt(u"an old oil barrel"_s), u"barrel"_s);
        QCOMPARE(shapeForPrompt(u"A stone PILLAR for the temple"_s), u"pillar"_s);
        QCOMPARE(shapeForPrompt(u"a ramp to the roof"_s), u"ramp"_s);
        QCOMPARE(shapeForPrompt(u"a wooden crate"_s), u"crate"_s);
        QCOMPARE(shapeForPrompt(u"something nice"_s), u"crate"_s);
    }

    void headlessArguments()
    {
        AssetRequest r;
        r.name = u"Oil barrel"_s;
        r.shape = u"barrel"_s;
        const QStringList a = BlenderHeadlessCreator::arguments(u"/s/make_asset.py"_s, r, u"/out"_s);
        QCOMPARE(a.at(0), u"--background"_s);
        QVERIFY(a.contains(u"--factory-startup"_s));
        QCOMPARE(a.at(a.indexOf(u"--python"_s) + 1), u"/s/make_asset.py"_s);
        const int sep = a.indexOf(u"--"_s);
        QVERIFY(sep > a.indexOf(u"--python"_s));
        QCOMPARE(a.at(a.indexOf(u"--name"_s, sep) + 1), u"Oil barrel"_s);
        QCOMPARE(a.at(a.indexOf(u"--shape"_s, sep) + 1), u"barrel"_s);
        QCOMPARE(a.at(a.indexOf(u"--out"_s, sep) + 1), u"/out"_s);
        QCOMPARE(a.at(a.indexOf(u"--turntable"_s, sep) + 1), u"8"_s);
    }

    void headlessCreateWritesModelPicturesAndSmallerVersions()
    {
        QTemporaryDir out;
        BlenderHeadlessCreator c(findTool(u"blender"_s));
        QVERIFY(c.available());
        QSignalSpy done(&c, &AssetCreator::finished);
        AssetRequest r;
        r.name = u"Oil barrel"_s;
        r.shape = u"barrel"_s;
        r.turntable = 4;
        c.create(r, out.path());
        QVERIFY(c.busy());
        QVERIFY(done.wait(8000));
        QCOMPARE(done.count(), 1);
        QVERIFY(!c.busy());
        const QJsonObject res = done.at(0).at(0).toJsonObject();
        QVERIFY2(res.value(u"ok"_s).toBool(), qPrintable(res.value(u"error"_s).toString()));
        QVERIFY(res.value(u"model"_s).toString().endsWith(u"oil-barrel.glb"_s));
        QVERIFY(QFile::exists(res.value(u"model"_s).toString()));
        QCOMPARE(res.value(u"turntable"_s).toArray().size(), 4);
        QCOMPARE(res.value(u"lods"_s).toArray().size(), 2);
        QCOMPARE(res.value(u"tool"_s).toString(), u"Blender"_s);
        QVERIFY(!res.value(u"toolVersion"_s).toString().isEmpty());
    }

    void headlessFailureCarriesBlendersWords()
    {
        QTemporaryDir out;
        qputenv("FAKE_BLENDER_MODE", "fail");
        BlenderHeadlessCreator c(findTool(u"blender"_s));
        QSignalSpy done(&c, &AssetCreator::finished);
        c.create({u"X"_s, {}, u"crate"_s, {}}, out.path());
        QVERIFY(done.wait(8000));
        const QJsonObject res = done.at(0).at(0).toJsonObject();
        QCOMPARE(res.value(u"ok"_s).toBool(), false);
        QVERIFY2(res.value(u"error"_s).toString().contains(u"export_scene.gltf"_s), qPrintable(res.value(u"error"_s).toString()));

        // Blender that exits 0 but wrote nothing is a failure too, never an empty asset
        qputenv("FAKE_BLENDER_MODE", "empty");
        QSignalSpy done2(&c, &AssetCreator::finished);
        c.create({u"X"_s, {}, u"crate"_s, {}}, out.path());
        QVERIFY(done2.wait(8000));
        QCOMPARE(done2.at(0).at(0).toJsonObject().value(u"ok"_s).toBool(), false);
    }

    void notInstalledSaysSo()
    {
        QTemporaryDir out;
        qputenv("TAOS_GAME_BLENDER", "");
        QCOMPARE(findTool(u"blender"_s), QString());
        BlenderHeadlessCreator c(findTool(u"blender"_s));
        QVERIFY(!c.available());
        QSignalSpy done(&c, &AssetCreator::finished);
        c.create({u"X"_s, {}, u"crate"_s, {}}, out.path());
        QVERIFY(done.count() == 1 || done.wait(2000));
        const QJsonObject res = done.at(0).at(0).toJsonObject();
        QCOMPARE(res.value(u"ok"_s).toBool(), false);
        QVERIFY2(res.value(u"error"_s).toString().contains(u"not installed"_s), qPrintable(res.value(u"error"_s).toString()));
    }

    void createdAssetIsAProposalUntilAccepted()
    {
        QTemporaryDir data;
        const ProjectStore projects(data.path());
        const AssetStore assets(&projects);
        const ProposalStore proposals(&projects, &assets);
        QVERIFY(projects.create(u"Fox"_s, u"runner"_s, QString()).ok);
        AssetRequest r;
        r.name = u"Oil barrel"_s;
        r.prompt = u"an old oil barrel"_s;
        r.shape = shapeForPrompt(r.prompt);
        r.agent = u"alpha"_s;
        const Outcome p = createAssetProposal(proposals, projects, u"fox"_s, r, 8000);
        QVERIFY2(p.ok, qPrintable(p.error));
        QCOMPARE(p.value.value(u"kind"_s).toString(), u"asset"_s);
        QCOMPARE(p.value.value(u"state"_s).toString(), u"open"_s);
        QCOMPARE(p.value.value(u"agent"_s).toString(), u"alpha"_s);
        QCOMPARE(p.value.value(u"asset"_s).toObject().value(u"turntable"_s).toArray().size(), 8);
        QCOMPARE(assets.list(u"fox"_s).size(), 0);          // nothing joined the project yet

        QVERIFY(proposals.accept(u"fox"_s, p.value.value(u"id"_s).toString(), u"jo"_s).ok);
        const QJsonArray list = assets.list(u"fox"_s);
        QCOMPARE(list.size(), 1);
        const QJsonObject a = list.at(0).toObject();
        QCOMPARE(a.value(u"id"_s).toString(), u"oil-barrel.glb"_s);
        QCOMPARE(a.value(u"credit"_s).toString(), u"Made with Blender by alpha"_s);
        QCOMPARE(a.value(u"source"_s).toString(), u"made-here"_s);
        QCOMPARE(a.value(u"recipe"_s).toObject().value(u"tool"_s).toString(), u"Blender"_s);
        QCOMPARE(a.value(u"recipe"_s).toObject().value(u"shape"_s).toString(), u"barrel"_s);
        QCOMPARE(a.value(u"pictures"_s).toArray().size(), 8);

        // Blender failing files no proposal
        qputenv("FAKE_BLENDER_MODE", "fail");
        const Outcome bad = createAssetProposal(proposals, projects, u"fox"_s, r, 8000);
        QVERIFY(!bad.ok);
        QCOMPARE(proposals.list(u"fox"_s).size(), 1);
        qputenv("TAOS_GAME_BLENDER", "");
        const Outcome none = createAssetProposal(proposals, projects, u"fox"_s, r, 8000);
        QVERIFY(!none.ok);
        QVERIFY2(none.error.contains(u"not installed"_s), qPrintable(none.error));
    }

    void openInBlenderStartsThePersonsBlenderWithTheFile()
    {
        QTemporaryDir data, outside;
        const ProjectStore projects(data.path());
        const AssetStore assets(&projects);
        QVERIFY(projects.create(u"Fox"_s, u"runner"_s, QString()).ok);
        QFile f(outside.path() + u"/crate.glb"_s);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("glTF");
        f.close();
        QVERIFY(assets.import(u"fox"_s, f.fileName(), {{u"licence"_s, u"own"_s}}).ok);
        const QString argsOut = outside.path() + u"/args.txt"_s;
        qputenv("FAKE_BLENDER_ARGS_OUT", argsOut.toUtf8());
        const Outcome r = openInBlender(assets, projects, u"fox"_s, u"crate.glb"_s);
        QVERIFY2(r.ok, qPrintable(r.error));
        QVERIFY(waitFor([&] { return QFile::exists(argsOut); }));
        QFile a(argsOut);
        QVERIFY(a.open(QIODevice::ReadOnly));
        const QByteArray args = a.readAll();
        QVERIFY2(args.contains("crate.glb"), args.constData());
        QVERIFY2(!args.contains("--background"), args.constData());
        QVERIFY(!openInBlender(assets, projects, u"fox"_s, u"nope.glb"_s).ok);
        qputenv("TAOS_GAME_BLENDER", "");
        const Outcome none = openInBlender(assets, projects, u"fox"_s, u"crate.glb"_s);
        QVERIFY(!none.ok);
        QVERIFY2(none.error.contains(u"not installed"_s), qPrintable(none.error));
        qunsetenv("FAKE_BLENDER_ARGS_OUT");
    }

    void bridgeNeedsItsLicenceAcceptedFirst()
    {
        QTemporaryDir data;
        BlenderBridge bridge(data.path());
        QVERIFY(bridge.installed());
        QVERIFY(!bridge.accepted());
        const Outcome refused = bridge.start();
        QVERIFY(!refused.ok);
        QVERIFY2(refused.error.contains(u"GPL-3.0"_s), qPrintable(refused.error));
        QVERIFY(!bridge.running());

        const Outcome acc = acceptLicence(data.path(), BlenderBridge::licenceId(), u"jo"_s);
        QVERIFY2(acc.ok, qPrintable(acc.error));
        QCOMPARE(acc.value.value(u"acceptedBy"_s).toString(), u"jo"_s);
        QVERIFY(!acc.value.value(u"acceptedAt"_s).toString().isEmpty());
        QVERIFY(bridge.accepted());
        QVERIFY(!acceptLicence(data.path(), u"something-else"_s, u"jo"_s).ok);   // only licences the engine knows

        const Outcome started = bridge.start();
        QVERIFY2(started.ok, qPrintable(started.error));
        QVERIFY(bridge.running());
        const qint64 pid = bridge.processId();
        QVERIFY(processStartTicks(pid) != 0);
        QVERIFY(bridge.start().ok);          // already running is fine, and it is the same process
        QCOMPARE(bridge.processId(), pid);
        bridge.stop();
        QVERIFY(!bridge.running());
        QVERIFY2(waitFor([&] { return processStartTicks(pid) == 0; }, 5000), "the bridge process is still there after stop");

        qputenv("TAOS_GAME_BLENDER_MCP", "");
        BlenderBridge none(data.path());
        QVERIFY(!none.installed());
        const Outcome missing = none.start();
        QVERIFY(!missing.ok);
        QVERIFY2(missing.error.contains(u"not installed"_s), qPrintable(missing.error));
    }

    void toolsReportSaysWhatIsThere()
    {
        QTemporaryDir data;
        QJsonObject t = toolsReport(data.path());
        QCOMPARE(t.value(u"blender"_s).toObject().value(u"found"_s).toBool(), true);
        QCOMPARE(t.value(u"blender"_s).toObject().value(u"path"_s).toString(), QStringLiteral(FAKE_BLENDER));
        QCOMPARE(t.value(u"blender-mcp"_s).toObject().value(u"found"_s).toBool(), true);
        QCOMPARE(t.value(u"blender-mcp"_s).toObject().value(u"accepted"_s).toBool(), false);
        qputenv("TAOS_GAME_BLENDER", "");
        t = toolsReport(data.path());
        QCOMPARE(t.value(u"blender"_s).toObject().value(u"found"_s).toBool(), false);
    }
};

QTEST_MAIN(TstGameCreator)
#include "tst_game_creator.moc"

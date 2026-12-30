// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QElapsedTimer>
#include <QProcessEnvironment>
#include <QTemporaryDir>
#include <QtTest>

#include "displaymodel.h"
#include "kscreenrunner.h"

using namespace Qt::StringLiterals;

static const char *kScript = R"PY(#!/usr/bin/env python3
import json, os, sys

for v in ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QML2_IMPORT_PATH"):
    if v in os.environ:
        sys.exit(1)
for k in list(os.environ):
    if k.startswith("QT_QPA_PLATFORM"):
        sys.exit(1)

state = os.environ.get("STATE")
initial = os.environ.get("INITIAL")
if state and initial and not os.path.exists(state):
    with open(state, "w") as f:
        f.write(initial)

argv = sys.argv[1:]
if argv == ["-j"]:
    if state and os.path.exists(state):
        sys.stdout.write(open(state).read())
    else:
        sys.stdout.write(os.environ.get("OUTPUT", ""))
    sys.exit(0)

if len(argv) == 1 and argv[0].startswith("output."):
    if state and os.path.exists(state):
        try:
            doc = json.load(open(state))
            out = None
            for o in doc.get("outputs", []):
                name = argv[0].split(".", 2)[1]
                if o.get("name") == name:
                    out = o
                    break
            rest = argv[0].split(".", 2)[2]
            if out is not None:
                if rest.startswith("mode."):
                    mid = rest[len("mode."):]
                    if os.environ.get("HOLD_MODE") == "1":
                        out["currentModeId"] = mid
                elif rest.startswith("scale."):
                    val = rest[len("scale."):]
                    if os.environ.get("HOLD_SCALE") == "1":
                        out["scale"] = float(val)
            with open(state, "w") as f:
                json.dump(doc, f)
        except Exception:
            pass
    sys.exit(0)

sys.exit(0)
)PY";

static QString writeScript(QTemporaryDir &dir) {
    const QString path = dir.path() + "/kscreen-doctor";
    QFile f(path);
    f.open(QIODevice::WriteOnly | QIODevice::Text);
    f.write(kScript);
    f.close();
    QFile::setPermissions(path, QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner | QFile::ReadGroup | QFile::ExeGroup | QFile::ReadOther | QFile::ExeOther);
    return path;
}

class TestKScreenRunner : public QObject {
    Q_OBJECT
private slots:
    void missingProgram() {
        KScreenRunner r("/definitely/not/here/kscreen-doctor");
        const auto res = r.run({"-t", "get_outputs"});
        QVERIFY(!res.ok);
        QVERIFY(!res.error.isEmpty());
    }

    void brokenJson() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("OUTPUT", "not json at all");
        KScreenRunner r(prog, env);
        const auto res = r.run({"-t", "get_outputs"});
        QVERIFY(!res.ok);
        QVERIFY(!res.error.isEmpty());
    }

    void emptyOutput() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("OUTPUT", "");
        KScreenRunner r(prog, env);
        const auto res = r.run({"-t", "get_outputs"});
        QVERIFY(!res.ok);
        QVERIFY(!res.error.isEmpty());
    }

    void noConnectedScreens() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("OUTPUT", "{\"outputs\":[]}");
        KScreenRunner r(prog, env);
        const auto res = r.run({"-t", "get_outputs"});
        QVERIFY(!res.ok);
        QVERIFY(!res.error.isEmpty());
    }

    void listShowsBoth() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        const QString initial = "{\"outputs\":["
            "{\"name\":\"HDMI-1\",\"connected\":true,\"enabled\":true,\"scale\":1.25,\"currentModeId\":\"m2\",\"pos\":{\"x\":0,\"y\":0},"
            "\"modes\":[{\"id\":\"m1\",\"size\":{\"width\":1920,\"height\":1080},\"refreshRate\":60.0},"
            "{\"id\":\"m2\",\"size\":{\"width\":1920,\"height\":1080},\"refreshRate\":120.0}]},"
            "{\"name\":\"DP-1\",\"connected\":true,\"enabled\":false,\"scale\":1.0,\"currentModeId\":\"m1\","
            "\"modes\":[{\"id\":\"m1\",\"size\":{\"width\":800,\"height\":600},\"refreshRate\":60.0}]}"
            "]}";
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("INITIAL", initial);
        env.insert("STATE", dir.path() + "/state.json");
        KScreenRunner r(prog, env);
        const auto res = r.run({"-t", "get_outputs"});
        QVERIFY2(res.ok, qPrintable(res.error));
        const QJsonDocument d = QJsonDocument::fromJson(res.out);
        QVERIFY(d.isArray());
        QCOMPARE(d.array().size(), 2);
        // find scale 1.25
        bool foundScale = false, foundInactive = false;
        for (const QJsonValue &v : d.array()) {
            const QJsonObject o = v.toObject();
            if (qAbs(o.value("scale").toDouble() - 1.25) < 0.001) foundScale = true;
            if (!o.value("active").toBool(true)) foundInactive = true;
        }
        QVERIFY(foundScale);
        QVERIFY(foundInactive);
    }

    // The answer of a real desktop (KWin 6, one wide HDMI screen), shortened.
    void realAnswerGivesTheWholeScreen() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        const QString screen = "{\"connected\":true,\"currentModeId\":\"10\",\"enabled\":true,\"id\":%1,\"name\":\"%2\","
            "\"pos\":{\"x\":0,\"y\":0},\"preferredModes\":[\"1\"],\"rotation\":1,\"scale\":1,\"type\":6,"
            "\"size\":{\"height\":1200,\"width\":3840},\"sizeMM\":{\"height\":329,\"width\":1053},\"modes\":["
            "{\"id\":\"1\",\"refreshRate\":59.999000549316406,\"size\":{\"height\":1200,\"width\":3840}},"
            "{\"id\":\"10\",\"refreshRate\":119.99800109863281,\"size\":{\"height\":1200,\"width\":3840}},"
            "{\"id\":\"12\",\"refreshRate\":60,\"size\":{\"height\":1080,\"width\":1920}}]}";
        env.insert("OUTPUT", "{\"outputs\":[" + screen.arg("1", "HDMI-A-1") + "," + screen.arg("2", "DP-1") + ","
                             + screen.arg("3", "") + "]}");
        KScreenRunner r(prog, env);
        const auto res = r.run({"-t", "get_outputs"});
        QVERIFY2(res.ok, qPrintable(res.error));
        QList<DisplayOutput> outs;
        QString error;
        QVERIFY(parseOutputs(res.out, &outs, &error));
        QCOMPARE(outs.size(), 2);
        QCOMPARE(outs[0].label(), QStringLiteral("HDMI-A-1"));
        QVERIFY(outs[0].key() != outs[1].key());
        QCOMPARE(outs[0].physicalMm, QSizeF(1053, 329));
        QCOMPARE(outs[0].current.mHz, 119998);
        const NativeChoice best = chooseNative(outs[0]);
        QCOMPARE(best.source, NativeChoice::Flag);
        QCOMPARE(best.resolution, QSize(3840, 1200));
        QCOMPARE(best.mode.mHz, 119998);
        QCOMPARE(ratesAt(outs[0], best.resolution).size(), 2);
    }

    void privateQtVarsDoNotReachTool() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("LD_LIBRARY_PATH", "/private/qt/lib");
        env.insert("QT_PLUGIN_PATH", "/private/qt/plugins");
        env.insert("QML_IMPORT_PATH", "/private/qml");
        env.insert("QML2_IMPORT_PATH", "/private/qml2");
        env.insert("QT_QPA_PLATFORM", "wayland");
        env.insert("OUTPUT", "{\"outputs\":[{\"name\":\"HDMI-1\",\"connected\":true,\"enabled\":true,\"currentModeId\":\"m1\",\"modes\":[{\"id\":\"m1\",\"size\":{\"width\":800,\"height\":600},\"refreshRate\":60.0}]}]}");
        KScreenRunner r(prog, env);
        const auto res = r.run({"-t", "get_outputs"});
        QVERIFY2(res.ok, qPrintable(res.error));
    }

    void scaleWriteHolds() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        const QString initial = "{\"outputs\":[{\"name\":\"HDMI-1\",\"connected\":true,\"enabled\":true,\"scale\":1.0,\"currentModeId\":\"m1\",\"modes\":[{\"id\":\"m1\",\"size\":{\"width\":800,\"height\":600},\"refreshRate\":60.0}]}]}";
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("INITIAL", initial);
        env.insert("STATE", dir.path() + "/state.json");
        env.insert("HOLD_SCALE", "1");
        KScreenRunner r(prog, env);
        const auto res = r.run({"output", "HDMI-1", "scale", "1.25"});
        QVERIFY2(res.ok, qPrintable(res.error));
    }

    void scaleWriteDoesNotHold() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        const QString initial = "{\"outputs\":[{\"name\":\"HDMI-1\",\"connected\":true,\"enabled\":true,\"scale\":1.0,\"currentModeId\":\"m1\",\"modes\":[{\"id\":\"m1\",\"size\":{\"width\":800,\"height\":600},\"refreshRate\":60.0}]}]}";
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("INITIAL", initial);
        env.insert("STATE", dir.path() + "/state.json");
        KScreenRunner r(prog, env);
        const auto res = r.run({"output", "HDMI-1", "scale", "1.25"});
        QVERIFY(!res.ok);
        QVERIFY(!res.error.isEmpty());
    }

    void modeWriteDoesNotHold() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        const QString initial = "{\"outputs\":[{\"name\":\"HDMI-1\",\"connected\":true,\"enabled\":true,\"scale\":1.0,\"currentModeId\":\"m1\",\"modes\":[{\"id\":\"m1\",\"size\":{\"width\":800,\"height\":600},\"refreshRate\":60.0},{\"id\":\"m2\",\"size\":{\"width\":800,\"height\":600},\"refreshRate\":120.0}]}]}";
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("INITIAL", initial);
        env.insert("STATE", dir.path() + "/state.json");
        KScreenRunner r(prog, env);
        const auto res = r.run({"output", "HDMI-1", "mode", "800x600@120Hz"});
        QVERIFY(!res.ok);
        QVERIFY(!res.error.isEmpty());
    }

    void timeLimitIsFiveSeconds() {
        QTemporaryDir dir;
        const QString path = dir.path() + "/slow";
        QFile f(path);
        f.open(QIODevice::WriteOnly | QIODevice::Text);
        f.write("#!/bin/sh\nsleep 2\nwhile :; do sleep 1; done\n");
        f.close();
        QFile::setPermissions(path, QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner | QFile::ReadGroup | QFile::ExeGroup | QFile::ReadOther | QFile::ExeOther);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        KScreenRunner r(path, env);
        QElapsedTimer t; t.start();
        const auto res = r.run({"-t", "get_outputs"});
        QVERIFY(!res.ok);
        QVERIFY(t.elapsed() < 6000);
    }

    void unsupportedCommand() {
        QTemporaryDir dir;
        const QString prog = writeScript(dir);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("OUTPUT", "{\"outputs\":[]}");
        KScreenRunner r(prog, env);
        const auto res = r.run({"output", "HDMI-1", "foo", "bar"});
        QVERIFY(!res.ok);
        QVERIFY(!res.error.isEmpty());
    }
};

QTEST_GUILESS_MAIN(TestKScreenRunner)

#include "test_kscreenrunner.moc"

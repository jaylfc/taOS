// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-display: native resolution, best refresh and the saved scale for every
// output. Run `taos-display apply` at session start (sway exec_always); the bar
// does the same on monitor hotplug and owns the "Keep this setting?" dialog.
//
//   taos-display apply [--now]     apply the saved settings; --now also applies a
//                                  first-run mode change at once (verified, undone
//                                  if it does not hold) instead of leaving it to the bar
//   taos-display status [--json]   what each output has, offers and would get
//   taos-display scale OUTPUT PERCENT
//   taos-display watch             apply on every monitor event (when there is no bar)
//   taos-display attach OUTPUT     mark OUTPUT as attached (remote engine owns it)
//   taos-display detach [OUTPUT]   remove attached state (all if no OUTPUT given)
//   taos-display attached          show attached state as JSON
#include <QCoreApplication>
#include <QTextStream>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QDir>
#include <QFile>

#include "displaycontroller.h"
#include "outputwatcher.h"

static int usage() {
    fprintf(stderr, "usage: taos-display apply [--now] | status [--json] | scale OUTPUT PERCENT | watch | attach OUTPUT | detach [OUTPUT] | attached\n");
    return 2;
}

static int printReport(const DisplayController::ApplyReport &r) {
    QTextStream out(stdout);
    for (const QString &s : r.changed) out << "changed: " << s << "\n";
    for (const QString &s : r.deferred) out << "left for the bar: " << s << "\n";
    for (const QString &s : r.reverted) out << "went back: " << s << "\n";
    for (const QString &s : r.errors) fprintf(stderr, "taos-display: %s\n", qPrintable(s));
    return r.errors.isEmpty() ? 0 : 1;
}

static QString attachedFilePath() {
    const QString runtimeDir = qEnvironmentVariable("XDG_RUNTIME_DIR");
    if (runtimeDir.isEmpty()) return QString();
    return runtimeDir + QStringLiteral("/taos/attached");
}

static QStringList readAttachedOutputs() {
    const QString path = attachedFilePath();
    if (path.isEmpty()) return {};
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) return {};
    QStringList result;
    while (!f.atEnd()) {
        QString line = QString::fromUtf8(f.readLine()).trimmed();
        if (!line.isEmpty()) result << line;
    }
    return result;
}

static bool writeAttachedOutputs(const QStringList &outputs) {
    const QString path = attachedFilePath();
    if (path.isEmpty()) return false;
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly | QIODevice::Truncate)) return false;
    for (const QString &o : outputs) {
        f.write((o + "\n").toUtf8());
    }
    return true;
}

static int cmdAttached() {
    const QStringList attached = readAttachedOutputs();
    QJsonObject root;
    root["attached"] = QJsonArray::fromStringList(attached);
    QTextStream out(stdout);
    out << QJsonDocument(root).toJson(QJsonDocument::Indented) << "\n";
    return 0;
}

static int cmdAttach(const QString &output) {
    QStringList attached = readAttachedOutputs();
    if (!attached.contains(output)) {
        attached << output;
        if (!writeAttachedOutputs(attached)) {
            fprintf(stderr, "taos-display: cannot write attached state\n");
            return 1;
        }
    }
    return cmdAttached();
}

static int cmdDetach(const QString &output) {
    QStringList attached = readAttachedOutputs();
    if (output.isEmpty()) {
        attached.clear();
    } else {
        attached.removeAll(output);
    }
    if (!writeAttachedOutputs(attached)) {
        fprintf(stderr, "taos-display: cannot write attached state\n");
        return 1;
    }
    return cmdAttached();
}

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    const QStringList a = app.arguments();
    if (a.size() < 2) return usage();
    SwayMsg sway;
    DisplayController dc(&sway, DisplayConfigFile());
    const QString cmd = a.at(1);
    if (cmd == QLatin1String("apply")) {
        DisplayController::ApplyOptions o;
        if (a.contains(QStringLiteral("--now"))) o.unsaved = DisplayController::ApplyOptions::Immediate;
        return printReport(dc.applyAll(o));
    }
    if (cmd == QLatin1String("status")) {
        if (!dc.refresh()) { fprintf(stderr, "taos-display: %s\n", qPrintable(dc.errorText())); return 1; }
        if (a.contains(QStringLiteral("--json"))) {
            QJsonArray arr;
            for (const DisplayOutput &o : dc.rawOutputs()) {
                const NativeChoice nc = chooseNative(o);
                QJsonObject obj;
                obj["name"] = o.name;
                obj["key"] = o.key();
                obj["label"] = o.label();
                obj["active"] = o.active;
                obj["current_mode"] = o.current.valid() ? QJsonObject{{"width", o.current.width}, {"height", o.current.height}, {"refresh", o.current.mHz}} : QJsonObject();
                obj["scale"] = o.scale;
                obj["native_mode"] = nc.mode.valid() ? QJsonObject{{"width", nc.mode.width}, {"height", nc.mode.height}, {"refresh", nc.mode.mHz}} : QJsonObject();
                obj["native_source"] = nc.source == NativeChoice::Flag ? "flag" : nc.source == NativeChoice::Edid ? "edid" : nc.source == NativeChoice::Current ? "current" : "none";
                obj["recommended_scale"] = recommendedScale(o, nc.resolution.isValid() ? nc.resolution : QSize(o.current.width, o.current.height));
                arr.append(obj);
            }
            QJsonObject root;
            root["outputs"] = arr;
            QTextStream out(stdout);
            out << QJsonDocument(root).toJson(QJsonDocument::Indented) << "\n";
            return 0;
        }
        QTextStream out(stdout);
        for (const DisplayOutput &o : dc.rawOutputs()) {
            const NativeChoice nc = chooseNative(o);
            out << o.name << "  " << o.key() << "\n  now: " << (o.current.valid() ? modeText(o.current) : QStringLiteral("?"))
                << ", scale " << scalePercent(o.scale) << "%\n  native: "
                << (nc.mode.valid() ? modeText(nc.mode) : QStringLiteral("unknown"))
                << (nc.source == NativeChoice::Flag ? " (flagged preferred)" : nc.source == NativeChoice::Edid ? " (EDID preferred)" : nc.source == NativeChoice::Current ? " (current resolution kept: no preferred mode known)" : "")
                << "\n  recommended scale: " << scalePercent(recommendedScale(o, nc.resolution.isValid() ? nc.resolution : QSize(o.current.width, o.current.height))) << "%\n";
        }
        return 0;
    }
    if (cmd == QLatin1String("scale") && a.size() == 4) {
        if (!dc.refresh()) { fprintf(stderr, "taos-display: %s\n", qPrintable(dc.errorText())); return 1; }
        bool ok = false;
        const int pct = a.at(3).toInt(&ok);
        if (!ok || pct < 50 || pct > 400) return usage();
        if (!dc.setScale(a.at(2), pct / 100.0)) { fprintf(stderr, "taos-display: %s\n", qPrintable(dc.errorText())); return 1; }
        return 0;
    }
    if (cmd == QLatin1String("watch")) {
        OutputWatcher w;
        DisplayController::ApplyOptions o;
        o.unsaved = DisplayController::ApplyOptions::Immediate;
        QObject::connect(&w, &OutputWatcher::outputsChanged, &app, [&] { printReport(dc.applyAll(o)); });
        w.start();
        printReport(dc.applyAll(o));
        return app.exec();
    }
    if (cmd == QLatin1String("attach") && a.size() == 3) {
        return cmdAttach(a.at(2));
    }
    if (cmd == QLatin1String("detach")) {
        const QString output = a.size() == 3 ? a.at(2) : QString();
        return cmdDetach(output);
    }
    if (cmd == QLatin1String("attached")) {
        return cmdAttached();
    }
    return usage();
}

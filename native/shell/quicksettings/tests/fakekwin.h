// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFile>
#include <QTimer>

#include "quickswitch.h"

// KWin as the panel's switches meet it: the night light on the bus (read only) and in kwinrc, the screens in their file.
// kscreen-doctor ends well also when it did not understand, as the one of Debian 13 does.
struct FakeKwin {
    QString file;
    bool nightThere = true, night = false, warmAllDay = false, notified = true, deaf = false, knowsRotation = true, answers = true, angry = false;
    int looks = 0, told = 0;
    bool missesOne = false, written = false;   // the first notification is lost
    QStringList writes;   // what was asked of KWin, in order
    void setTurns(const char *word) {
        QFile f(file);
        if (!f.open(QIODevice::WriteOnly)) qFatal("no room for the stand-in's file");
        f.write(QByteArray(R"([{"name":"setups","data":[]},{"name":"outputs","data":[{"connectorName":"HDMI-A-1","autoRotation":"Always"},{"connectorName":"DSI-1","autoRotation":")") + word + R"("}]}])");
    }
    QuickSwitch::Runner runner(QObject *context) {
        using namespace Qt::StringLiterals;
        return [this, context](const QString &program, const QStringList &args, const QuickSwitch::Done &done) {
            QByteArray out;
            if (program != u"busctl"_s) writes << args.join(u' ');
            bool ok = answers;
            if (program == u"busctl"_s) {
                if (args.value(1) == u"emit"_s) { ++told; if (notified) night = written; QTimer::singleShot(0, context, [done] { done(true, {}); }); return; }
                ++looks;
                if (args.last() == u"available"_s) out = nightThere ? "b true\n" : "b false\n";
                else if (args.last() == u"enabled"_s) out = night ? "b true\n" : "b false\n";
                else ok = false;
            } else if (program == u"kwriteconfig6"_s) {
                if (args.contains(u"Mode"_s)) warmAllDay = args.last() == u"Constant"_s;
                // without --notify KWin never hears of it
                else {
                    written = args.last() == u"true"_s;
                    if (args.contains(u"--notify"_s) && notified && !missesOne) night = written;
                }
            } else if (program == u"kscreen-doctor"_s && answers) {
                const QString word = args.value(0).section(u'.', -1);
                if (!knowsRotation) out = "Unable to parse arguments\n";
                else if (!deaf && args.value(0).startsWith(u"output.DSI-1.autoRotatePolicy."_s)) setTurns(word == u"never"_s ? "Never" : "Always");
                if (angry) ok = false;   // took, and still ends badly
            }
            QTimer::singleShot(0, context, [done, ok, out] { done(ok, out); });
        };
    }
};

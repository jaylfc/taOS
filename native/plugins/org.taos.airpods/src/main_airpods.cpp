// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-airpods: the AirPods plugin's engine (`taos-airpods daemon`, started on demand by the plugin host) and
// a command for its settings. Installed inside the plugin folder (~/.local/share/taos/plugins/org.taos.airpods/
// bin/taos-airpods), not on PATH: agents use `taos-plugins state org.taos.airpods` and
// `taos-plugins call org.taos.airpods <action> [value]`.
#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusInterface>
#include <QDBusReply>
#include <QElapsedTimer>
#include <QJsonDocument>
#include <QJsonObject>
#include <QThread>
#include <cstdio>

#include <QDBusVariant>

#include "airpodsservice.h"
#include "dbusutil.h"
#include "pluginsupervisor.h"

namespace {
QString modeLabel(const QString &m) {
    if (m == QLatin1String("off")) return QStringLiteral("Off");
    if (m == QLatin1String("anc")) return QStringLiteral("Noise cancellation");
    if (m == QLatin1String("transparency")) return QStringLiteral("Transparency");
    if (m == QLatin1String("adaptive")) return QStringLiteral("Adaptive");
    return QStringLiteral("Unknown");
}
QString engineName() {
    const QString n = qEnvironmentVariable("TAOS_PLUGIN_BUS_NAME");
    return n.isEmpty() ? PluginApi::engineBusName(QStringLiteral("org.taos.airpods")) : n;
}
const char *kUsage =
    "usage: taos-airpods <command>\n"
    "  status [--json]                      battery, noise control, ear detection and settings\n"
    "  mode off|anc|transparency|adaptive   change noise control (waits for the AirPods to confirm)\n"
    "  conversation on|off                  conversation awareness\n"
    "  auto-pause on|off                    pause media when a pod is taken out\n"
    "  rename <name>                        rename the AirPods (32 bytes at most)\n"
    "  reconnect                            try the AirPods link again after it gave up\n"
    "  daemon                               run the engine (the plugin host starts it for you)\n"
    "exit codes: 0 done, 1 refused or failed, 2 engine not running, 3 no AirPods connected, 64 usage\n";

void out(const QString &s) { fprintf(stdout, "%s\n", qUtf8Printable(s)); fflush(stdout); }
void err(const QString &s) { fprintf(stderr, "taos-airpods: %s\n", qUtf8Printable(s)); }

QVariantMap normalise(const QVariant &v) {
    QVariantMap s;
    const QVariantMap raw = dbusutil::toMap(v);
    for (auto it = raw.cbegin(); it != raw.cend(); ++it) {
        QVariant x = dbusutil::unwrap(it.value());
        if (x.metaType() == QMetaType::fromType<QDBusArgument>()) x = qdbus_cast<QStringList>(x.value<QDBusArgument>());
        s.insert(it.key(), x);
    }
    return s;
}

// GetState. Returns 0, or the exit code to stop with.
int getState(QDBusInterface &engine, QVariantMap *s) {
    const QDBusMessage r = engine.call(QStringLiteral("GetState"));
    if (r.type() == QDBusMessage::ErrorMessage) {
        err(QStringLiteral("the AirPods engine is not running (%1)").arg(r.errorMessage()));
        return 2;
    }
    *s = normalise(r.arguments().value(0));
    return 0;
}

QString pct(const QVariantMap &s, const char *level, const char *charging) {
    const int l = s.value(QLatin1String(level), -1).toInt();
    if (l < 0) return QStringLiteral("unknown");
    return s.value(QLatin1String(charging)).toBool() ? QStringLiteral("%1% charging").arg(l) : QStringLiteral("%1%").arg(l);
}

void printStatus(const QVariantMap &s) {
    out(QStringLiteral("%1 (%2): %3").arg(s.value("name").toString(), s.value("modelName").toString(), s.value("phase").toString()));
    if (s.value("headset").toBool()) out(QStringLiteral("Battery: %1").arg(pct(s, "headsetLevel", "headsetCharging")));
    else out(QStringLiteral("Battery: left %1, right %2, case %3").arg(pct(s, "left", "leftCharging"), pct(s, "right", "rightCharging"), pct(s, "case", "caseCharging")));
    const QStringList modes = s.value("modes").toStringList();
    if (modes.isEmpty()) out(QStringLiteral("Noise control: not on this model"));
    else out(QStringLiteral("Noise control: %1 (can be: %2)").arg(modeLabel(s.value("mode").toString()), modes.join(QStringLiteral(", "))));
    if (s.value("conversationSupported").toBool())
        out(QStringLiteral("Conversation awareness: %1").arg(s.value("conversation").toBool() ? "on" : "off"));
    out(QStringLiteral("Ear: left %1, right %2").arg(s.value("earLeft").toString(), s.value("earRight").toString()));
    out(QStringLiteral("Pause when a pod is taken out: %1").arg(s.value("autoPause").toBool() ? "on" : "off"));
    if (!s.value("error").toString().isEmpty()) out(QStringLiteral("Last problem: %1").arg(s.value("error").toString()));
}

int onOff(const QString &v, bool *on) {
    if (v == QLatin1String("on")) { *on = true; return 0; }
    if (v == QLatin1String("off")) { *on = false; return 0; }
    err(QStringLiteral("say on or off"));
    return 64;
}
}  // namespace

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    const QStringList a = app.arguments().mid(1);
    const QString cmd = a.value(0);
    if (cmd.isEmpty() || cmd == QLatin1String("-h") || cmd == QLatin1String("--help")) {
        fputs(kUsage, cmd.isEmpty() ? stderr : stdout);
        return cmd.isEmpty() ? 64 : 0;
    }

    if (cmd == QLatin1String("daemon")) {
        AirPodsService::Options o;
        o.system = QDBusConnection::systemBus();
        o.session = QDBusConnection::sessionBus();
        if (!o.session.isConnected()) { err(QStringLiteral("no session bus")); return 1; }
        // One engine per session: a second copy has nothing to do (exit 0, so the session does not restart it).
        if (o.session.interface()->isServiceRegistered(engineName())) {
            out(QStringLiteral("The AirPods engine is already running."));
            return 0;
        }
        AirPodsService svc(o);
        QString e;
        if (!svc.start(&e)) { err(e); return 1; }
        return app.exec();
    }

    // Not running yet: ask the plugin host to start it (it runs only for people who installed the plugin).
    QDBusConnection sbus = QDBusConnection::sessionBus();
    if (sbus.isConnected() && !sbus.interface()->isServiceRegistered(engineName())) {
        QDBusInterface host(PluginHostService::service(), PluginHostService::path(), PluginHostService::iface(), sbus);
        host.call(QStringLiteral("Ensure"), QStringLiteral("org.taos.airpods"));
        QElapsedTimer t;
        t.start();
        while (t.elapsed() < 6000 && !sbus.interface()->isServiceRegistered(engineName())) QThread::msleep(100);
    }
    QDBusInterface engine(engineName(), PluginApi::enginePath(), PluginApi::engineInterface(), sbus);
    engine.setTimeout(8000);
    QVariantMap s;
    if (const int rc = getState(engine, &s)) return rc;

    if (cmd == QLatin1String("status")) {
        if (a.contains(QStringLiteral("--json"))) {
            out(QString::fromUtf8(QJsonDocument(QJsonObject::fromVariantMap(s)).toJson(QJsonDocument::Compact)));
            return s.value("present").toBool() ? 0 : 3;
        }
        if (!s.value("present").toBool()) { out(QStringLiteral("No AirPods connected.")); return 3; }
        printStatus(s);
        return 0;
    }
    if (!s.value("present").toBool()) { err(QStringLiteral("no AirPods connected")); return 3; }

    auto invoke = [&](const QString &method, const QVariant &arg) {
        const QDBusMessage r = engine.call(QStringLiteral("Invoke"), method, QVariant::fromValue(QDBusVariant(arg.isValid() ? arg : QVariant(QString()))));
        if (r.type() == QDBusMessage::ErrorMessage) { err(r.errorMessage()); return 1; }
        return 0;
    };

    if (cmd == QLatin1String("mode") && a.size() == 2) {
        if (const int rc = invoke(QStringLiteral("setMode"), a.at(1))) return rc;
        // The AirPods confirm a change by sending it back; the engine says when.
        QElapsedTimer t;
        t.start();
        while (t.elapsed() < 6000) {
            if (const int rc = getState(engine, &s)) return rc;
            if (s.value("pendingMode").toString().isEmpty()) break;
            QThread::msleep(100);
        }
        if (s.value("mode").toString() != a.at(1).toLower() && !(a.at(1) == QLatin1String("noise-cancellation") && s.value("mode") == "anc")) {
            err(s.value("error").toString().isEmpty() ? QStringLiteral("the AirPods did not confirm the change") : s.value("error").toString());
            return 1;
        }
        out(QStringLiteral("Noise control: %1").arg(modeLabel(s.value("mode").toString())));
        return 0;
    }
    if (cmd == QLatin1String("conversation") && a.size() == 2) {
        bool on = false;
        if (const int rc = onOff(a.at(1), &on)) return rc;
        if (const int rc = invoke(QStringLiteral("setConversation"), on)) return rc;
        out(QStringLiteral("Conversation awareness: %1").arg(a.at(1)));
        return 0;
    }
    if (cmd == QLatin1String("auto-pause") && a.size() == 2) {
        bool on = false;
        if (const int rc = onOff(a.at(1), &on)) return rc;
        if (const int rc = invoke(QStringLiteral("setAutoPause"), on)) return rc;
        out(QStringLiteral("Pause when a pod is taken out: %1").arg(a.at(1)));
        return 0;
    }
    if (cmd == QLatin1String("reconnect") && a.size() == 1) {
        if (const int rc = invoke(QStringLiteral("retry"), QVariant())) return rc;
        out(QStringLiteral("Trying the AirPods again"));
        return 0;
    }
    if (cmd == QLatin1String("rename") && a.size() >= 2) {
        const QString name = a.mid(1).join(QLatin1Char(' '));
        if (const int rc = invoke(QStringLiteral("rename"), name)) return rc;
        out(QStringLiteral("Renamed to %1").arg(name));
        return 0;
    }
    fputs(kUsage, stderr);
    return 64;
}

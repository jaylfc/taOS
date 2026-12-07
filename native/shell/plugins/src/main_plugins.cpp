// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-plugins: install, list, switch and remove a person's plugins, talk to a plugin's engine, and run
// the plugin host (`taos-plugins host`, started with the desktop session).
#include <QCoreApplication>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusInterface>
#include <QDBusReply>
#include <QDBusVariant>
#include <QElapsedTimer>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QThread>
#include <cstdio>
#include <unistd.h>

#include "pluginregistry.h"
#include <QDirIterator>
#include "pluginsupervisor.h"

namespace {
const char *kUsage =
    "usage: taos-plugins <command>\n"
    "  list [--json]                     installed plugins, whether each is on, and why one is off\n"
    "  install <folder> [--yes]          install a plugin package for you (shows what it asks for first)\n"
    "  remove <id>                       stop it and delete it and its data\n"
    "  enable <id> | disable <id>        switch a plugin on or off (its data is kept)\n"
    "  state <id> [--json]               what the plugin's engine reports\n"
    "  call <id> <action> [value]        ask the plugin's engine to do one of its declared actions\n"
    "  host                              run the plugin host (normally started with the session)\n"
    "exit codes: 0 done, 1 refused or failed, 2 not installed or not running, 64 usage\n";

void out(const QString &s) { fprintf(stdout, "%s\n", qUtf8Printable(s)); fflush(stdout); }
void err(const QString &s) { fprintf(stderr, "taos-plugins: %s\n", qUtf8Printable(s)); }

QString grantText(const PluginManifest &m) {
    QStringList g;
    for (const QVariant &v : m.grants) g << QStringLiteral("  - %1: %2").arg(v.toMap().value(QStringLiteral("id")).toString(), v.toMap().value(QStringLiteral("why")).toString());
    return g.isEmpty() ? QStringLiteral("  (nothing)") : g.join(QLatin1Char('\n'));
}

qint64 dirSize(const QString &root) {
    qint64 total = 0;
    QDirIterator it(root, QDir::Files | QDir::Hidden | QDir::System, QDirIterator::Subdirectories);
    while (it.hasNext()) { it.next(); total += it.fileInfo().size(); }
    return total;
}

// Through the host when it runs (so an engine is stopped before its files go); straight on the files otherwise.
int viaHost(const QString &method, const QVariantList &args, const std::function<bool(QString *)> &direct) {
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (bus.isConnected() && bus.interface()->isServiceRegistered(PluginHostService::service())) {
        QDBusInterface host(PluginHostService::service(), PluginHostService::path(), PluginHostService::iface(), bus);
        const QDBusMessage r = host.callWithArgumentList(QDBus::Block, method, args);
        if (r.type() == QDBusMessage::ErrorMessage) { err(r.errorMessage()); return 1; }
        return 0;
    }
    QString e;
    if (!direct(&e)) { err(e); return 1; }
    return 0;
}

// The engine of `id`, started through the host when needed. 0 when it answers.
int engineUp(const QString &id) {
    QDBusConnection bus = QDBusConnection::sessionBus();
    if (!bus.isConnected()) { err(QStringLiteral("no session bus")); return 2; }
    const QString name = PluginApi::engineBusName(id);
    if (bus.interface()->isServiceRegistered(name)) return 0;
    QDBusInterface host(PluginHostService::service(), PluginHostService::path(), PluginHostService::iface(), bus);
    const QDBusMessage r = host.call(QStringLiteral("Ensure"), id);
    if (r.type() == QDBusMessage::ErrorMessage) {
        err(r.errorName().endsWith(QLatin1String("ServiceUnknown")) ? QStringLiteral("the plugin host is not running") : r.errorMessage());
        return 2;
    }
    QElapsedTimer t;
    t.start();
    while (t.elapsed() < 8000) {
        if (bus.interface()->isServiceRegistered(name)) return 0;
        QThread::msleep(100);
    }
    err(QStringLiteral("%1 did not start").arg(id));
    return 2;
}
}  // namespace

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    QStringList a = app.arguments().mid(1);
    const QString cmd = a.value(0);
    if (cmd.isEmpty() || cmd == QLatin1String("-h") || cmd == QLatin1String("--help")) {
        fputs(kUsage, cmd.isEmpty() ? stderr : stdout);
        return cmd.isEmpty() ? 64 : 0;
    }
    const bool json = a.removeAll(QStringLiteral("--json")) > 0, yes = a.removeAll(QStringLiteral("--yes")) > 0;
    PluginRegistry reg;

    if (cmd == QLatin1String("host")) {
        QDBusConnection bus = QDBusConnection::sessionBus();
        if (!bus.isConnected()) { err(QStringLiteral("no session bus")); return 1; }
        if (bus.interface()->isServiceRegistered(PluginHostService::service())) { out(QStringLiteral("The plugin host is already running.")); return 0; }
        reg.watch();
        PluginSupervisor sup(&reg, PluginSupervisor::Options());
        PluginHostService svc(&reg, &sup);
        QString e;
        if (!svc.start(bus, &e)) { err(e); return 1; }
        return app.exec();
    }
    if (cmd == QLatin1String("list")) {
        QJsonArray arr;
        for (const PluginRegistry::Entry &e : reg.entries()) {
            const PluginManifest &m = e.manifest;
            if (json) {
                arr.append(QJsonObject{{QStringLiteral("id"), e.id}, {QStringLiteral("name"), m.name}, {QStringLiteral("version"), m.version},
                                       {QStringLiteral("taos_api"), m.taosApi}, {QStringLiteral("enabled"), e.enabled},
                                       {QStringLiteral("extends"), QJsonArray::fromStringList(m.extends)}, {QStringLiteral("notice"), e.notice},
                                       {QStringLiteral("signature"), m.signature}});
            } else {
                out(QStringLiteral("%1  %2 %3  %4%5").arg(e.id, m.name, m.version, e.enabled ? QStringLiteral("on") : QStringLiteral("off"),
                                                          e.notice.isEmpty() ? QString() : QStringLiteral("  (") + e.notice + QLatin1Char(')')));
            }
        }
        if (json) out(QString::fromUtf8(QJsonDocument(arr).toJson(QJsonDocument::Compact)));
        else if (reg.entries().isEmpty()) out(QStringLiteral("No plugins installed."));
        return 0;
    }
    if (cmd == QLatin1String("offers")) {
        QJsonArray arr;
        for (const QString &dir : PluginApi::systemPackageDirs()) {
            QDir d(dir);
            if (!d.exists()) continue;
            for (const QFileInfo &fi : d.entryInfoList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name)) {
                const PluginManifest m = PluginManifest::load(fi.absoluteFilePath());
                if (!m.valid() || !m.hasPoint(QStringLiteral("audio.device"))) continue;
                const bool installed = reg.find(m.id) != nullptr;
                if (json) {
                    QJsonObject o;
                    o[QStringLiteral("id")] = m.id;
                    o[QStringLiteral("pluginId")] = m.id;
                    o[QStringLiteral("name")] = m.name;
                    o[QStringLiteral("version")] = m.version;
                    o[QStringLiteral("size")] = dirSize(fi.absoluteFilePath());
                    o[QStringLiteral("sizeBytes")] = dirSize(fi.absoluteFilePath());
                    o[QStringLiteral("grants")] = QJsonArray::fromVariantList(m.grants);
                    o[QStringLiteral("installed")] = installed;
                    o[QStringLiteral("packageDir")] = fi.absoluteFilePath();
                    arr.append(o);
                } else {
                    out(QStringLiteral("%1  %2 %3  %4  (%5 bytes)%6").arg(m.id, m.name, m.version,
                        installed ? QStringLiteral("installed") : QStringLiteral("offered"),
                        QString::number(dirSize(fi.absoluteFilePath())),
                        m.grants.isEmpty() ? QString() : QStringLiteral("  asks: ") + m.grants.first().toMap().value(QStringLiteral("id")).toString()));
                }
            }
        }
        if (json) out(QString::fromUtf8(QJsonDocument(arr).toJson(QJsonDocument::Compact)));
        else if (arr.isEmpty()) out(QStringLiteral("No plugin packages offered."));
        return 0;
    }
    const QString target = a.value(1);
    if (target.isEmpty()) { fputs(kUsage, stderr); return 64; }

    if (cmd == QLatin1String("install") && a.size() == 2) {
        // Until plugin signing, sandboxed grants, a filtered bus, bus-name ownership checks and caller
        // checks exist, only plugins that come with taOS can be installed.
        if (!PluginApi::isFirstParty(target)) {
            err(QStringLiteral("not installed: only plugins that come with taOS (in %1) can be installed for now; plugins from elsewhere wait for plugin signing and sandboxing")
                    .arg(PluginApi::systemPackageDirs().join(QStringLiteral(", "))));
            return 1;
        }
        const PluginManifest m = PluginManifest::load(target);
        if (!m.valid()) { err(QStringLiteral("not installed: ") + m.errors.join(QStringLiteral("; "))); return 1; }
        out(QStringLiteral("%1 %2 (%3), for you only").arg(m.name, m.version, m.id));
        out(QStringLiteral("Adds to: %1").arg(m.extends.join(QStringLiteral(", "))));
        out(QStringLiteral("Asks for (not yet enforced by a sandbox):\n%1").arg(grantText(m)));
        out(QStringLiteral("Signed: no (plugin signing does not exist yet)"));
        bool ok = yes;
        if (!ok && isatty(0)) {
            fputs("Install it? [y/N] ", stdout);
            fflush(stdout);
            char buf[16] = {};
            ok = fgets(buf, sizeof buf, stdin) && (buf[0] == 'y' || buf[0] == 'Y');
        } else if (!ok) {
            err(QStringLiteral("not installed: check what it asks for above, then run again with --yes"));
            return 1;
        }
        if (!ok) return 1;
        QString e;
        if (!reg.install(target, &e)) { err(e); return 1; }
        out(QStringLiteral("Installed %1.").arg(m.name));
        return 0;
    }
    if (!PluginApi::validId(target)) { err(QStringLiteral("\"%1\" is not a plugin id").arg(target)); return 64; }
    const PluginRegistry::Entry *entry = reg.find(target);
    if (!entry) { err(QStringLiteral("%1 is not installed").arg(target)); return 2; }

    if (cmd == QLatin1String("remove") && a.size() == 2) {
        const int rc = viaHost(QStringLiteral("Remove"), {target}, [&](QString *e) { return reg.remove(target, e); });
        if (!rc) out(QStringLiteral("Removed %1 and its data.").arg(target));
        return rc;
    }
    if ((cmd == QLatin1String("enable") || cmd == QLatin1String("disable")) && a.size() == 2) {
        const bool on = cmd == QLatin1String("enable");
        const int rc = viaHost(QStringLiteral("SetEnabled"), {target, on}, [&](QString *e) { return reg.setEnabled(target, on, e); });
        if (rc) return rc;
        reg.reload();
        const PluginRegistry::Entry *now = reg.find(target);
        if (on && now && !now->enabled) { err(now->notice); return 1; }
        out(QStringLiteral("%1 is %2.").arg(target, on ? QStringLiteral("on") : QStringLiteral("off")));
        return 0;
    }
    if (!entry->enabled) { err(entry->notice.isEmpty() ? QStringLiteral("%1 is switched off").arg(target) : entry->notice); return 1; }
    QDBusInterface engine(PluginApi::engineBusName(target), PluginApi::enginePath(), PluginApi::engineInterface(), QDBusConnection::sessionBus());

    if (cmd == QLatin1String("state") && a.size() == 2) {
        if (const int rc = engineUp(target)) return rc;
        const QDBusMessage r = engine.call(QStringLiteral("GetState"));
        if (r.type() == QDBusMessage::ErrorMessage) { err(r.errorMessage()); return 1; }
        QVariantMap s = qdbus_cast<QVariantMap>(r.arguments().value(0));
        QJsonObject o;
        for (auto it = s.cbegin(); it != s.cend(); ++it) {
            QVariant v = it.value();
            if (v.metaType() == QMetaType::fromType<QDBusVariant>()) v = v.value<QDBusVariant>().variant();
            if (v.metaType() == QMetaType::fromType<QDBusArgument>()) v = qdbus_cast<QStringList>(v.value<QDBusArgument>());
            o.insert(it.key(), QJsonValue::fromVariant(v));
        }
        if (json) out(QString::fromUtf8(QJsonDocument(o).toJson(QJsonDocument::Compact)));
        else for (auto it = o.begin(); it != o.end(); ++it) out(QStringLiteral("%1: %2").arg(it.key(), it.value().toVariant().toString()));
        return 0;
    }
    if (cmd == QLatin1String("call") && (a.size() == 3 || a.size() == 4)) {
        const QString action = a.at(2);
        if (!entry->manifest.actions.contains(action)) {
            err(QStringLiteral("%1 has no action \"%2\"; it has: %3").arg(target, action, entry->manifest.actions.keys().join(QStringLiteral(", "))));
            return 64;
        }
        const QString type = entry->manifest.actions.value(action).toString(), raw = a.value(3);
        QVariant v = type == QLatin1String("b") ? QVariant(raw == QLatin1String("on") || raw == QLatin1String("true") || raw == QLatin1String("1"))
                   : type == QLatin1String("i") ? QVariant(raw.toInt()) : QVariant(raw);
        if (const int rc = engineUp(target)) return rc;
        const QDBusMessage r = engine.call(QStringLiteral("Invoke"), action, QVariant::fromValue(QDBusVariant(v)));
        if (r.type() == QDBusMessage::ErrorMessage) { err(r.errorMessage()); return 1; }
        out(QStringLiteral("%1: %2 done").arg(target, action));
        return 0;
    }
    fputs(kUsage, stderr);
    return 64;
}

// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-bluetooth: list, pair, connect, disconnect and forget Bluetooth devices. The same BlueZ
// client the bar and Settings use, so an agent does exactly what the menus do.
#include <QCoreApplication>
#include <QDBusConnection>
#include <QEventLoop>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTimer>
#include <cstdio>
#include <functional>
#include <unistd.h>

#include "bluezclient.h"

namespace {
const char *kUsage =
    "usage: taos-bluetooth <command>\n"
    "  list [--nearby] [--seconds N] [--json]   paired devices (and nearby ones, after looking for N seconds)\n"
    "  pair <device> [--yes] [--pin CODE]       pair, trust and connect; --yes accepts the pairing code shown\n"
    "  connect <device>                         connect (reconnect) a paired device\n"
    "  disconnect <device>\n"
    "  forget <device>\n"
    "<device> is an address (AA:BB:CC:DD:EE:FF), a name, or a BlueZ object path.\n"
    "exit codes: 0 done, 1 failed or refused, 2 Bluetooth not available, 64 usage\n";

void out(const QString &s) { fprintf(stdout, "%s\n", qUtf8Printable(s)); fflush(stdout); }
void err(const QString &s) { fprintf(stderr, "taos-bluetooth: %s\n", qUtf8Printable(s)); }
QString clean(QString s);

// Runs the event loop until `done` says so or the time is up. True if done.
bool waitFor(const std::function<bool()> &done, int ms) {
    QEventLoop loop;
    QTimer tick, limit;
    QObject::connect(&tick, &QTimer::timeout, &loop, [&] { if (done()) loop.quit(); });
    QObject::connect(&limit, &QTimer::timeout, &loop, &QEventLoop::quit);
    tick.start(25);
    limit.setSingleShot(true);
    limit.start(ms);
    if (!done()) loop.exec();
    return done();
}

QString spaced(const QString &code) { return code.size() == 6 ? code.left(3) + QLatin1Char(' ') + code.mid(3) : code; }

struct Cli {
    BluezClient &bt;
    QString find(const QString &spec, QString *why) const {
        BtModel *m = bt.devices();
        QStringList byName;
        for (int i = 0; i < m->rowCount(); ++i) {
            const QModelIndex x = m->index(i);
            const QString path = x.data(BtModel::PathRole).toString();
            if (path == spec || x.data(BtModel::AddressRole).toString().compare(spec, Qt::CaseInsensitive) == 0) return path;
            if (x.data(BtModel::NameRole).toString().compare(spec, Qt::CaseInsensitive) == 0) byName << path;
        }
        if (byName.size() == 1) return byName.first();
        *why = byName.isEmpty() ? QStringLiteral("No Bluetooth device matches \"%1\".").arg(spec)
                                : QStringLiteral("Several devices are called \"%1\": use the address.").arg(spec);
        return {};
    }
    const BtEntry *entry(const QString &path) const { return bt.devices()->entry(path); }
};

QJsonObject toJson(const BtEntry &e) {
    QJsonObject o;
    o[QStringLiteral("path")] = e.path;
    o[QStringLiteral("address")] = e.address;
    o[QStringLiteral("name")] = clean(e.name);
    o[QStringLiteral("paired")] = e.paired;
    o[QStringLiteral("connected")] = e.connected;
    o[QStringLiteral("battery")] = e.battery >= 0 ? QJsonValue(e.battery) : QJsonValue();
    o[QStringLiteral("audio")] = e.isAudio();
    // Offered plugin for this device, if any (null when none).
    // Reuse BluezClient? toJson only has entry; compute via manifest scan not here. Instead store offer in? BtEntry has no offer serialized? It does now.
    if (!e.offer.isEmpty()) o[QStringLiteral("offer")] = QJsonValue::fromVariant(e.offer);
    else o[QStringLiteral("offer")] = QJsonValue::Null;
    return o;
}

QString line(const BtEntry &e) {
    QStringList p;
    p << (e.paired ? QStringLiteral("paired") : QStringLiteral("nearby, not paired"));
    if (e.paired) p << (e.connected ? QStringLiteral("connected") : QStringLiteral("not connected"));
    if (e.battery >= 0) p << QStringLiteral("battery %1%").arg(e.battery);
    if (e.isAudio()) p << QStringLiteral("audio");
    return QStringLiteral("%1  %2  (%3)").arg(e.address, clean(e.name), p.join(QStringLiteral(", ")));
}

// Strips control characters (and so terminal escapes) from a name a device chose for itself.
QString clean(QString s) {
    for (QChar &c : s) if (c.category() == QChar::Other_Control || c.category() == QChar::Other_Format) c = QLatin1Char(' ');
    return s.simplified();
}

// Answers a pairing question: --yes, --pin, a person at a terminal, or no. Only the device being paired
// (`target`) is ever answered yes; any other device that asks while the agent is up is refused.
void answer(BluezClient &bt, bool yes, const QString &pin, const QString &target) {
    const QString dev = clean(bt.requestDevice()), code = bt.requestCode();
    if (target.isEmpty() || bt.requestPath() != target) {
        err(QStringLiteral("Refused a pairing request from %1: it is not the device being paired.").arg(dev));
        bt.respond(false);
        return;
    }
    switch (bt.requestKind()) {
    case BluezAgent::DisplayPasskey:
    case BluezAgent::DisplayPin:
        out(QStringLiteral("Type %1 on %2, then press Enter on it.").arg(code, dev));
        return;
    case BluezAgent::Pin:
    case BluezAgent::Passkey: {
        QString value = pin;
        if (value.isEmpty() && isatty(0)) {
            fprintf(stdout, "Code for %s: ", qUtf8Printable(dev));
            fflush(stdout);
            char buf[64] = {};
            if (fgets(buf, sizeof buf, stdin)) value = QString::fromUtf8(buf).trimmed();
        }
        if (value.isEmpty()) err(QStringLiteral("%1 needs a code: run again with --pin CODE.").arg(dev));
        bt.respond(!value.isEmpty(), value);
        return;
    }
    case BluezAgent::Confirm:
    case BluezAgent::Authorize: {
        // --yes accepts only a code that has just been printed, for the device that was named.
        const bool confirm = bt.requestKind() == BluezAgent::Confirm;
        if (confirm) out(QStringLiteral("Pairing code for %1: %2").arg(dev, spaced(code)));
        bool ok = yes;
        if (!ok && isatty(0)) {
            fprintf(stdout, confirm ? "Does %s show the same code? [y/N] " : "Allow %s to connect? [y/N] ", qUtf8Printable(dev));
            fflush(stdout);
            char buf[16] = {};
            ok = fgets(buf, sizeof buf, stdin) && (buf[0] == 'y' || buf[0] == 'Y');
        } else if (!ok) {
            err(confirm ? QStringLiteral("Not paired: check that %1 shows %2, then run again with --yes.").arg(dev, spaced(code))
                        : QStringLiteral("Not paired: run again with --yes to allow %1.").arg(dev));
        }
        bt.respond(ok);
        return;
    }
    }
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
    auto flag = [&](const char *f) { return a.removeAll(QLatin1String(f)) > 0; };
    auto option = [&](const char *f) {
        const int i = a.indexOf(QLatin1String(f));
        if (i < 0 || i + 1 >= a.size()) return QString();
        const QString v = a.at(i + 1);
        a.remove(i, 2);
        return v;
    };
    const bool json = flag("--json"), nearby = flag("--nearby"), yes = flag("--yes");
    const QString pin = option("--pin"), secs = option("--seconds");

    BluezClient bt(QDBusConnection::systemBus());
    bool answered = false;
    QObject::connect(&bt, &BluezClient::changed, &app, [&] { answered = true; });
    bt.start();
    waitFor([&] { return answered; }, 8000);
    if (!bt.available() || !bt.adapterPresent()) { err(bt.message().isEmpty() ? QStringLiteral("Bluetooth is not available") : bt.message()); return 2; }
    Cli cli{bt};

    if (cmd == QLatin1String("list")) {
        if (nearby) {
            if (!bt.powered()) { err(bt.message()); return 2; }
            bt.setScan(true);
            waitFor([] { return false; }, (secs.isEmpty() ? 8 : qBound(1, secs.toInt(), 120)) * 1000);
            bt.setScan(false);
        }
        QJsonArray arr;
        BtModel *m = bt.devices();
        for (int i = 0; i < m->rowCount(); ++i) {
            const BtEntry *e = m->entry(m->index(i).data(BtModel::PathRole).toString());
            if (!e || (!e->paired && (!nearby || !e->hasName))) continue;
            if (json) arr.append(toJson(*e));
            else out(line(*e));
        }
        if (json) out(QString::fromUtf8(QJsonDocument(arr).toJson(QJsonDocument::Compact)));
        waitFor([] { return false; }, nearby ? 200 : 0);  // let the stop-looking call go out
        return 0;
    }

    const QString spec = a.value(1);
    if (spec.isEmpty() || a.size() != 2) { fputs(kUsage, stderr); return 64; }
    QString why;

    if (cmd == QLatin1String("pair")) {
        if (!bt.powered()) { err(bt.message()); return 2; }
        bt.setActive(true);  // answer pairing questions, and look for the device
        QString path;
        QObject::connect(&bt, &BluezClient::requestChanged, &app, [&] { if (bt.requestKind()) answer(bt, yes, pin, path); });
        waitFor([&] { QString w; path = cli.find(spec, &w); why = w; return !path.isEmpty(); }, 20000);
        int rc = 1;
        if (path.isEmpty()) {
            err(why + QStringLiteral(" Is it in pairing mode and close by?"));
        } else {
            const BtEntry *e = cli.entry(path);
            const QString name = clean(e ? e->name : spec);
            if (e && e->paired) bt.connectDevice(path);
            else bt.pair(path);
            waitFor([&] { const BtEntry *x = cli.entry(path); return !bt.errorText().isEmpty() || (x && x->paired && x->connected && !x->busy); }, 120000);
            const BtEntry *x = cli.entry(path);
            if (x && x->paired && x->connected) { out(QStringLiteral("Paired and connected: %1").arg(name)); rc = 0; }
            else err(bt.errorText().isEmpty() ? QStringLiteral("Pairing with %1 did not finish.").arg(name) : bt.errorText());
        }
        bt.setActive(false);
        waitFor([] { return false; }, 300);  // the agent is unregistered before the program ends
        return rc;
    }

    const QString path = cli.find(spec, &why);
    if (path.isEmpty()) { err(why); return 1; }
    const QString name = clean(cli.entry(path)->name);
    if (cmd == QLatin1String("connect")) {
        bt.connectDevice(path);
        waitFor([&] { const BtEntry *x = cli.entry(path); return !bt.errorText().isEmpty() || (x && x->connected && !x->busy); }, 45000);
        if (!cli.entry(path) || !cli.entry(path)->connected) { err(bt.errorText().isEmpty() ? QStringLiteral("Could not connect %1.").arg(name) : bt.errorText()); return 1; }
        out(QStringLiteral("Connected: %1").arg(name));
        return 0;
    }
    if (cmd == QLatin1String("disconnect")) {
        bt.disconnectDevice(path);
        waitFor([&] { const BtEntry *x = cli.entry(path); return !bt.errorText().isEmpty() || (x && !x->connected && !x->busy); }, 20000);
        if (cli.entry(path) && cli.entry(path)->connected) { err(bt.errorText().isEmpty() ? QStringLiteral("Could not disconnect %1.").arg(name) : bt.errorText()); return 1; }
        out(QStringLiteral("Disconnected: %1").arg(name));
        return 0;
    }
    if (cmd == QLatin1String("forget")) {
        bt.forget(path);
        waitFor([&] { return !bt.errorText().isEmpty() || !cli.entry(path); }, 20000);
        if (cli.entry(path)) { err(bt.errorText().isEmpty() ? QStringLiteral("Could not forget %1.").arg(name) : bt.errorText()); return 1; }
        out(QStringLiteral("Forgot: %1").arg(name));
        return 0;
    }
    fputs(kUsage, stderr);
    return 64;
}

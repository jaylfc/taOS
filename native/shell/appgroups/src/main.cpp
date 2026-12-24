// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-appgroups: app groups and the desktop apps installed in them, on the command line. Everything the Store does,
// an agent can do here. Every command takes --json (one JSON object on stdout; install and group create also stream
// one {"event":...} object per line before the final {"ok":...} line).
//
// Exit codes: 0 ok, 1 failed, 2 usage, 3 not found, 4 incus unavailable or not allowed, 5 refused (invalid manifest,
// unsupported machine, policy), 6 an install step failed, 7 conflict (already exists), 8 no desktop session, 9 target not available yet, 10 needs the person's own confirmation in the Store (a licence, or an unverified update).
#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTextStream>

#include "appgroups.h"

using namespace Qt::StringLiterals;
using namespace TaosAppGroups;

namespace {

void out(const QString &s) { QTextStream(stdout) << s << '\n'; }

QString usage()
{
    return uR"(usage: taos-appgroups <command> [--json]
  ensure-default                 create the default app group ("My apps") if it is missing
  groups                         list your app groups
  group create <name> [--display-name TEXT]
                                 create another app group (its own container and grant set)
  catalog                        apps that can be installed
  list [--available]             installed apps (and what else could be installed)
  install <app-id> [--target T]  install an app; T is group:<name> (default: the group the app suggests, made if missing,
                                 else group:default), host or worker:<name>
                                 (host and worker are not available yet; --accept-host-warning is carried for the Store).
                                 Apps with a proprietary licence are accepted by the person in the Store, which hands
                                 this command a single-use confirmation (environment TAOS_OWNER_NONCE). Without a valid
                                 one the command exits 10 and says what the person must accept; no flag can stand in.
  placement set <app-id> [--gpu <pci address> ...|auto] [--memory <12GiB>|none|default]
                                 which CUDA cards an app may use (repeat --gpu for several; default: the NVIDIA card
                                 with the most video memory) and a memory cap for its group (a new group has 8GiB);
                                 applied to the group at once
  placement get [<app-id>] | clear <app-id>
                                 without an app: every stored setting and this computer's NVIDIA cards (pci, uuid)
  move <app-id> --to group:<name> move an installed app and its data to another group (refused while it runs);
                                 the old data is kept as a dated backup until you delete it
  open-url [--from <group>] <url> open a link the way the desktop would: web links in the chosen browser, sign-in
                                 callbacks back to the app that registered their scheme; nothing else
  browser get | set <app-id>|host [--group G] | clear [--group G]
                                 the browser links open in (for everything, or for one group)
  licence accept <app-id>        record the person's acceptance for an app installed before licences were recorded
                                 (needs the Store's single-use confirmation, like install)
  icon set <app-id> <file>       use your own icon for an app (PNG or SVG); it is never replaced
  icon clear <app-id>            go back to the app's own icon
  backups                        data backups left behind by moves
  backups delete <app-id> <stamp> delete one backup
  update <app-id> [--check]      look for (--check) or install a newer version of an app; a newer version that only the
                                 publisher's own feed vouches for shows what was and was not verified and needs the
                                 person's confirmation from the Store (exit 10 without it)
  remove <app-id> [--purge-data] remove an app; its data is kept unless --purge-data
  run <app-id> [args...]         show the app in the current desktop session
  devices prune [--force]        list session socket devices (wl-*, pa-*) whose socket is not visible from here; they are
                                 removed only with --force (a launch never removes a device it cannot prove is its own)
  launchers sync                 rewrite the launcher entries of installed apps
  health                         session-start check: verify every app group's session sockets, re-apply the ones a
                                 reboot took (Wayland and, when granted, audio)
  status                         containers, grants and devices
exit codes: 0 ok, 1 failed, 2 usage, 3 not found, 4 incus unavailable, 5 refused, 6 install step failed,
            7 conflict, 8 no desktop session, 9 target not available yet, 10 needs the person's confirmation)"_s;
}

// "0000:01:00.0, 0000:02:00.0", or "auto" when no card is named
QString cardsText(const QJsonValue &gpus)
{
    QStringList l;
    for (const QJsonValue &v : gpus.toArray())
        l << v.toString();
    return l.isEmpty() ? u"auto"_s : l.join(u", "_s);
}

QString line(const QJsonObject &o) { return QString::fromUtf8(QJsonDocument(o).toJson(QJsonDocument::Compact)); }

int finish(const Result &r, bool json, const std::function<QString(const QJsonObject &)> &text)
{
    if (json) {
        QJsonObject o = r.data;
        o[u"event"_s] = u"done"_s;
        o[u"ok"_s] = r.ok;
        if (!r.ok) {
            o[u"error"_s] = r.error;
            o[u"code"_s] = r.exit;
        }
        out(line(o));
    } else if (r.ok) {
        const QString t = text(r.data);
        if (!t.isEmpty())
            out(t);
    } else {
        QTextStream(stderr) << "taos-appgroups: " << r.error << '\n';
    }
    return r.ok ? 0 : r.exit;
}

} // namespace

int main(int argc, char *argv[])
{
    QCoreApplication app(argc, argv);
    QStringList a = app.arguments().mid(1);
    bool json = false, available = false, purge = false, acceptHost = false;
    QString target, to, displayName, acceptLicence, fromGroup, memoryOpt;
    QStringList gpuOpts;
    bool check = false, groupGiven = false, force = false;
    QString group = QString::fromLatin1(kDefaultGroup);
    QStringList pos, rest;
    bool afterRun = false;
    for (int i = 0; i < a.size(); ++i) {
        const QString &s = a[i];
        if (afterRun) {
            rest << s;
        } else if (s == u"--json"_s) {
            json = true;
        } else if (s == u"--available"_s) {
            available = true;
        } else if (s == u"--purge-data"_s) {
            purge = true;
        } else if (s == u"--accept-host-warning"_s) {
            acceptHost = true;
        } else if (s == u"--from"_s && i + 1 < a.size()) {
            fromGroup = a[++i];
        } else if (s == u"--gpu"_s && i + 1 < a.size()) {
            gpuOpts << a[++i];   // repeated for several cards
        } else if (s == u"--memory"_s && i + 1 < a.size()) {
            memoryOpt = a[++i];
        } else if (s == u"--force"_s) {
            force = true;
        } else if (s == u"--check"_s) {
            check = true;
        } else if (s == u"--to"_s && i + 1 < a.size()) {
            to = a[++i];
        } else if (s == u"--display-name"_s && i + 1 < a.size()) {
            displayName = a[++i];
        } else if (s == u"--accept-licence"_s && i + 1 < a.size()) {
            acceptLicence = a[++i];
        } else if (s == u"--accepted-by"_s && i + 1 < a.size()) {
            ++i;   // accepted and ignored: who accepted is taken from the Store's confirmation, never from text
        } else if (s == u"--target"_s && i + 1 < a.size()) {
            target = a[++i];
        } else if (s == u"--group"_s && i + 1 < a.size()) {
            group = a[++i];
            groupGiven = true;
        } else if (s == u"--help"_s || s == u"-h"_s) {
            out(usage());
            return 0;
        } else {
            pos << s;
            if (pos.size() == 2 && pos[0] == u"run"_s)
                afterRun = true;
        }
    }
    if (pos.isEmpty()) {
        QTextStream(stderr) << usage() << '\n';
        return ExitUsage;
    }
    // The person's confirmation, handed over by the Store for this one command. It is read from the environment (not
    // the argument list, which other programs can list) and is useless without the Store's socket vouching for it.
    const QString ownerNonce = qEnvironmentVariable("TAOS_OWNER_NONCE");
    qunsetenv("TAOS_OWNER_NONCE");
    Engine e;
    const Progress prog = [json](const QJsonObject &ev) {
        if (json) {
            out(line(ev));
        } else if (ev.value(u"event"_s).toString() == u"step"_s) {
            out(u"[%1/%2] %3"_s.arg(ev.value(u"n"_s).toInt()).arg(ev.value(u"of"_s).toInt()).arg(ev.value(u"text"_s).toString()));
        }
    };
    const QString cmd = pos[0];
    if (cmd == u"ensure-default"_s)
        return finish(e.ensureDefault(prog), json, [](const QJsonObject &d) {
            return u"%1 is ready (container %2)"_s.arg(d.value(u"display_name"_s).toString(), d.value(u"container"_s).toString());
        });
    if (cmd == u"groups"_s)
        return finish(e.groups(), json, [](const QJsonObject &d) {
            QStringList l;
            for (const QJsonValue &v : d.value(u"groups"_s).toArray()) {
                const QJsonObject g = v.toObject();
                l << u"%1\t%2\t%3\t%4 apps"_s.arg(g.value(u"name"_s).toString(), g.value(u"display_name"_s).toString(),
                                                g.value(u"state"_s).toString()).arg(g.value(u"apps"_s).toArray().size());
            }
            return l.isEmpty() ? u"no app groups yet (taos-appgroups ensure-default)"_s : l.join(u'\n');
        });
    if (cmd == u"group"_s && pos.value(1) == u"create"_s && pos.size() == 3)
        return finish(e.groupCreate(pos[2], prog, displayName), json, [](const QJsonObject &d) { return u"created group %1"_s.arg(d.value(u"group"_s).toString()); });
    if (cmd == u"catalog"_s)
        return finish(e.catalog(), json, [](const QJsonObject &d) {
            QStringList l;
            for (const QJsonValue &v : d.value(u"apps"_s).toArray())
                l << u"%1\t%2"_s.arg(v.toObject().value(u"id"_s).toString(), v.toObject().value(u"name"_s).toString());
            return l.join(u'\n');
        });
    if (cmd == u"list"_s)
        return finish(e.list(available), json, [](const QJsonObject &d) {
            QStringList l;
            for (const QJsonValue &v : d.value(u"apps"_s).toArray())
                l << u"%1\t%2\tgroup %3"_s.arg(v.toObject().value(u"id"_s).toString(), v.toObject().value(u"name"_s).toString(), v.toObject().value(u"group"_s).toString());
            for (const QJsonValue &v : d.value(u"available"_s).toArray())
                l << u"%1\t%2\tnot installed"_s.arg(v.toObject().value(u"id"_s).toString(), v.toObject().value(u"name"_s).toString());
            return l.isEmpty() ? u"nothing installed"_s : l.join(u'\n');
        });
    if (cmd == u"install"_s && pos.size() == 2) {
        if (!target.isEmpty()) {
            const Result t = Engine::parseTarget(target, acceptHost, &group);
            if (!t.ok)
                return finish(t, json, [](const QJsonObject &) { return QString(); });
        }
        if (!acceptLicence.isEmpty() && acceptLicence != pos[1]) {
            QTextStream(stderr) << "taos-appgroups: --accept-licence must name the app being installed (" << pos[1] << ")\n";
            return ExitUsage;
        }
        InstallOptions opt;
        opt.ownerNonce = ownerNonce;
        opt.useSuggestedGroup = target.isEmpty() && !groupGiven;
        return finish(e.install(pos[1], group, prog, opt), json, [](const QJsonObject &d) { return u"installed %1 into %2"_s.arg(d.value(u"id"_s).toString(), d.value(u"container"_s).toString()); });
    }
    if (cmd == u"placement"_s && pos.value(1) == u"set"_s && pos.size() == 3) {
        if (gpuOpts.isEmpty() && memoryOpt.isEmpty())
            return finish(Result::fail(ExitUsage, u"placement set needs --gpu <pci address> (repeat for several cards)|auto and/or --memory <12GiB>|none|default"_s), json, [](const QJsonObject &) { return QString(); });
        if (gpuOpts.contains(u"auto"_s) && gpuOpts.size() > 1)
            return finish(Result::fail(ExitUsage, u"--gpu auto is the default card: it cannot be combined with chosen cards"_s), json, [](const QJsonObject &) { return QString(); });
        return finish(e.placementSet(pos[2], gpuOpts, memoryOpt), json, [](const QJsonObject &d) {
            return u"%1: gpu %2, memory %3"_s.arg(d.value(u"id"_s).toString(), cardsText(d.value(u"gpus"_s)), d.value(u"memory"_s).toString(u"manifest default"_s));
        });
    }
    if (cmd == u"placement"_s && pos.value(1) == u"clear"_s && pos.size() == 3)
        return finish(e.placementClear(pos[2]), json, [](const QJsonObject &d) { return u"%1: placement cleared (automatic card, the memory cap of its manifest or group)"_s.arg(d.value(u"id"_s).toString()); });
    if (cmd == u"placement"_s && pos.value(1) == u"get"_s && pos.size() <= 3)
        return finish(e.placementGet(pos.value(2)), json, [](const QJsonObject &d) {
            if (d.contains(u"apps"_s)) {
                QStringList l;
                const QJsonObject apps = d.value(u"apps"_s).toObject();
                for (auto it = apps.begin(); it != apps.end(); ++it)
                    l << u"%1\tgpu %2\tmemory %3"_s.arg(it.key(), cardsText(it.value().toObject().value(u"gpus"_s)), it.value().toObject().value(u"memory"_s).toString(u"-"_s));
                if (l.isEmpty())
                    l << u"no placement settings (every app gets the defaults)"_s;
                for (const QJsonValue &v : d.value(u"cards"_s).toArray())
                    l << u"card %1\t%2\t%3"_s.arg(v.toObject().value(u"pci"_s).toString(), v.toObject().value(u"name"_s).toString(u"?"_s), v.toObject().value(u"uuid"_s).toString(u"-"_s));
                return l.join(u'\n');
            }
            const QString inUse = cardsText(d.value(u"effective_gpus"_s));
            return u"%1: gpu %2 (in use: %3), memory %4"_s.arg(d.value(u"id"_s).toString(), cardsText(d.value(u"gpus"_s)),
                                                           inUse == u"auto"_s ? u"none"_s : inUse, d.value(u"memory"_s).toString(u"-"_s));
        });
    if (cmd == u"move"_s && pos.size() == 2) {
        QString dest;
        const Result t = Engine::parseTarget(to, false, &dest);
        if (to.isEmpty() || !t.ok)
            return finish(to.isEmpty() ? Result::fail(ExitUsage, u"move needs --to group:<name>"_s) : t, json, [](const QJsonObject &) { return QString(); });
        return finish(e.move(pos[1], dest, prog), json, [](const QJsonObject &d) {
            return u"moved %1 to %2%3"_s.arg(d.value(u"id"_s).toString(), d.value(u"group"_s).toString(),
                                            d.value(u"backup"_s).toString().isEmpty() ? QString() : u" (old data kept in %1 of group %2)"_s.arg(d.value(u"backup"_s).toString(), d.value(u"from"_s).toString()));
        });
    }
    if (cmd == u"open-url"_s && pos.size() == 2)
        return finish(e.openUrl(pos[1], fromGroup), json, [](const QJsonObject &d) { return u"opened in %1"_s.arg(d.value(u"app"_s).toString(d.value(u"routed"_s).toString())); });
    if (cmd == u"browser"_s && pos.value(1) == u"get"_s)
        return finish(e.browserGet(), json, [](const QJsonObject &d) { return d.value(u"browser"_s).toString(u"(none chosen)"_s); });
    if (cmd == u"browser"_s && pos.value(1) == u"set"_s && pos.size() == 3)
        return finish(e.browserSet(pos[2], group == QLatin1String(kDefaultGroup) && !groupGiven ? QString() : group), json, [](const QJsonObject &d) { return d.value(u"browser"_s).toString(); });
    if (cmd == u"browser"_s && pos.value(1) == u"clear"_s)
        return finish(e.browserClear(group == QLatin1String(kDefaultGroup) && !groupGiven ? QString() : group), json, [](const QJsonObject &) { return QString(); });
    if (cmd == u"licence"_s && pos.value(1) == u"accept"_s && pos.size() == 3)
        return finish(e.acceptLicence(pos[2], ownerNonce), json, [](const QJsonObject &d) { return u"recorded your acceptance for %1"_s.arg(d.value(u"id"_s).toString()); });
    if (cmd == u"icon"_s && pos.value(1) == u"set"_s && pos.size() == 4)
        return finish(e.iconSet(pos[2], pos[3]), json, [](const QJsonObject &d) { return d.value(u"icon_path"_s).toString(); });
    if (cmd == u"icon"_s && pos.value(1) == u"clear"_s && pos.size() == 3)
        return finish(e.iconClear(pos[2]), json, [](const QJsonObject &d) { return d.value(u"icon_path"_s).toString(); });
    if (cmd == u"backups"_s && pos.size() == 1)
        return finish(e.backups(), json, [](const QJsonObject &d) {
            QStringList l;
            for (const QJsonValue &v : d.value(u"backups"_s).toArray()) {
                const QJsonObject b = v.toObject();
                l << u"%1\t%2\tgroup %3\t%4"_s.arg(b.value(u"app"_s).toString(), b.value(u"stamp"_s).toString(), b.value(u"group"_s).toString(), b.value(u"path"_s).toString());
            }
            return l.isEmpty() ? u"no backups"_s : l.join(u'\n');
        });
    if (cmd == u"backups"_s && pos.value(1) == u"delete"_s && pos.size() == 4)
        return finish(e.backupDelete(pos[2], pos[3]), json, [](const QJsonObject &) { return u"backup deleted"_s; });
    if (cmd == u"update"_s && pos.size() == 2)
        return finish(e.update(pos[1], check, prog, ownerNonce), json, [](const QJsonObject &d) {
            if (d.contains(u"update_available"_s) && !d.value(u"updated"_s).toBool())
                return d.value(u"update_available"_s).toBool() ? u"%1: version %2 is available (installed: %3)"_s.arg(d.value(u"id"_s).toString(), d.value(u"latest_version"_s).toString(), d.value(u"installed_version"_s).toString())
                                                              : u"%1 is up to date"_s.arg(d.value(u"id"_s).toString());
            return u"%1 updated to %2"_s.arg(d.value(u"id"_s).toString(), d.value(u"installed_version"_s).toString());
        });
    if (cmd == u"remove"_s && pos.size() == 2)
        return finish(e.remove(pos[1], purge, prog), json, [](const QJsonObject &d) {
            return d.value(u"data_kept"_s).toBool() ? u"removed %1 (its data was kept)"_s.arg(d.value(u"id"_s).toString()) : u"removed %1 and its data"_s.arg(d.value(u"id"_s).toString());
        });
    if (cmd == u"run"_s && pos.size() >= 2)
        return finish(e.run(pos[1], rest), json, [](const QJsonObject &) { return QString(); });
    if (cmd == u"devices"_s && pos.value(1) == u"prune"_s && pos.size() == 2)
        return finish(e.devicesPrune(force), json, [](const QJsonObject &d) {
            QStringList l;
            for (const QJsonValue &v : d.value(u"devices"_s).toArray()) {
                const QJsonObject o = v.toObject();
                l << u"%1\t%2\t%3\t%4"_s.arg(o.value(u"container"_s).toString(), o.value(u"device"_s).toString(), o.value(u"connect"_s).toString(),
                                            o.value(u"removed"_s).toBool() ? u"removed"_s : u"kept (use --force to remove)"_s);
            }
            return l.isEmpty() ? u"no session socket devices to prune"_s : l.join(u'\n');
        });
    if (cmd == u"launchers"_s && pos.value(1) == u"sync"_s)
        return finish(e.syncLaunchers(), json, [](const QJsonObject &d) { return u"wrote %1 launcher entries"_s.arg(d.value(u"launchers"_s).toArray().size()); });
    if (cmd == u"health"_s)
        return finish(e.health(), json, [](const QJsonObject &d) {
            QStringList l;
            for (const QJsonValue &v : d.value(u"devices"_s).toArray()) {
                const QJsonObject o = v.toObject();
                l << u"%1\t%2\t%3"_s.arg(o.value(u"container"_s).toString(), o.value(u"device"_s).toString(), o.value(u"state"_s).toString());
            }
            return l.isEmpty() ? u"all app group sockets are healthy"_s : l.join(u'\n');
        });
    if (cmd == u"status"_s)
        return finish(e.status(), json, [](const QJsonObject &d) {
            QStringList l = {u"incus path: %1; isolation between people: %2"_s.arg(d.value(u"incus_path"_s).toString(), d.value(u"isolation_between_people"_s).toString())};
            for (const QJsonValue &v : d.value(u"groups"_s).toArray()) {
                const QJsonObject g = v.toObject();
                l << u"%1 (%2) %3, grants %4"_s.arg(g.value(u"name"_s).toString(), g.value(u"container"_s).toString(), g.value(u"state"_s).toString(),
                                                   QString::fromUtf8(QJsonDocument(g.value(u"grants"_s).toObject()).toJson(QJsonDocument::Compact)));
            }
            return l.join(u'\n');
        });
    QTextStream(stderr) << usage() << '\n';
    return ExitUsage;
}

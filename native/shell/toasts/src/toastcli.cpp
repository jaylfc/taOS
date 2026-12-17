// SPDX-License-Identifier: AGPL-3.0-or-later
#include "toastcli.h"

#include "toastsettings.h"

using namespace Qt::StringLiterals;

static const QStringList kCommands = {u"get"_s, u"set"_s, u"mute"_s, u"unmute"_s, u"dnd"_s, u"apps"_s};

bool ToastCli::isCommand(const QString &word) { return kCommands.contains(word); }

int ToastCli::run(const QStringList &args, const QString &configPath, QString *out, QString *err)
{
    const QString cmd = args.value(0);
    if (!isCommand(cmd)) {
        *err += u"taos-toasts: unknown command '%1' (get, set, mute, unmute, dnd, apps)\n"_s.arg(cmd);
        return 2;
    }
    ToastSettings s(configPath.isEmpty() ? ToastSettings::defaultPath() : configPath, false);
    const auto fail = [&]() {
        *err += u"taos-toasts: %1\n"_s.arg(s.errorText());
        return 1;
    };
    if (cmd == u"get"_s) {
        if (args.size() >= 2) {
            const QString v = s.valueText(args.at(1));
            if (v.isNull() && args.at(1) != u"muted"_s) {
                *err += u"taos-toasts: unknown setting %1\n"_s.arg(args.at(1));
                return 1;
            }
            *out += v + u"\n"_s;
            return 0;
        }
        for (const QString &k : ToastSettings::keys())
            *out += k + u" "_s + s.valueText(k) + u"\n"_s;
        *out += u"muted "_s + s.valueText(u"muted"_s) + u"\n"_s;
        return 0;
    }
    if (cmd == u"set"_s) {
        if (args.size() != 3) {
            *err += u"usage: taos-toasts set <key> <value>\n"_s;
            return 2;
        }
        return s.set(args.at(1), args.at(2)) ? 0 : fail();
    }
    if (cmd == u"mute"_s || cmd == u"unmute"_s) {
        if (args.size() != 2) {
            *err += u"usage: taos-toasts %1 <app key>   (see `taos-toasts apps`)\n"_s.arg(cmd);
            return 2;
        }
        return s.setMuted(args.at(1), cmd == u"mute"_s) ? 0 : fail();
    }
    if (cmd == u"dnd"_s) {
        if (args.size() == 1) {
            *out += s.valueText(u"dnd"_s) + u"\n"_s;
            return 0;
        }
        return s.set(u"dnd"_s, args.at(1)) ? 0 : fail();
    }
    // apps: every app that has notified, with its mute state
    for (const QVariant &v : s.apps()) {
        const QVariantMap a = v.toMap();
        *out += u"%1\t%2%3\n"_s.arg(a[u"key"_s].toString(), a[u"name"_s].toString(),
                                   a[u"muted"_s].toBool() ? u"\tmuted"_s : QString());
    }
    return 0;
}

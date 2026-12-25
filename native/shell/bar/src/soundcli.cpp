// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-sound: the command line to the system sounds. The settings page, the shell and an agent all end up in the same
// code (SoundSettings, SoundCatalog, SoundEngine); this is the way to it from a terminal or a script.
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTimer>
#include <cstdio>

#include "pulsebackend.h"
#include "soundengine.h"

#include "lockwatch.h"
#include "toastsettings.h"

namespace {
void out(const QString &s) { std::fputs(qPrintable(s + '\n'), stdout); }
int fail(const QString &s) { std::fputs(qPrintable(QStringLiteral("taos-sound: ") + s + '\n'), stderr); return 1; }

QString settingKey(const QString &k) {
    static const QHash<QString, QString> m = {{"theme", "theme"}, {"alert", "alert"}, {"alert-volume", "alertVolume"},
        {"volume-feedback", "volumeFeedback"}, {"allow-on-lock", "allowOnLock"}, {"respect-dnd", "respectDnd"}};
    if (m.contains(k)) return m.value(k);
    if (k.startsWith(QLatin1String("event."))) return k;
    return {};
}

QJsonObject state(SoundSettings &s, SoundCatalog &c) {
    QJsonObject o;
    o["theme"] = s.theme();
    QString mine = s.text("alert", QString());
    QJsonObject eff;
    QJsonArray themes, alerts, events;
    SoundTheme t;
    QString alert;
    if (!mine.isEmpty() && !c.alertPath(s.theme(), mine).isEmpty()) alert = mine;
    else if (c.theme(s.theme(), &t) && !t.defaultAlert.isEmpty()) alert = t.defaultAlert;
    o["alert"] = alert;
    o["alertChosenByPerson"] = !mine.isEmpty() && mine == alert;
    o["alertVolume"] = s.alertVolume();
    o["volumeFeedback"] = s.volumeFeedback();
    o["allowOnLock"] = s.allowOnLock();
    o["respectDnd"] = s.respectDnd();
    for (const SoundEventDef &d : SoundEvents::all())
        events.append(QJsonObject{{"id", QString::fromLatin1(d.id)}, {"freedesktop", QString::fromLatin1(d.fd)}, {"enabled", s.eventEnabled(QString::fromLatin1(d.id))}});
    for (const SoundTheme &th : c.themes()) themes.append(QJsonObject{{"id", th.id}, {"name", th.name}, {"active", th.id == s.theme()}});
    for (const AlertInfo &a : c.alerts(s.theme())) alerts.append(QJsonObject{{"id", a.id}, {"name", a.name}, {"kind", a.kind}, {"active", a.id == alert}});
    o["events"] = events;
    o["themes"] = themes;
    o["alerts"] = alerts;
    return o;
}

void printState(const QJsonObject &o, bool json) {
    if (json) { out(QString::fromUtf8(QJsonDocument(o).toJson(QJsonDocument::Compact))); return; }
    out(QStringLiteral("theme            %1").arg(o["theme"].toString()));
    out(QStringLiteral("alert            %1%2").arg(o["alert"].toString(), o["alertChosenByPerson"].toBool() ? "" : " (theme default)"));
    out(QStringLiteral("alert-volume     %1").arg(o["alertVolume"].toInt()));
    out(QStringLiteral("volume-feedback  %1").arg(o["volumeFeedback"].toBool() ? "on" : "off"));
    out(QStringLiteral("allow-on-lock    %1").arg(o["allowOnLock"].toBool() ? "on" : "off"));
    out(QStringLiteral("respect-dnd      %1").arg(o["respectDnd"].toBool() ? "on" : "off"));
    for (const QJsonValue &e : o["events"].toArray())
        out(QStringLiteral("event.%1 %2").arg(e["id"].toString(), -16).arg(e["enabled"].toBool() ? "on" : "off"));
    out(QStringLiteral("themes:"));
    for (const QJsonValue &t : o["themes"].toArray()) out(QStringLiteral("  %1 %2 %3").arg(t["active"].toBool() ? "*" : " ", t["id"].toString(), t["name"].toString()));
    out(QStringLiteral("alert sounds:"));
    for (const QJsonValue &a : o["alerts"].toArray()) out(QStringLiteral("  %1 %2 (%3)").arg(a["active"].toBool() ? "*" : " ", a["id"].toString(), a["kind"].toString()));
}
}  // namespace

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    QCoreApplication::setApplicationName(QStringLiteral("taos-sound"));
    QStringList a = app.arguments().mid(1);
    const bool json = a.removeAll(QStringLiteral("--json")) > 0;
    if (a.isEmpty() || a.first() == QLatin1String("--help") || a.first() == QLatin1String("help")) {
        out(QStringLiteral("usage: taos-sound [--json] list | get\n"
                           "       taos-sound set <theme|alert|alert-volume|volume-feedback|allow-on-lock|respect-dnd|event.<id>> <value>\n"
                           "       taos-sound unset <key>      forget one choice (a theme default applies again)\n"
                           "       taos-sound reset            forget every choice\n"
                           "       taos-sound play <alert-id>  hear an alert sound (always plays)\n"
                           "       taos-sound play event:<id>  play an event as the system would (volume, notification, error, screenshot, deviceAdded, deviceRemoved, trash, login)\n"
                           "       taos-sound import <file>    copy your own sound in (up to 5 MB and 5 s)\n"
                           "       taos-sound remove <id>      delete an imported sound"));
        return a.isEmpty() ? 2 : 0;
    }
    SoundSettings settings;
    SoundCatalog catalog;
    const QString cmd = a.takeFirst();
    if (cmd == QLatin1String("list") || cmd == QLatin1String("get")) { printState(state(settings, catalog), json); return 0; }
    if (cmd == QLatin1String("set") && a.size() == 2) {
        const QString key = settingKey(a.at(0));
        if (key.isEmpty()) return fail(QStringLiteral("unknown setting \"%1\"").arg(a.at(0)));
        SoundTheme t;
        if (key == QLatin1String("theme") && !catalog.theme(a.at(1), &t)) return fail(QStringLiteral("no sound theme named \"%1\" is installed").arg(a.at(1)));
        if (key == QLatin1String("alert") && catalog.alertPath(settings.theme(), a.at(1)).isEmpty()) return fail(QStringLiteral("no alert sound named \"%1\"").arg(a.at(1)));
        const QString err = settings.set(key, a.at(1));
        if (!err.isEmpty()) return fail(err);
        printState(state(settings, catalog), json);
        return 0;
    }
    if (cmd == QLatin1String("unset") && a.size() == 1) {
        const QString key = settingKey(a.at(0));
        if (key.isEmpty()) return fail(QStringLiteral("unknown setting \"%1\"").arg(a.at(0)));
        const QString err = settings.unset(key);
        if (!err.isEmpty()) return fail(err);
        printState(state(settings, catalog), json);
        return 0;
    }
    if (cmd == QLatin1String("reset")) {
        const QString err = settings.reset();
        if (!err.isEmpty()) return fail(err);
        printState(state(settings, catalog), json);
        return 0;
    }
    if (cmd == QLatin1String("import") && a.size() == 1) {
        QString err;
        const QString id = catalog.import(a.at(0), &err);
        if (id.isEmpty()) return fail(err);
        out(json ? QString::fromUtf8(QJsonDocument(QJsonObject{{"id", id}}).toJson(QJsonDocument::Compact)) : QStringLiteral("imported as %1").arg(id));
        return 0;
    }
    if (cmd == QLatin1String("remove") && a.size() == 1) {
        const QString err = catalog.removeImported(a.at(0));
        if (!err.isEmpty()) return fail(err);
        if (settings.text("alert", QString()) == a.at(0)) settings.unset("alert");
        return 0;
    }
    if (cmd == QLatin1String("play") && a.size() == 1) {
        PulseBackend pulse(qEnvironmentVariable("TAOS_BAR_PULSE_SERVER"));
        QEventLoop wait;
        QTimer giveUp;
        giveUp.setSingleShot(true);
        QObject::connect(&giveUp, &QTimer::timeout, &wait, &QEventLoop::quit);
        QObject::connect(&pulse, &AudioBackend::stateChanged, &wait, [&] { if (pulse.state().connected && pulse.state().defaultSinkDevice()) wait.quit(); });
        if (!pulse.state().connected) { giveUp.start(3000); wait.exec(); }
        if (!pulse.state().defaultSinkDevice()) return fail(QStringLiteral("no sound output to play on"));
        // The same probes the running bar uses: Do Not Disturb is the `dnd` state of the toast settings
        // (not the respect-dnd switch), and the lock is KWin's answer on the session bus, fails closed.
        ToastSettings dndSettings;
        Taos::Pairing::LockWatch lockWatch(QDBusConnection::sessionBus());
        {
            QEventLoop waitLock;
            QTimer giveUpLock;
            giveUpLock.setSingleShot(true);
            QObject::connect(&lockWatch, &Taos::Pairing::LockWatch::lockedChanged, &waitLock, &QEventLoop::quit);
            QObject::connect(&giveUpLock, &QTimer::timeout, &waitLock, &QEventLoop::quit);
            lockWatch.start();
            giveUpLock.start(1000);  // no answer within a second: count as locked
            waitLock.exec();
        }
        SoundEngine engine(&pulse, &settings, &catalog);
        engine.setProbes([&dndSettings] { return dndSettings.dnd(); },
                         [&lockWatch] { return lockWatch.locked(); });
        if (a.at(0).startsWith(QLatin1String("event:"))) {
            const QString why = engine.playEvent(a.at(0).mid(6));
            if (why == QLatin1String("unknown event")) return fail(QStringLiteral("unknown event \"%1\"").arg(a.at(0).mid(6)));
            if (!why.isEmpty()) out(QStringLiteral("silent: %1").arg(why));
        } else {
            if (catalog.alertPath(settings.theme(), a.at(0)).isEmpty()) return fail(QStringLiteral("no alert sound named \"%1\"").arg(a.at(0)));
            engine.preview(a.at(0));
            if (!engine.errorText().isEmpty()) return fail(engine.errorText());
        }
        // Leave once the sound is on its way (its upload done, at most 3 s), and the server has had time to take it.
        QElapsedTimer waited;
        waited.start();
        QTimer sent;
        QObject::connect(&sent, &QTimer::timeout, &app, [&] {
            if (pulse.samplePending() && waited.elapsed() < 3000) return;
            sent.stop();
            QTimer::singleShot(200, &app, &QCoreApplication::quit);
        });
        sent.start(20);
        return app.exec();
    }
    return fail(QStringLiteral("unknown command; try taos-sound help"));
}

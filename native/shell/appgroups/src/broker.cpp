// SPDX-License-Identifier: AGPL-3.0-or-later
#include "broker.h"
#include "shim.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>
#include <QSaveFile>
#include <QStandardPaths>

using namespace Qt::StringLiterals;

namespace TaosAppGroups {

namespace {

const QStringList kHandlerKeys = {u"x-scheme-handler/http"_s, u"x-scheme-handler/https"_s};
const QString kHandlerDesktop = u"taos-open-url.desktop"_s;

QString selfPath()
{
    const QString e = qEnvironmentVariable("TAOS_APPGROUPS_EXEC");
    return e.isEmpty() ? QCoreApplication::applicationFilePath() : e;
}

QString unitsDir() { return QStandardPaths::writableLocation(QStandardPaths::ConfigLocation) + u"/systemd/user"_s; }
QStringList interimUnitDirs() { return {unitsDir(), QDir::homePath() + u"/.config/systemd/user"_s}; }
QStringList interimChoiceFiles()
{
    return {QStandardPaths::writableLocation(QStandardPaths::ConfigLocation) + u"/taos/default-browser"_s, QDir::homePath() + u"/.config/taos/default-browser"_s};
}
QString mimeappsPath() { return QStandardPaths::writableLocation(QStandardPaths::ConfigLocation) + u"/mimeapps.list"_s; }

struct Sys { bool ok = false; QString out; };

Sys systemctl(const QStringList &args)
{
    const QString cmd = qEnvironmentVariable("TAOS_APPGROUPS_SYSTEMCTL").isEmpty() ? u"systemctl"_s : qEnvironmentVariable("TAOS_APPGROUPS_SYSTEMCTL");
    QProcess p;
    p.start(cmd, QStringList{u"--user"_s} + args);
    if (!p.waitForStarted(5000) || !p.waitForFinished(30000))
        return {};
    return {p.exitStatus() == QProcess::NormalExit && p.exitCode() == 0, QString::fromUtf8(p.readAllStandardOutput()).trimmed()};
}

QByteArray readFile(const QString &p)
{
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
}

// Writes only when the content differs; true when it wrote.
bool writeIfChanged(const QString &path, const QByteArray &data, QString *err)
{
    if (readFile(path) == data && QFile::exists(path))
        return false;
    QDir().mkpath(QFileInfo(path).absolutePath());
    QSaveFile f(path);
    if (!f.open(QIODevice::WriteOnly) || f.write(data) < 0 || !f.commit())
        *err = u"cannot write %1"_s.arg(path);
    return true;
}

QString settingsFile() { return Engine::dataRoot() + u"/settings.json"_s; }
QJsonObject readSet() { return QJsonDocument::fromJson(readFile(settingsFile())).object(); }
bool writeSet(const QJsonObject &o, QString *err)
{
    QDir().mkpath(Engine::dataRoot());
    QSaveFile f(settingsFile());
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(o).toJson()) < 0 || !f.commit()) {
        *err = u"cannot write %1"_s.arg(settingsFile());
        return false;
    }
    return true;
}

QByteArray serviceUnit()
{
    return ("[Unit]\nDescription=taOS link service: opens links from app groups in the app you chose\n\n[Service]\nType=simple\nExecStart=" + selfPath() + " openurl-serve\nRestart=on-failure\n").toUtf8();
}

QByteArray socketUnit(const QString &name)
{
    return ("[Unit]\nDescription=taOS link door for " + name + "\n\n[Socket]\nListenStream=" + Engine::openurlDir() + "/" + name + ".sock\n"
            "SocketMode=0600\nDirectoryMode=0700\nFileDescriptorName=" + name + "\nService=taos-openurl.service\n\n[Install]\nWantedBy=sockets.target\n").toUtf8();
}

QString socketUnitName(const QString &name) { return u"taos-openurl-%1.socket"_s.arg(name); }

// [Default Applications] edits that leave every other line alone.
QStringList setDefaultApp(QStringList lines, const QString &key, const QString &value)   // value empty: remove the key
{
    int sec = -1, end = int(lines.size());
    for (int i = 0; i < lines.size(); ++i) {
        if (lines[i].trimmed() == u"[Default Applications]"_s) { sec = i; continue; }
        if (sec >= 0 && i > sec && lines[i].trimmed().startsWith(u'[')) { end = i; break; }
    }
    if (sec < 0) {
        if (value.isEmpty())
            return lines;
        QStringList n{u"[Default Applications]"_s, key + u"="_s + value, QString()};
        return n + lines;
    }
    for (int i = sec + 1; i < end; ++i)
        if (lines[i].startsWith(key + u"="_s)) {
            if (value.isEmpty()) lines.removeAt(i);
            else lines[i] = key + u"="_s + value;
            return lines;
        }
    if (!value.isEmpty())
        lines.insert(sec + 1, key + u"="_s + value);
    return lines;
}

QString currentDefaultApp(const QStringList &lines, const QString &key)
{
    bool in = false;
    for (const QString &l : lines) {
        if (l.trimmed().startsWith(u'[')) { in = l.trimmed() == u"[Default Applications]"_s; continue; }
        if (in && l.startsWith(key + u"="_s))
            return l.mid(key.size() + 1).trimmed();
    }
    return {};
}

QStringList readLines(const QString &p)
{
    QStringList l = QString::fromUtf8(readFile(p)).split(u'\n');
    if (!l.isEmpty() && l.last().isEmpty()) l.removeLast();
    return l;
}

bool writeLines(const QString &p, const QStringList &l, QString *err)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QSaveFile f(p);
    if (!f.open(QIODevice::WriteOnly) || f.write((l.join(u'\n') + u"\n"_s).toUtf8()) < 0 || !f.commit()) {
        *err = u"cannot write %1"_s.arg(p);
        return false;
    }
    return true;
}

QStringList groupNames(Engine &e, bool *known)
{
    QStringList out;
    const Result g = e.groups();
    *known = g.ok;
    for (const QJsonValue &v : g.data.value(u"groups"_s).toArray())
        out << v.toObject().value(u"name"_s).toString();
    return out;
}

} // namespace

void brokerGroupAdded(const QString &group)
{
    if (!QFile::exists(unitsDir() + u"/taos-openurl.service"_s))
        return;
    QString err;
    writeIfChanged(unitsDir() + u"/"_s + socketUnitName(group), socketUnit(group), &err);
    systemctl({u"daemon-reload"_s});
    systemctl({u"enable"_s, u"--now"_s, socketUnitName(group)});
}

Result brokerInstall(Engine &e)
{
    Result r;
    QString err;
    bool known = false;
    QStringList names = groupNames(e, &known);
    names.prepend(u"host"_s);
    // 1. units
    QJsonArray wrote;
    const QString ud = unitsDir();
    auto put = [&](const QString &file, const QByteArray &data) {
        QString e2;
        if (writeIfChanged(ud + u"/"_s + file, data, &e2))
            wrote.append(file);
        if (!e2.isEmpty())
            err = e2;
    };
    put(u"taos-openurl.service"_s, serviceUnit());
    for (const QString &n : names)
        put(socketUnitName(n), socketUnit(n));
    if (!err.isEmpty())
        return Result::fail(ExitFailed, err);
    systemctl({u"daemon-reload"_s});
    for (const QString &n : names)
        if (!systemctl({u"enable"_s, u"--now"_s, socketUnitName(n)}).ok)
            return Result::fail(ExitFailed, u"systemd would not start %1"_s.arg(socketUnitName(n)));
    r.data[u"units_written"_s] = wrote;
    // 2. the new relay must answer before anything of the old one is touched
    const Result ping = linkClient(u"PING"_s);
    if (!ping.ok || !ping.data.value(u"answer"_s).toString().contains(u"pong"_s)) {
        Result f = Result::fail(ExitFailed, u"the taOS link service did not answer, so nothing was replaced (the interim relay, if there is one, is still running): %1"_s.arg(ping.error));
        f.data = r.data;
        f.data[u"interim_kept"_s] = true;
        return f;
    }
    // 3. the doors in the groups (this also replaces the interim relay's device and files there)
    const Result shim = e.shimInstall(QString(), true);
    r.data[u"shim"_s] = shim.data.value(u"groups"_s);
    r.data[u"replaced_interim"_s] = shim.data.value(u"replaced_interim"_s);
    if (!shim.ok) {
        r.ok = false;
        r.exit = shim.exit;
        r.error = shim.error;
        return r;
    }
    // 4. this computer's own web handler: taOS, with the old one remembered
    {
        const QString app = Engine::applicationsDir() + u"/"_s + kHandlerDesktop;
        const QByteArray entry = "[Desktop Entry]\nType=Application\nName=Links (taOS)\nComment=Opens links in the app chosen in taOS Settings\nExec=" + selfPath().toUtf8()
                                 + " link %u\nNoDisplay=true\nTerminal=false\nMimeType=x-scheme-handler/http;x-scheme-handler/https;\nX-taOS-Shim=1\n";
        QString e2;
        writeIfChanged(app, entry, &e2);
        QStringList lines = readLines(mimeappsPath());
        QJsonObject set = readSet();
        QJsonObject prev = set.value(u"host_handler_previous"_s).toObject();
        for (const QString &k : kHandlerKeys) {
            const QString cur = currentDefaultApp(lines, k);
            if (cur != kHandlerDesktop && !prev.contains(k))
                prev[k] = cur;
            lines = setDefaultApp(lines, k, kHandlerDesktop);
        }
        if (e2.isEmpty() && writeLines(mimeappsPath(), lines, &e2)) {
            set[u"host_handler_previous"_s] = prev;
            writeSet(set, &e2);
        }
        if (!e2.isEmpty())
            return Result::fail(ExitFailed, e2);
        r.data[u"host_handler"_s] = kHandlerDesktop;
    }
    // 5. the interim relay: import the choice, stop it, keep its files under a new name
    QJsonObject interim;
    for (const QString &choiceFile : interimChoiceFiles()) {
        if (!QFile::exists(choiceFile))
            continue;
        const QString word = QString::fromUtf8(readFile(choiceFile)).split(u'\n').value(0).trimmed();
        QString v = word.toLower();
        if (v.endsWith(u".desktop"_s)) v.chop(8);
        QString match;
        const Result k = e.defaultsGet(u"browser"_s);
        for (const QJsonValue &c : k.data.value(u"candidates"_s).toArray()) {
            const QJsonObject o = c.toObject();
            const QString id = o.value(u"id"_s).toString();
            if (!v.isEmpty() && (id.toLower() == v || id.toLower() == u"host:"_s + v || o.value(u"name"_s).toString().toLower() == v))
                match = id;
        }
        if (match.isEmpty()) {
            interim[u"choice_kept"_s] = true;
            interim[u"choice_file"_s] = choiceFile;
            interim[u"choice_text"_s] = word;
            continue;   // never guessed, never deleted
        }
        if (k.data.value(u"mode"_s).toString() == u"unset"_s) {
            DefaultsOptions trusted;
            trusted.trusted = true;   // the person's own earlier choice, moved to its new home
            const Result s = e.defaultSet(u"browser"_s, match, QString(), trusted);
            if (!s.ok)
                return s;
            interim[u"imported_choice"_s] = match;
        } else {
            interim[u"choice_ignored"_s] = u"a browser is already chosen"_s;
        }
        QFile::remove(choiceFile + u".imported"_s);
        QFile::rename(choiceFile, choiceFile + u".imported"_s);
    }
    for (const QString &dir : interimUnitDirs()) {
        const QString unit = dir + u"/taos-openurl-interim.service"_s;
        if (!QFile::exists(unit))
            continue;
        systemctl({u"disable"_s, u"--now"_s, u"taos-openurl-interim.service"_s});
        QFile::remove(unit + u".replaced"_s);
        QFile::rename(unit, unit + u".replaced"_s);
        interim[u"service_replaced"_s] = unit + u".replaced"_s;
    }
    systemctl({u"daemon-reload"_s});
    r.data[u"interim"_s] = interim;
    r.data[u"interim_choice_kept"_s] = interim.value(u"choice_kept"_s).toBool();
    return r;
}

Result brokerUninstall(Engine &e)
{
    Result r;
    bool known = false;
    QStringList names = groupNames(e, &known);
    names.prepend(u"host"_s);
    for (const QString &n : names) {
        systemctl({u"disable"_s, u"--now"_s, socketUnitName(n)});
        QFile::remove(unitsDir() + u"/"_s + socketUnitName(n));
    }
    // sockets of groups that no longer exist
    for (const QString &f : QDir(unitsDir()).entryList({u"taos-openurl-*.socket"_s}, QDir::Files)) {
        systemctl({u"disable"_s, u"--now"_s, f});
        QFile::remove(unitsDir() + u"/"_s + f);
    }
    systemctl({u"disable"_s, u"--now"_s, u"taos-openurl.service"_s});
    QFile::remove(unitsDir() + u"/taos-openurl.service"_s);
    systemctl({u"daemon-reload"_s});
    QString err;
    QStringList lines = readLines(mimeappsPath());
    QJsonObject set = readSet();
    const QJsonObject prev = set.value(u"host_handler_previous"_s).toObject();
    for (const QString &k : kHandlerKeys)
        if (currentDefaultApp(lines, k) == kHandlerDesktop)
            lines = setDefaultApp(lines, k, prev.value(k).toString());
    if (!lines.isEmpty() && !writeLines(mimeappsPath(), lines, &err))
        return Result::fail(ExitFailed, err);
    QFile::remove(Engine::applicationsDir() + u"/"_s + kHandlerDesktop);
    set.remove(u"host_handler_previous"_s);
    writeSet(set, &err);
    r.data[u"restored"_s] = prev;
    return r;
}

Result brokerStatus(Engine &e)
{
    Result r;
    const Result ping = linkClient(u"PING"_s);
    r.data[u"answering"_s] = ping.ok;
    r.data[u"units_installed"_s] = QFile::exists(unitsDir() + u"/taos-openurl.service"_s);
    r.data[u"host_handler"_s] = currentDefaultApp(readLines(mimeappsPath()), u"x-scheme-handler/https"_s);
    r.data[u"host_handler_is_taos"_s] = currentDefaultApp(readLines(mimeappsPath()), u"x-scheme-handler/https"_s) == kHandlerDesktop;
    bool interim = false;
    for (const QString &dir : interimUnitDirs())
        interim = interim || QFile::exists(dir + u"/taos-openurl-interim.service"_s);
    for (const QString &f : interimChoiceFiles())
        interim = interim || QFile::exists(f);
    r.data[u"interim_present"_s] = interim;
    const Result s = e.shimInstall(QString(), false);
    r.data[u"shim"_s] = s.data.value(u"groups"_s);
    return r;
}

} // namespace TaosAppGroups

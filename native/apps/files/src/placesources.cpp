// SPDX-License-Identifier: AGPL-3.0-or-later
#include "placesources.h"

#include <QDir>
#include <QFileInfo>
#include <QStandardPaths>
#include <algorithm>

#include "localfiles.h"
#include "placefolder.h"
#include "taosqt/machinewords.h"

using namespace Qt::StringLiterals;

namespace Taos::FilesApp {
namespace {

QJsonObject row(const QString &group, const QString &id, const QString &name, const QString &kind,
                const QString &state, const QString &location = {}, const QString &parent = {})
{
    // nothing is offered in a place that cannot be reached, but it can still be opened to say why
    const bool usable = state == "ready"_L1;
    return {{u"group"_s, group}, {u"id"_s, id}, {u"parent"_s, parent}, {u"name"_s, name}, {u"kind"_s, kind},
            {u"state"_s, state}, {u"stateText"_s, stateWords(state)}, {u"location"_s, location},
            {u"can"_s, QJsonArray::fromStringList(usable ? PlaceFolder::capabilities(location) : QStringList())},
            {u"lastSeen"_s, QJsonValue::Null}, {u"isController"_s, false}};
}

void addDevices(QJsonArray &out, const Known &k)
{
    const QString group = u"devices"_s, state = k.workers.state;
    const QVariantMap controller = k.controller.toVariantMap();
    QVariantMap controllerRow = controller;
    controllerRow.insert(u"is_controller"_s, true);

    QString hereName;
    bool hereIsController = false;
    QList<QVariantMap> others;
    for (const QJsonValue &v : k.workers.rows) {
        const QVariantMap w = v.toObject().toVariantMap();
        const bool mine = k.isHere && k.isHere(w);
        if (MachineWords::isController(w))
            continue;
        if (mine)
            hereName = MachineWords::name(w, controller);
        else if (!MachineWords::name(w, controller).isEmpty())
            others << w;
    }
    if (k.isHere && !controller.isEmpty() && k.isHere(controllerRow)) {
        hereIsController = true;
        hereName = MachineWords::name(controllerRow, controller);
    }

    QJsonObject here = row(group, u"here"_s, hereName.isEmpty() ? u"This computer"_s : hereName, u"this-computer"_s,
                           u"ready"_s, u"here:"_s + QDir::homePath());
    here.insert(u"stateText"_s, u"This computer"_s);
    here.insert(u"isController"_s, hereIsController);
    out.append(here);

    const QString owner = hereIsController ? u"here"_s : u"controller"_s;
    if (!hereIsController) {
        QJsonObject c = row(group, owner, MachineWords::name(controllerRow, controller), u"controller"_s,
                            state == "ready"_L1 ? u"online"_s : state);
        c.insert(u"stateText"_s, state == "ready"_L1 ? u"Controller"_s : stateWords(state));
        c.insert(u"isController"_s, true);
        out.append(c);
    }
    out.append(row(group, u"workspace"_s, u"My Workspace"_s, u"folder"_s, state, u"workspace"_s, owner));
    for (const QJsonValue &v : k.locations.rows)
        if (v.toObject().value(u"id"_s).toString() == "photos"_L1)
            out.append(row(group, u"pictures"_s, u"Pictures"_s, u"folder"_s, k.locations.state, u"photos"_s, owner));

    std::sort(others.begin(), others.end(), [&](const QVariantMap &a, const QVariantMap &b) {
        return QString::localeAwareCompare(MachineWords::name(a, controller), MachineWords::name(b, controller)) < 0;
    });
    for (const QVariantMap &w : std::as_const(others)) {
        const QString name = MachineWords::name(w, controller), id = w.value(u"device_id"_s).toString();
        const QString now = state != "ready"_L1 ? u"unknown"_s
                            : w.value(u"status"_s).toString() == "offline"_L1 ? u"away"_s : u"online"_s;
        QJsonObject o = row(group, u"device:"_s + (id.isEmpty() ? u"name:"_s + name : id), name,
                            w.value(u"kind"_s).toString() == "device"_L1 ? u"device"_s : u"computer"_s, now);
        o.insert(u"stateText"_s, state == "ready"_L1 ? u"Not connected yet"_s : stateWords(state));
        const double seen = w.value(u"last_heartbeat"_s).toDouble();
        if (seen > 0)
            o.insert(u"lastSeen"_s, seen);
        out.append(o);
    }
}

void addPlaces(QJsonArray &out)
{
    const QString home = QDir::homePath();
    out.append(row(u"places"_s, u"place:home"_s, u"Home"_s, u"place"_s, u"ready"_s, u"here:"_s + home));
    const std::pair<const char *, QStandardPaths::StandardLocation> named[] = {
        {"pictures", QStandardPaths::PicturesLocation},
        {"documents", QStandardPaths::DocumentsLocation},
        {"downloads", QStandardPaths::DownloadLocation}};
    for (const auto &[id, where] : named) {
        const QString path = QDir::cleanPath(QStandardPaths::writableLocation(where));
        if (path.isEmpty() || path == QDir::cleanPath(home) || !QFileInfo(path).isDir())
            continue; // the system names no such folder
        out.append(row(u"places"_s, u"place:"_s + QLatin1String(id), QFileInfo(path).fileName(), u"place"_s,
                       u"ready"_s, u"here:"_s + path));
    }
}

/// One row for every answer with a usable key: `prefix:key`, shown as `title` (or the key).
void addNamed(QJsonArray &out, const Source &source, const QString &prefix, const QString &kind,
              const char *key, const char *title)
{
    for (const QJsonValue &v : source.rows) {
        const QString id = v.toObject().value(QLatin1String(key)).toString();
        if (!nameProblem(id).isEmpty())
            continue;
        QString name = v.toObject().value(QLatin1String(title)).toString();
        if (name.isEmpty())
            name = id;
        out.append(row(u"shared"_s, prefix + id, name, kind, source.state, prefix + id));
    }
}

void addBins(QJsonArray &out, const Known &k)
{
    // listed so that each can be shown; reading what is in them is not part of this engine yet
    const auto bin = [&out](const QString &id, const QString &name, const QString &state) {
        QJsonObject o = row(u"bin"_s, id, name, u"bin"_s, state);
        out.append(o);
    };
    bin(u"bin:here"_s, u"This computer"_s, u"ready"_s);
    bin(u"bin:workspace"_s, u"My Workspace"_s, k.workers.state);
    for (const QJsonValue &v : k.locations.rows)
        if (v.toObject().value(u"id"_s).toString() == "photos"_L1)
            bin(u"bin:photos"_s, u"Pictures"_s, k.locations.state);
    for (const QJsonValue &v : k.agents.rows) {
        const QString id = v.toObject().value(u"name"_s).toString();
        const QString shown = v.toObject().value(u"display_name"_s).toString();
        if (nameProblem(id).isEmpty())
            bin(u"bin:agent:"_s + id, shown.isEmpty() ? id : shown, k.agents.state);
    }
}

} // namespace

QString stateWords(const QString &state)
{
    if (state == "loading"_L1)
        return u"Loading"_s;
    if (state == "offline"_L1)
        return u"taOS is not reachable"_s;
    if (state == "signedout"_L1)
        return u"Not signed in"_s;
    if (state == "refused"_L1)
        return u"You do not have access"_s;
    if (state == "error"_L1)
        return u"taOS could not answer"_s;
    return {};
}

QJsonArray placeRows(const Known &known)
{
    QJsonArray out;
    addDevices(out, known);
    addPlaces(out);
    addNamed(out, known.folders, u"shared:"_s, u"shared-folder"_s, "name", "name");
    addNamed(out, known.projects, u"project:"_s, u"project"_s, "slug", "name");
    addNamed(out, known.agents, u"agent:"_s, u"agent"_s, "name", "display_name");
    addBins(out, known);
    return out;
}

} // namespace Taos::FilesApp

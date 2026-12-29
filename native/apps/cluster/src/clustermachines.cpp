// SPDX-License-Identifier: AGPL-3.0-or-later
#include "clustermachines.h"

#include <QDateTime>
#include <QJsonObject>
#include <QtQml/qqml.h>

#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {

QString errorKindOf(const Taos::Error &e)
{
    switch (e.kind()) {
    case Taos::Error::Network: return u"network"_s;
    case Taos::Error::Decode: return u"decode"_s;
    case Taos::Error::Unauthenticated: return u"signed-out"_s;
    default: return u"http"_s;
    }
}

bool numberAt(const QJsonObject &o, const QString &key, double *out)
{
    if (!o.contains(key) || !o.value(key).isDouble())
        return false;
    *out = o.value(key).toDouble();
    return true;
}

QString percentFromUnit(double unit)
{
    return QString::number(qRound(qBound(0.0, unit, 1.0) * 100.0)) + u"%"_s;
}

QString gbText(double gb)
{
    const int whole = qRound(gb);
    if (qAbs(gb - whole) < 0.05)
        return QString::number(whole) + u" GB"_s;
    return QString::number(gb, 'f', 1) + u" GB"_s;
}

QString gbFromMb(double mb) { return gbText(mb / 1024.0); }

struct CapWord {
    QString text;
    bool known = false;
};

CapWord capWord(const QString &raw)
{
    const QString k = raw.toLower();
    if (k == u"chat"_s) return {u"Chat"_s, true};
    if (k == u"embed"_s) return {u"Embeddings"_s, true};
    if (k == u"rerank"_s) return {u"Reranking"_s, true};
    if (k == u"image-gen"_s || k == u"image-generation"_s) return {u"Pictures"_s, true};
    if (k == u"tts"_s) return {u"Speech"_s, true};
    if (k == u"stt"_s || k == u"asr"_s) return {u"Listening"_s, true};
    return {raw, false};
}

QString lowerIfKnown(const CapWord &w)
{
    if (!w.known || w.text.isEmpty())
        return w.text;
    return w.text.front().toLower() + w.text.mid(1);
}

QString joinWords(const QList<CapWord> &words)
{
    if (words.size() == 1)
        return words.at(0).text;
    if (words.size() == 2)
        return words.at(0).text + u" and "_s + lowerIfKnown(words.at(1));
    QStringList mid;
    for (int i = 1; i < words.size() - 1; ++i)
        mid << lowerIfKnown(words.at(i));
    return words.at(0).text + u", "_s + mid.join(u", "_s) + u" and "_s + lowerIfKnown(words.last());
}

bool machineOn(const QJsonObject &o, qint64 nowMs)
{
    double hb = 0;
    if (numberAt(o, u"last_heartbeat"_s, &hb) && hb > 0)
        return (nowMs / 1000.0) - hb < 60.0;
    const QString st = o.value(u"status"_s).toString().toLower();
    return st == u"online"_s || st == u"busy"_s || st == u"draining"_s || st == u"updating"_s
        || st == u"update-available"_s;
}

QString roleOf(const QJsonObject &o, bool controller)
{
    QList<CapWord> words;
    if (o.value(u"capabilities"_s).isArray()) {
        for (const QJsonValue &v : o.value(u"capabilities"_s).toArray()) {
            if (v.isString() && !v.toString().isEmpty())
                words.append(capWord(v.toString()));
        }
    }
    if (!words.isEmpty())
        return joinWords(words);
    if (controller)
        return ClusterMachines::tr("Runs the cluster");
    if (o.value(u"kind"_s).toString() == u"device"_s)
        return ClusterMachines::tr("Board");
    return ClusterMachines::tr("Worker");
}

QString machineHue(bool controller, int &cursor)
{
    if (controller)
        return u"blue"_s;
    static const QStringList cycle{u"teal"_s, u"green"_s, u"orange"_s, u"purple"_s, u"pink"_s, u"brown"_s, u"grey"_s};
    return cycle.at(cursor++ % cycle.size());
}

QVariantMap blankSection()
{
    QVariantMap m;
    m.insert(u"shown"_s, false);
    m.insert(u"hasUse"_s, false);
    m.insert(u"useText"_s, QString());
    m.insert(u"text"_s, QString());
    m.insert(u"name"_s, QString());
    m.insert(u"meta"_s, QString());
    return m;
}

void putUse(QVariantMap *m, double unit)
{
    m->insert(u"hasUse"_s, true);
    m->insert(u"use"_s, unit);
    m->insert(u"useText"_s, percentFromUnit(unit));
}

QVariantMap processorOf(const QJsonObject &worker)
{
    QVariantMap m = blankSection();
    const QJsonObject cpu = worker.value(u"hardware"_s).toObject().value(u"cpu"_s).toObject();
    const QString model = cpu.value(u"model"_s).toString().trimmed();
    double cores = 0;
    const bool hasCores = numberAt(cpu, u"cores"_s, &cores) && cores > 0;
    const QString arch = cpu.value(u"arch"_s).toString().trimmed();
    QStringList meta;
    if (hasCores) {
        const int n = qRound(cores);
        meta << (n == 1 ? ClusterMachines::tr("1 core") : ClusterMachines::tr("%1 cores").arg(n));
    }
    if (!arch.isEmpty())
        meta << arch;
    double load = 0;
    const bool hasLoad = numberAt(worker, u"load"_s, &load);
    if (model.isEmpty() && meta.isEmpty() && !hasLoad)
        return m;
    m.insert(u"shown"_s, true);
    m.insert(u"name"_s, model);
    m.insert(u"meta"_s, meta.join(u" · "_s));
    if (hasLoad)
        putUse(&m, qBound(0.0, load, 1.0));
    return m;
}

QVariantMap memoryOf(const QJsonObject &worker)
{
    QVariantMap m = blankSection();
    const QJsonObject hw = worker.value(u"hardware"_s).toObject();
    double ram = 0;
    if (!numberAt(hw, u"ram_mb"_s, &ram) || ram <= 0)
        return m;
    m.insert(u"shown"_s, true);
    const QString total = gbFromMb(ram);
    double used = 0;
    bool hasUsed = false;
    for (const QString &key : {u"ram_used_mb"_s, u"memory_used_mb"_s, u"mem_used_mb"_s}) {
        if (numberAt(hw, key, &used)) {
            hasUsed = true;
            break;
        }
    }
    if (hasUsed && used >= 0) {
        m.insert(u"text"_s, ClusterMachines::tr("%1 of %2").arg(gbFromMb(used), total));
        putUse(&m, qBound(0.0, used / ram, 1.0));
    } else {
        m.insert(u"text"_s, total);
    }
    return m;
}

QVariantMap storageOf(const QJsonObject &worker)
{
    QVariantMap m = blankSection();
    const QJsonObject disk = worker.value(u"hardware"_s).toObject().value(u"disk"_s).toObject();
    double total = 0;
    if (!numberAt(disk, u"total_gb"_s, &total) || total <= 0)
        return m;
    m.insert(u"shown"_s, true);
    const QString type = disk.value(u"type"_s).toString().trimmed();
    double free = 0;
    QString text;
    if (numberAt(disk, u"free_gb"_s, &free) && free >= 0 && free <= total) {
        text = ClusterMachines::tr("%1 free of %2").arg(gbText(free), gbText(total));
        putUse(&m, qBound(0.0, (total - free) / total, 1.0));
    } else {
        text = gbText(total);
    }
    if (!type.isEmpty())
        text += u" · "_s + type;
    m.insert(u"text"_s, text);
    return m;
}

bool cardUse(const QJsonObject &card, double *percent)
{
    if (numberAt(card, u"util_percent"_s, percent) || numberAt(card, u"load_percent"_s, percent)
        || numberAt(card, u"use"_s, percent))
        return true;
    if (card.value(u"load"_s).isObject())
        return numberAt(card.value(u"load"_s).toObject(), u"load_percent"_s, percent);
    return false;
}

QVariantList graphicsOf(const QJsonObject &worker)
{
    const QJsonObject hw = worker.value(u"hardware"_s).toObject();
    QJsonArray cards;
    if (hw.value(u"gpus"_s).isArray() && !hw.value(u"gpus"_s).toArray().isEmpty())
        cards = hw.value(u"gpus"_s).toArray();
    else if (hw.value(u"gpu"_s).isObject())
        cards.append(hw.value(u"gpu"_s));
    QVariantList out;
    for (const QJsonValue &v : cards) {
        if (!v.isObject())
            continue;
        const QJsonObject card = v.toObject();
        const QString type = card.value(u"type"_s).toString().trimmed();
        const QString model = card.value(u"model"_s).toString().trimmed();
        double vram = 0;
        const bool hasVram = numberAt(card, u"vram_mb"_s, &vram) && vram > 0;
        const bool typeNone = type.isEmpty() || type.compare(u"none"_s, Qt::CaseInsensitive) == 0;
        if (typeNone && model.isEmpty() && !hasVram)
            continue;
        QVariantMap g;
        QString name = !model.isEmpty() ? model : (!typeNone ? type : ClusterMachines::tr("Graphics"));
        g.insert(u"name"_s, name);
        g.insert(u"meta"_s, hasVram ? gbFromMb(vram) : QString());
        g.insert(u"hasUse"_s, false);
        g.insert(u"useText"_s, QString());
        double percent = 0;
        if (cardUse(card, &percent)) {
            putUse(&g, qBound(0.0, percent / 100.0, 1.0));
        } else if (cards.size() == 1) {
            double used = 0;
            double free = 0;
            if (numberAt(worker, u"used_vram_mb"_s, &used) && used >= 0) {
                double denom = 0;
                if (numberAt(worker, u"free_vram_mb"_s, &free) && free >= 0)
                    denom = used + free;
                else if (hasVram)
                    denom = vram;
                if (denom > 0)
                    putUse(&g, qBound(0.0, used / denom, 1.0));
            }
        }
        out.append(g);
    }
    return out;
}

QVariantMap machineFrom(const QJsonObject &o, const Taos::Machines *machines, qint64 nowMs, int &hueCursor)
{
    const QString name = o.value(u"name"_s).toString(); // the routing key: ids and requests
    const QVariantMap row = o.toVariantMap();
    const bool controller = machines ? machines->isController(row) : false;
    const bool on = machineOn(o, nowMs);
    QVariantMap m;
    m.insert(u"id"_s, name);
    m.insert(u"name"_s, machines ? machines->label(row) : name);
    m.insert(u"role"_s, roleOf(o, controller));
    m.insert(u"presence"_s, on ? u"on"_s : u"away"_s);
    m.insert(u"presenceWords"_s, on ? ClusterMachines::tr("On") : ClusterMachines::tr("Away"));
    m.insert(u"controller"_s, controller);
    m.insert(u"offline"_s, !on);
    m.insert(u"glyph"_s, o.value(u"kind"_s).toString() == u"device"_s ? u"cpu"_s : u"server"_s);
    m.insert(u"hue"_s, machineHue(controller, hueCursor));
    m.insert(u"processor"_s, processorOf(o));
    m.insert(u"memory"_s, memoryOf(o));
    m.insert(u"storage"_s, storageOf(o));
    m.insert(u"graphics"_s, graphicsOf(o));
    return m;
}

} // namespace

ClusterMachines::ClusterMachines(QObject *parent) : QObject(parent) {}

void ClusterMachines::setSession(Taos::Session *s)
{
    if (m_session == s)
        return;
    if (m_session)
        QObject::disconnect(m_session, &Taos::Session::userChanged, this, nullptr);
    m_session = s;
    if (m_session)
        connect(m_session, &Taos::Session::userChanged, this, [this] { clearForNewPerson(); });
    Q_EMIT sessionChanged();
    if (m_running)
        refresh();
}

void ClusterMachines::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    if (!on)
        ++m_listGen;
    Q_EMIT runningChanged();
    if (on)
        refresh();
}

void ClusterMachines::setWindowActive(bool on)
{
    if (m_windowActive == on)
        return;
    m_windowActive = on;
    Q_EMIT windowActiveChanged();
    if (on && m_running)
        refresh();
}

Taos::Client *ClusterMachines::client() const
{
    if (m_client)
        return m_client.data();
    if (m_session)
        return m_session->client();
    return Taos::defaultClient();
}

void ClusterMachines::clearForNewPerson()
{
    ++m_listGen;
    m_machines.clear();
    m_rows = {};
    m_selected.clear();
    m_errorText.clear();
    m_errorKind.clear();
    m_loaded = false;
    m_loading = false;
    m_adding = false;
    m_forbidden = false;
    m_addError.clear();
    m_addNotice.clear();
    Q_EMIT selectionChanged();
    Q_EMIT stateChanged();
    Q_EMIT machinesChanged();
    if (m_running)
        refresh();
}

void ClusterMachines::refresh()
{
    if (!m_running || !client())
        return;
    loadList();
}

void ClusterMachines::loadList()
{
    auto *c = client();
    if (!c)
        return;
    if (!m_names || m_names->parent() != c) {
        m_names = Taos::Machines::of(c);
        connect(m_names, &Taos::Machines::changed, this, [this] {
            if (m_loaded)
                applyList(m_rows);
        });
    }
    m_names->refresh();
    const int gen = ++m_listGen;
    if (!m_loaded) {
        m_loading = true;
        Q_EMIT stateChanged();
    }
    c->http(u"GET"_s, u"/api/cluster/workers"_s)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_listGen)
            return;
        if (!r.ok()) {
            failList(r.error);
            return;
        }
        if (!r.value.isArray()) {
            m_loading = false;
            m_errorKind = u"decode"_s;
            m_errorText = Taos::Error(Taos::Error::Decode, {}).userMessage();
            Q_EMIT stateChanged();
            return;
        }
        applyList(r.value.toArray());
    });
}

void ClusterMachines::failList(const Taos::Error &e)
{
    m_loading = false;
    m_errorKind = errorKindOf(e);
    m_errorText = e.userMessage();
    Q_EMIT stateChanged();
}

void ClusterMachines::applyList(const QJsonArray &rows)
{
    m_rows = rows;
    QVariantList next;
    int hueCursor = 0;
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    for (const QJsonValue &v : rows) {
        if (!v.isObject())
            continue;
        const QString name = v.toObject().value(u"name"_s).toString();
        if (name.isEmpty())
            continue;
        next.append(machineFrom(v.toObject(), m_names, now, hueCursor));
    }
    m_machines = next;
    m_loaded = true;
    m_loading = false;
    m_errorText.clear();
    m_errorKind.clear();
    if (!m_selected.isEmpty() && machine(m_selected).isEmpty()) {
        m_selected.clear();
        Q_EMIT selectionChanged();
    }
    Q_EMIT stateChanged();
    Q_EMIT machinesChanged();
}

QVariantMap ClusterMachines::machine(const QString &name) const
{
    for (const QVariant &v : m_machines)
        if (v.toMap().value(u"id"_s).toString() == name)
            return v.toMap();
    return {};
}

void ClusterMachines::select(const QString &name)
{
    if (m_selected == name)
        return;
    m_selected = name;
    Q_EMIT selectionChanged();
}

bool ClusterMachines::admin() const
{
    return !m_forbidden && m_session && m_session->user().value(u"is_admin"_s).toBool();
}

void ClusterMachines::clearAddMessages()
{
    if (m_addError.isEmpty() && m_addNotice.isEmpty())
        return;
    m_addError.clear();
    m_addNotice.clear();
    Q_EMIT stateChanged();
}

void ClusterMachines::addWorker(const QString &url, const QString &code)
{
    auto *c = client();
    if (!c || m_adding)
        return;
    const QString u = url.trimmed();
    const QString k = code.trimmed();
    if (u.isEmpty() || k.isEmpty()) {
        m_addError = tr("Enter both the computer address and the pairing code.");
        Q_EMIT stateChanged();
        return;
    }
    m_adding = true;
    m_addError.clear();
    m_addNotice.clear();
    Q_EMIT stateChanged();
    const QJsonObject body{{u"url"_s, u}, {u"code"_s, k}};
    c->http(u"POST"_s, u"/api/cluster/pairing/manual"_s, {}, body)->then(this, [this](const Taos::Result &r) {
        m_adding = false;
        if (!r.ok()) {
            if (r.error.httpStatus() == 403)
                m_forbidden = true;
            m_addError = r.error.userMessage().isEmpty()
                ? tr("Could not add this computer. Check the address and pairing code.")
                : r.error.userMessage();
            Q_EMIT stateChanged();
            return;
        }
        m_addNotice = tr("Pairing code authorised. The computer will appear once it connects.");
        Q_EMIT stateChanged();
        Q_EMIT workerAdded();
        refresh();
    });
}

} // namespace Taos::Apps

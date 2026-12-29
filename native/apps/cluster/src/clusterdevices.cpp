// SPDX-License-Identifier: AGPL-3.0-or-later
#include "clusterdevices.h"
#include "clustermachines.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QHash>
#include <QStringList>
#include <QTimeZone>
#include <QUrl>
#include <QtQml/qqml.h>

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {

bool flag(const QJsonValue &v)
{
    if (v.isBool())
        return v.toBool();
    if (v.isDouble())
        return v.toInt() != 0;
    return false;
}

QString errorKindOf(const Taos::Error &e)
{
    switch (e.kind()) {
    case Taos::Error::Network: return u"network"_s;
    case Taos::Error::Decode: return u"decode"_s;
    case Taos::Error::Unauthenticated: return u"signed-out"_s;
    default: return u"http"_s;
    }
}

QString markFor(const QString &platform)
{
    if (platform == u"watchos"_s || platform == u"wearos"_s)
        return u"clock"_s;
    if (platform == u"embedded"_s)
        return u"cpu"_s;
    return u"radio"_s;
}

QString enc(const QString &id)
{
    return QString::fromUtf8(QUrl::toPercentEncoding(id));
}

} // namespace

ClusterDevices::ClusterDevices(QObject *parent) : QObject(parent) {}

QString ClusterDevices::seenWordsAt(double unixSeconds, qint64 nowMs)
{
    if (unixSeconds <= 0)
        return tr("never");
    const qint64 then = static_cast<qint64>(unixSeconds * 1000.0);
    qint64 delta = nowMs - then;
    if (delta < 60000) // under a minute, and a clock that is a little ahead
        return tr("just now");
    const qint64 sec = delta / 1000;
    if (sec < 3600) {
        const qint64 m = sec / 60;
        return m == 1 ? tr("1 minute ago") : tr("%1 minutes ago").arg(m);
    }
    if (sec < 86400) {
        const qint64 h = sec / 3600;
        return h == 1 ? tr("1 hour ago") : tr("%1 hours ago").arg(h);
    }
    if (sec < 7 * 86400) {
        const qint64 d = sec / 86400;
        return d == 1 ? tr("1 day ago") : tr("%1 days ago").arg(d);
    }
    static const char *months[] = {"Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"};
    const QDate date = QDateTime::fromMSecsSinceEpoch(then, QTimeZone::UTC).date();
    return tr("%1 %2").arg(date.day()).arg(QLatin1String(months[date.month() - 1]));
}

QString ClusterDevices::kindWords(const QString &platform)
{
    if (platform.isEmpty())
        return tr("Unknown platform");
    if (platform == u"ios"_s)
        return tr("iPhone");
    if (platform == u"android"_s)
        return tr("Android");
    if (platform == u"watchos"_s)
        return tr("Watch");
    if (platform == u"wearos"_s)
        return tr("Wear OS");
    if (platform == u"embedded"_s)
        return tr("Board");
    return platform;
}

QString ClusterDevices::kindHue(const QString &platform)
{
    if (platform == u"ios"_s)
        return u"blue"_s;
    if (platform == u"android"_s)
        return u"green"_s;
    if (platform == u"watchos"_s)
        return u"orange"_s;
    if (platform == u"wearos"_s)
        return u"purple"_s;
    if (platform == u"embedded"_s)
        return u"teal"_s;
    return u"grey"_s;
}

QString ClusterDevices::rightLabel(const QString &right)
{
    if (right == u"agents:read"_s)
        return tr("See your agents");
    if (right == u"decisions:answer"_s)
        return tr("Answer questions");
    if (right == u"sessions:read"_s)
        return tr("See your coding sessions");
    if (right == u"sessions:content"_s)
        return tr("Read what is written in your coding sessions");
    if (right == u"sessions:steps"_s)
        return tr("See full commands and their output");
    if (right == u"tasks:read"_s)
        return tr("See your tasks");
    if (right == u"activity:read"_s)
        return tr("See which AI models your agents use");
    return {};
}

QString ClusterDevices::rightHint(const QString &right)
{
    if (right == u"sessions:content"_s)
        return tr("Shows what you and your agents wrote. That can include passwords.");
    if (right == u"sessions:steps"_s)
        return tr("Shows full commands and what they printed. That often includes passwords and keys. Works only together with reading your coding sessions.");
    return {};
}

QString ClusterDevices::seenWords(double unixSeconds, double nowMs) const
{
    return seenWordsAt(unixSeconds, static_cast<qint64>(nowMs));
}

void ClusterDevices::setSession(Taos::Session *s)
{
    if (m_session == s)
        return;
    if (m_session)
        QObject::disconnect(m_session, &Taos::Session::userChanged, this, nullptr);
    m_session = s;
    if (m_session)
        connect(m_session, &Taos::Session::userChanged, this, [this] { onPersonChanged(); });
    Q_EMIT sessionChanged();
    if (m_running)
        refresh();
}

void ClusterDevices::onPersonChanged()
{
    // The signed-in person changed. Drop the previous person's list and rights
    // before any reply still in flight can paint them back.
    ++m_listGen;
    ++m_rightsGen;
    ++m_saveGen;
    m_devices.clear();
    m_rights.clear();
    m_selected.clear();
    m_rightsState.clear();
    m_rightsError.clear();
    m_busy = false;
    m_busyRight.clear();
    m_errorText.clear();
    m_errorKind.clear();
    m_loaded = false;
    m_loading = false;
    Q_EMIT selectionChanged();
    Q_EMIT rightsChanged();
    Q_EMIT busyChanged();
    Q_EMIT stateChanged();
    Q_EMIT devicesChanged();
    if (m_running)
        refresh();
}

void ClusterDevices::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    if (!on) {
        // sign-out emits userChanged while the session is still signed in, so a
        // refresh started there must not refill the list after the page stops.
        ++m_listGen;
        ++m_rightsGen;
        ++m_saveGen;
    }
    Q_EMIT runningChanged();
    if (on)
        refresh();
}

void ClusterDevices::setWindowActive(bool on)
{
    if (m_windowActive == on)
        return;
    m_windowActive = on;
    Q_EMIT windowActiveChanged();
    if (on && m_running)
        refresh();
}

QVariantList ClusterDevices::groups() const
{
    const QStringList preferred = {kindWords(u"ios"_s), kindWords(u"android"_s), kindWords(u"watchos"_s),
                                   kindWords(u"wearos"_s), kindWords(u"embedded"_s)};
    QHash<QString, QVariantList> byKind;
    QStringList seen;
    for (const QVariant &v : m_devices) {
        const QString kind = v.toMap().value(u"kind"_s).toString();
        if (!byKind.contains(kind))
            seen.append(kind);
        byKind[kind].append(v);
    }
    QStringList order;
    for (const QString &k : preferred)
        if (byKind.contains(k))
            order.append(k);
    for (const QString &k : seen)
        if (!order.contains(k))
            order.append(k);
    QVariantList out;
    for (const QString &k : order) {
        QVariantMap g;
        g.insert(u"title"_s, k);
        g.insert(u"devices"_s, byKind.value(k));
        out.append(g);
    }
    return out;
}

QVariantMap ClusterDevices::device(const QString &id) const
{
    for (const QVariant &v : m_devices)
        if (v.toMap().value(u"id"_s).toString() == id)
            return v.toMap();
    return {};
}

bool ClusterDevices::rightOn(const QString &right) const
{
    for (const QVariant &v : m_rights)
        if (v.toMap().value(u"right"_s).toString() == right)
            return v.toMap().value(u"on"_s).toBool();
    return false;
}

void ClusterDevices::select(const QString &id)
{
    if (m_selected == id)
        return;
    m_selected = id;
    ++m_saveGen;   // a save still in flight belongs to the device that was open
    ++m_rightsGen; // and so does a rights read
    m_busy = false;
    m_busyRight.clear();
    m_rights.clear();
    m_rightsError.clear();
    m_rightsState = id.isEmpty() ? QString() : u"loading"_s;
    Q_EMIT selectionChanged();
    Q_EMIT rightsChanged();
    Q_EMIT busyChanged();
    if (!id.isEmpty())
        loadRights();
}

void ClusterDevices::setRight(const QString &right, bool enabled)
{
    if (m_busy || m_selected.isEmpty() || m_rightsState != u"ready"_s)
        return;
    bool known = false;
    for (const QVariant &v : m_rights)
        known = known || v.toMap().value(u"right"_s).toString() == right;
    if (rightLabel(right).isEmpty() || !known)
        return;
    auto *c = client();
    if (!c)
        return;
    m_busy = true;
    m_busyRight = right;
    m_rightsError.clear();
    const QString id = m_selected;
    const int saveGen = ++m_saveGen;
    ++m_rightsGen; // a reread that started before this save must not paint over the answer
    // busyChanged only. rightsChanged would rebuild the switch list while this call is still inside one of them.
    Q_EMIT busyChanged();
    const QJsonObject body{{u"right"_s, right}, {u"enabled"_s, enabled}};
    c->http(u"PUT"_s, u"/api/devices/%1/rights"_s.arg(enc(id)), {}, body)
        ->then(this, [this, id, saveGen](const Taos::Result &r) {
            const bool current = m_selected == id && m_saveGen == saveGen;
            if (!current) {
                if (r.ok())
                    loadList();
                return;
            }
            m_busy = false;
            m_busyRight.clear();
            if (!r.ok()) {
                m_rightsError = r.error.userMessage();
                Q_EMIT rightsChanged();
                Q_EMIT busyChanged();
                return;
            }
            if (!r.value.isObject()) {
                m_rightsError = Taos::Error(Taos::Error::Decode, {}).userMessage();
                Q_EMIT rightsChanged();
                Q_EMIT busyChanged();
                return;
            }
            applyRights(r.value.toObject());
            loadList();
        });
}

void ClusterDevices::refresh()
{
    if (!m_running || !client())
        return;
    loadList();
    if (!m_selected.isEmpty())
        loadRights();
}

Taos::Client *ClusterDevices::client() const
{
    if (m_client)
        return m_client.data();
    if (m_session)
        return m_session->client();
    return Taos::defaultClient();
}

void ClusterDevices::loadList()
{
    auto *c = client();
    if (!c)
        return;
    const int gen = ++m_listGen;
    if (!m_loaded) {
        m_loading = true;
        Q_EMIT stateChanged();
    }
    c->http(u"GET"_s, u"/api/devices"_s)->then(this, [this, gen](const Taos::Result &r) {
        if (gen != m_listGen)
            return;
        if (!r.ok()) {
            failList(r.error);
            return;
        }
        applyList(r.value);
    });
}

void ClusterDevices::failList(const Taos::Error &e)
{
    m_loading = false;
    m_errorKind = errorKindOf(e);
    m_errorText = e.userMessage();
    Q_EMIT stateChanged();
}

void ClusterDevices::applyList(const QJsonValue &value)
{
    const QJsonObject o = value.toObject();
    if (!value.isObject() || !o.contains(u"items"_s) || !o.value(u"items"_s).isArray()) {
        m_loading = false;
        m_errorKind = u"decode"_s;
        m_errorText = Taos::Error(Taos::Error::Decode, {}).userMessage();
        Q_EMIT stateChanged();
        return;
    }
    QVariantList next;
    for (const QJsonValue &v : o.value(u"items"_s).toArray())
        if (v.isObject())
            next.append(deviceFrom(v.toObject()));
    m_devices = next;
    m_loaded = true;
    m_loading = false;
    m_errorText.clear();
    m_errorKind.clear();
    if (!m_selected.isEmpty() && device(m_selected).isEmpty()) {
        m_selected.clear();
        m_rights.clear();
        m_rightsState.clear();
        m_rightsError.clear();
        m_busy = false;
        m_busyRight.clear();
        Q_EMIT selectionChanged();
        Q_EMIT rightsChanged();
        Q_EMIT busyChanged();
    }
    Q_EMIT stateChanged();
    Q_EMIT devicesChanged();
}

void ClusterDevices::loadRights()
{
    auto *c = client();
    if (!c || m_selected.isEmpty())
        return;
    const QString id = m_selected;
    const int gen = ++m_rightsGen;
    if (m_rightsState != u"ready"_s) {
        m_rightsState = u"loading"_s;
        Q_EMIT rightsChanged();
    }
    c->http(u"GET"_s, u"/api/devices/%1/rights"_s.arg(enc(id)))->then(this, [this, id, gen](const Taos::Result &r) {
        if (gen != m_rightsGen || id != m_selected)
            return;
        if (!r.ok()) {
            if (r.error.kind() == Taos::Error::NotFound && r.error.message() == u"Not Found"_s) {
                setRightsProblem(u"old"_s, tr("This controller does not offer a way to change what a device may do yet."));
                return;
            }
            if (r.error.kind() == Taos::Error::NotFound) {
                if (device(id).isEmpty()) {
                    m_selected.clear();
                    m_rights.clear();
                    m_rightsState.clear();
                    m_rightsError.clear();
                    Q_EMIT selectionChanged();
                    Q_EMIT rightsChanged();
                    return;
                }
                if (device(id).value(u"blocked"_s).toBool()) {
                    setRightsProblem(u"unavailable"_s, tr("This device is blocked, so what it may do cannot be changed."));
                    return;
                }
                setRightsProblem(u"unavailable"_s, r.error.userMessage());
                return;
            }
            setRightsProblem(u"error"_s, r.error.userMessage());
            return;
        }
        if (!r.value.isObject()) {
            setRightsProblem(u"error"_s, Taos::Error(Taos::Error::Decode, {}).userMessage());
            return;
        }
        applyRights(r.value.toObject());
    });
}

void ClusterDevices::applyRights(const QJsonObject &view)
{
    bool understood = true;
    const QJsonValue rows = view.value(u"rights"_s);
    if (!rows.isArray())
        understood = false;
    const QVariantList labelled = labelledRights(rows.toArray(), &understood);
    if (!understood) {
        setRightsProblem(u"error"_s, Taos::Error(Taos::Error::Decode, {}).userMessage());
        return;
    }
    m_rights = labelled;
    m_rightsState = u"ready"_s;
    m_rightsError.clear();
    m_busy = false;
    m_busyRight.clear();
    Q_EMIT rightsChanged();
    Q_EMIT busyChanged();
}

void ClusterDevices::setRightsProblem(const QString &state, const QString &text)
{
    m_rights.clear();
    m_rightsState = state;
    m_rightsError = text;
    m_busy = false;
    m_busyRight.clear();
    Q_EMIT rightsChanged();
    Q_EMIT busyChanged();
}

QVariantMap ClusterDevices::deviceFrom(const QJsonObject &o)
{
    const QString id = o.value(u"device_id"_s).toString();
    const QString display = o.value(u"display_name"_s).toString();
    const QString platform = o.value(u"platform"_s).toString();
    QVariantMap m;
    m.insert(u"id"_s, id);
    m.insert(u"name"_s, display.isEmpty() ? id : display);
    m.insert(u"platform"_s, platform);
    m.insert(u"kind"_s, kindWords(platform));
    m.insert(u"hue"_s, kindHue(platform));
    m.insert(u"glyph"_s, markFor(platform));
    m.insert(u"lastSeen"_s, o.value(u"last_seen"_s).toDouble());
    m.insert(u"blocked"_s, flag(o.value(u"blocked"_s)));
    m.insert(u"signedOut"_s, o.contains(u"live_token"_s) && !flag(o.value(u"live_token"_s)));
    return m;
}

QVariantList ClusterDevices::labelledRights(const QJsonArray &rows, bool *understood)
{
    QVariantList out;
    for (const QJsonValue &v : rows) {
        if (!v.isObject()) {
            *understood = false;
            continue;
        }
        const QJsonObject o = v.toObject();
        if (!o.contains(u"right"_s) || !o.value(u"on"_s).isBool()) {
            *understood = false;
            continue;
        }
        const QString right = o.value(u"right"_s).toString();
        const QString label = rightLabel(right);
        if (label.isEmpty())
            continue;
        QVariantMap m;
        m.insert(u"right"_s, right);
        m.insert(u"label"_s, label);
        m.insert(u"hint"_s, rightHint(right));
        m.insert(u"on"_s, o.value(u"on"_s).toBool());
        out.append(m);
    }
    return out;
}

void registerClusterQmlTypes()
{
    qmlRegisterType<ClusterDevices>("Taos.Data", 1, 0, "ClusterDevices");
    qmlRegisterType<ClusterMachines>("Taos.Data", 1, 0, "ClusterMachines");
}

Q_COREAPP_STARTUP_FUNCTION(registerClusterQmlTypes)

} // namespace Taos::Apps

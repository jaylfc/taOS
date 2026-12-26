// SPDX-License-Identifier: AGPL-3.0-or-later
#include "saversettings.h"

#include <QCoreApplication>
#include <QFile>
#include <QJsonArray>
#include <QSysInfo>

using namespace Qt::StringLiterals;

namespace TaosSettings {

namespace {
QString tr(const char *s) { return QCoreApplication::translate("SaverSettings", s); }

// The machine's own name, as the hub names a computer: /etc/hostname when present, else the system's
// (the same reading AboutInfo takes for the device name).
QString ownHostName()
{
    QFile f(u"/etc/hostname"_s);
    if (f.open(QIODevice::ReadOnly)) {
        const QString host = QString::fromUtf8(f.readAll()).trimmed();
        if (!host.isEmpty())
            return host;
    }
    return QSysInfo::machineHostName();
}
} // namespace

SaverSettings::SaverSettings(QObject *parent) : QObject(parent) {}

Taos::Client *SaverSettings::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

void SaverSettings::setActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    if (on)
        refresh();
    emit activeChanged();
}

QVariantList SaverSettings::rows() const { return m_rows; }

QVariantMap SaverSettings::row() const
{
    if (m_open < 0 || m_open >= m_rows.size())
        return {};
    return m_rows.at(m_open).toMap();
}

void SaverSettings::refresh()
{
    Taos::Client *c = client();
    if (!c) {
        m_phase = QStringLiteral("error");
        m_message = tr("Settings is not connected to a taOS controller.");
        emit changed();
        return;
    }
    m_phase = QStringLiteral("loading");
    emit changed();
    c->http(u"GET"_s, u"/api/settings/cluster-sso/savers"_s)->then(this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            m_phase = QStringLiteral("error");
            m_message = r.error.userMessage();
            emit changed();
            return;
        }
        takeRows(r.value.toObject());
    });
}

void SaverSettings::takeRows(const QJsonObject &doc)
{
    const QJsonArray savers = doc.value(u"savers"_s).toArray();
    m_rows.clear();
    const QString own = ownHostName();
    int open = -1;
    for (int i = 0; i < savers.size(); ++i) {
        const QJsonObject row = savers.at(i).toObject();
        QVariantMap v = viewOf(row);
        // This computer's account is found by what the hub offers: the row whose `computer` names this machine.
        const bool thisOne = !own.isEmpty() && v.value(u"computer"_s).toString() == own;
        v.insert(u"this_one"_s, thisOne);
        m_rows << v;
        if (thisOne && open < 0)
            open = i;
    }
    m_open = open;
    if (m_rows.isEmpty()) {
        m_phase = QStringLiteral("empty");
        m_message = tr("No computer has a screensaver row yet. Start the screensaver once, then choose here.");
    } else {
        m_phase = QStringLiteral("ready");
        m_message.clear();
    }
    emit changed();
}

QVariantMap SaverSettings::viewOf(const QJsonObject &row) const
{
    return {
        {u"node_did"_s, row.value(u"node_did"_s).toString()},
        {u"local_uid"_s, row.value(u"local_uid"_s).toDouble()},
        {u"computer"_s, row.value(u"computer"_s).toString()},
        {u"shown"_s, row.value(u"shown"_s).toBool()},
        {u"open_level"_s, row.value(u"open_level"_s).toString()},
        {u"locked_level"_s, row.value(u"locked_level"_s).toString()},
    };
}

void SaverSettings::set(const QString &key, const QVariant &value)
{
    const QVariantMap r = row();
    if (r.isEmpty())
        return;
    Taos::Client *c = client();
    if (!c) {
        m_applyError = tr("Settings is not connected to a taOS controller.");
        emit applyChanged();
        return;
    }
    QJsonObject body;
    if (key == u"shown"_s)
        body.insert(u"shown"_s, value.toBool());
    else if (key == u"open_level"_s || key == u"locked_level"_s)
        body.insert(key, value.toString());
    else
        return;
    const QString path = QString(u"/api/settings/cluster-sso/savers/%1/%2"_s)
                             .arg(r.value(u"node_did"_s).toString())
                             .arg(QString::number(r.value(u"local_uid"_s).toDouble()));
    m_busy = true;
    m_applyError.clear();
    emit applyChanged();
    c->http(u"PUT"_s, path, {}, body)->then(this, [this, key, value](const Taos::Result &res) {
        m_busy = false;
        if (!res.ok()) {
            m_applyError = res.error.userMessage();
            emit applyChanged();
            return;
        }
        // The hub answers with the stored row: take it as the truth, not the choice that was sent.
        const QVariantMap stored = viewOf(res.value.toObject());
        if (m_open >= 0 && m_open < m_rows.size()) {
            QVariantMap v = m_rows.at(m_open).toMap();
            for (auto it = stored.constBegin(); it != stored.constEnd(); ++it)
                v.insert(it.key(), it.value());
            m_rows[m_open] = v;
        }
        emit changed();
        emit applyChanged();
    });
}

void SaverSettings::clearApplyError()
{
    if (m_applyError.isEmpty())
        return;
    m_applyError.clear();
    emit applyChanged();
}

} // namespace TaosSettings
// SPDX-License-Identifier: AGPL-3.0-or-later
#include "saversettings.h"

#include <QCoreApplication>
#include <QFile>
#include <QJsonArray>
#include <QSysInfo>

#include <unistd.h>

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

// "desk", "Desk" and "desk.home.arpa" are one computer.
QString shortName(const QString &host) { return host.section(u'.', 0, 0).toLower(); }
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
    const QVariantMap before = row();
    const QString own = shortName(ownHostName());
    QHash<QString, int> named;   // how many rows a computer's name stands for
    m_rows.clear();
    m_open = -1;
    int chosen = -1;
    for (const QJsonValue &saver : savers) {
        const QVariantMap v = viewOf(saver.toObject());
        const int i = int(m_rows.size());
        m_rows << v;
        ++named[v.value(u"computer"_s).toString()];
        if (v.value(u"node_did"_s) == before.value(u"node_did"_s) && v.value(u"local_uid"_s) == before.value(u"local_uid"_s))
            chosen = i;
        if (own.isEmpty() || shortName(v.value(u"computer"_s).toString()) != own
            || v.value(u"local_uid"_s).toLongLong() != qint64(::getuid()))
            continue;
        if (m_open < 0 || v.value(u"last_seen"_s).toDouble() > m_rows.at(m_open).toMap().value(u"last_seen"_s).toDouble())
            m_open = i;
    }
    for (QVariant &entry : m_rows) {
        QVariantMap v = entry.toMap();
        const QString computer = v.value(u"computer"_s).toString();
        v.insert(u"label"_s, named.value(computer) > 1
                                 ? tr("%1 (account %2)").arg(computer, QString::number(v.value(u"local_uid"_s).toLongLong()))
                                 : computer);
        entry = v;
    }
    m_thisFound = m_open >= 0;
    if (!m_thisFound)
        m_open = chosen;   // what the person chose stays chosen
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
        {u"local_uid"_s, row.value(u"local_uid"_s).toInteger()},
        {u"computer"_s, row.value(u"computer"_s).toString()},
        {u"shown"_s, row.value(u"shown"_s).toBool()},
        {u"open_level"_s, row.value(u"open_level"_s).toString()},
        {u"locked_level"_s, row.value(u"locked_level"_s).toString()},
        {u"last_seen"_s, row.value(u"last_seen"_s).toDouble()},
    };
}

void SaverSettings::choose(int index)
{
    if (m_thisFound || m_busy || index < 0 || index >= m_rows.size() || index == m_open)
        return;
    m_open = index;
    m_applyError.clear();
    emit applyChanged();
    emit changed();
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
                             .arg(QString::number(r.value(u"local_uid"_s).toLongLong()));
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
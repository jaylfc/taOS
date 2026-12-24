// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pools.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStandardPaths>
#include <QVariantMap>

Pools::Pools(QObject *parent) : QObject(parent) {
    m_timer.setInterval(60000);
    connect(&m_timer, &QTimer::timeout, this, &Pools::tick);
    connect(&m_proc, &QProcess::finished, this, [this](int code, QProcess::ExitStatus st) {
        QVariantList l;
        const bool ok = st == QProcess::NormalExit && code == 0 && parse(m_proc.readAllStandardOutput(), &l);
        if (ok == m_available && l == m_pools) return;
        m_available = ok;
        m_pools = ok ? l : QVariantList();
        emit changed();
    });
}

bool Pools::parse(const QByteArray &json, QVariantList *out) {
    const QJsonDocument d = QJsonDocument::fromJson(json);
    if (!d.isArray()) return false;
    for (const QJsonValue &v : d.array()) {
        const QJsonObject o = v.toObject();
        if (o.value(QStringLiteral("name")).toString().isEmpty()) continue;
        QVariantMap m;
        m.insert(QStringLiteral("name"), o.value(QStringLiteral("name")).toString());
        m.insert(QStringLiteral("driver"), o.value(QStringLiteral("driver")).toString());
        m.insert(QStringLiteral("state"), o.value(QStringLiteral("status")).toString());
        m.insert(QStringLiteral("usedBy"), o.value(QStringLiteral("used_by")).toArray().size());
        *out << m;
    }
    return true;
}

void Pools::setActive(bool on) {
    if (on == m_timer.isActive()) return;
    if (on) { tick(); m_timer.start(); }
    else m_timer.stop();
}

void Pools::tick() {
    if (m_proc.state() != QProcess::NotRunning) { m_proc.kill(); return; }
    if (QStandardPaths::findExecutable(QStringLiteral("incus")).isEmpty()) {
        if (m_available) { m_available = false; m_pools.clear(); emit changed(); }
        return;
    }
    m_proc.setProcessChannelMode(QProcess::SeparateChannels);   // incus may warn on stderr; the JSON is stdout
    m_proc.start(QStringLiteral("incus"), {QStringLiteral("storage"), QStringLiteral("list"), QStringLiteral("--format"), QStringLiteral("json")});
}

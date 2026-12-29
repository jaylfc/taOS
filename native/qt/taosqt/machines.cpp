// SPDX-License-Identifier: AGPL-3.0-or-later
#include "taosqt/machines.h"

#include <QJsonObject>

#include "taosqt/machinewords.h"

using namespace Qt::StringLiterals;

namespace Taos {

Machines *Machines::of(Client *client)
{
    if (!client)
        return nullptr;
    if (auto *m = client->findChild<Machines *>(QString(), Qt::FindDirectChildrenOnly))
        return m;
    return new Machines(client);
}

Machines::Machines(Client *client) : QObject(client), m_client(client)
{
    // another person or another controller: forget, then ask
    connect(client, &Client::credentialsChanged, this, [this] {
        ++m_generation;
        m_asking = false;
        take({});
        refresh();
    });
}

void Machines::refresh()
{
    if (m_asking)
        return;
    m_asking = true;
    const int generation = m_generation;
    m_client->http(u"GET"_s, u"/api/cluster/this-computer"_s)->then(this, [this, generation](const Result &r) {
        if (generation != m_generation)
            return;
        m_asking = false;
        if (r.ok())
            take(r.value.toObject().toVariantMap());
        else if (r.error.kind() == Error::NotFound)
            take({}); // an older controller has no such route
    });
}

void Machines::take(const QVariantMap &answer)
{
    const QVariantMap controller = answer.value(u"controller"_s).toMap();
    const QVariantMap here = answer.value(u"device_id"_s).toString().isEmpty() ? QVariantMap() : answer;
    const auto same = [](const QVariantMap &a, const QVariantMap &b) {
        return a.value(u"device_id"_s) == b.value(u"device_id"_s) && a.value(u"device_name"_s) == b.value(u"device_name"_s);
    };
    if (same(controller, m_controller) && same(here, m_here))
        return;
    m_controller = controller;
    m_here = here;
    Q_EMIT changed();
}

bool Machines::isController(const QVariantMap &row) const
{
    return MachineWords::isController(row);
}

bool Machines::isHere(const QVariantMap &row) const
{
    return MachineWords::isHere(row, m_here, m_controller);
}

QString Machines::name(const QVariantMap &row) const
{
    return MachineWords::name(row, m_controller);
}

QString Machines::label(const QVariantMap &row) const
{
    const QString words = MachineWords::titled(row, m_controller);
    return isHere(row) ? words + u", "_s + tr("this computer") : words;
}

QVariantMap Machines::controller() const
{
    QVariantMap row = m_controller;
    row.insert(u"is_controller"_s, true);
    return row;
}

} // namespace Taos

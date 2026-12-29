// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QString>
#include <QVariantMap>

#include "taosqt/client.h"

namespace Taos {

/// What every app calls a machine. A row about a machine carries `device_id`,
/// `device_name` and `is_controller`; the id decides which machine is meant and
/// the name is only shown. An app never compares "local", "controller" or host
/// names itself: it asks here.
///
/// "This computer" is the one the person sits at, as the controller answers it
/// for this session (`GET /api/cluster/this-computer`). Not known (an older
/// controller, a sign-in that is not a computer's): names only, never a guess.
class TAOSQT_EXPORT Machines : public QObject
{
    Q_OBJECT
public:
    /// The one instance of a client (made on first use, owned by the client).
    static Machines *of(Client *client);

    /// Ask again. Apps call it whenever they reload a list, so a rename shows
    /// without a restart. A controller that cannot be reached changes nothing.
    void refresh();

    bool isController(const QVariantMap &row) const;
    bool isHere(const QVariantMap &row) const;
    /// The machine's name. Never "local"; "Controller" when the controller's is not sent.
    QString name(const QVariantMap &row) const;
    /// name(), with "Controller" and "this computer" beside it where they hold.
    QString label(const QVariantMap &row) const;
    /// The controller itself, for a screen whose figures are all its own.
    QVariantMap controller() const;

Q_SIGNALS:
    void changed();

private:
    explicit Machines(Client *client);
    void take(const QVariantMap &answer);

    Client *m_client;
    QVariantMap m_here, m_controller;
    bool m_asking = false;
    int m_generation = 0;
};

} // namespace Taos

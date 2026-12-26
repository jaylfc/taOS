// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Settings > Lock and screen > Screensaver: what the screensaver may show, per computer account, from the hub's
// own rows (GET /api/settings/cluster-sso/savers, PUT /api/settings/cluster-sso/savers/{node_did}/{local_uid} with
// CSRF, like the other native settings that write to the hub). The rows are the person's own: only their own, no
// agent, no device, no host token and no admin bypass. This page is the only face of them.
//
// This computer's account is found by what the hub offers: the row whose `computer` names this machine. When the
// hub cannot tell which row that is (more than one computer, none named), the rows are listed with their names
// instead, and the person chooses the one to change. The default stays "Nothing readable" (locked_level "none"):
// a row that has not been chosen yet reads as nothing readable.
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"

namespace TaosSettings {

class SaverSettings : public QObject {
    Q_OBJECT
    // "loading", "ready", "empty", "error" (message says why and what to do).
    Q_PROPERTY(QString phase READ phase NOTIFY changed)
    Q_PROPERTY(QString message READ message NOTIFY changed)
    // One entry per computer account the person has a row for:
    // {node_did, local_uid, computer, shown, open_level, locked_level, this_one}
    // `this_one` is true only when the hub named this machine; false when the rows are listed without a choice.
    Q_PROPERTY(QVariantList rows READ rows NOTIFY changed)
    // The row being shown ({} when there is none or the list shows): the face the page binds to.
    Q_PROPERTY(QVariantMap row READ row NOTIFY changed)
    Q_PROPERTY(bool busy READ busy NOTIFY applyChanged)
    Q_PROPERTY(QString applyError READ applyError NOTIFY applyChanged)
    // True while the page shows: (re)loads the rows.
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
public:
    explicit SaverSettings(QObject *parent = nullptr);

    // Tests and screenshots: a client on a fake controller.
    void setClient(Taos::Client *c) { m_client = c; }

    QString phase() const { return m_phase; }
    QString message() const { return m_message; }
    QVariantList rows() const;
    QVariantMap row() const;
    bool busy() const { return m_busy; }
    QString applyError() const { return m_applyError; }
    bool active() const { return m_active; }
    void setActive(bool on);

    Q_INVOKABLE void refresh();
    // Change one switch of the open row. `key`: shown (bool), open_level or locked_level ("all"|"names"|"none").
    Q_INVOKABLE void set(const QString &key, const QVariant &value);
    Q_INVOKABLE void clearApplyError();

signals:
    void changed();
    void applyChanged();
    void activeChanged();

private:
    Taos::Client *client() const;
    void takeRows(const QJsonObject &doc);
    QVariantMap viewOf(const QJsonObject &row) const;

    QPointer<Taos::Client> m_client;
    QVariantList m_rows;
    int m_open = -1;            // which row the face shows (-1: none)
    QString m_phase = QStringLiteral("loading");
    QString m_message;
    bool m_active = false;
    bool m_busy = false;
    QString m_applyError;
};

} // namespace TaosSettings
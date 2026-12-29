// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The list at the side of the Files app: Your devices, Places, Shared, Bin. This computer and its places are
// there with or without the controller; everything held by the controller says when it cannot be reached.
#include <QObject>
#include <QPointer>
#include <QTimer>
#include <QVariantList>

#include "placesources.h"
#include "taosqt/client.h"
#include "taosqt/jsonmodel.h"

namespace Taos::FilesApp {

class PlacesEngine : public QObject
{
    Q_OBJECT
    /// Rows as placesources.h describes them, in group order.
    Q_PROPERTY(Taos::JsonListModel *rows READ rows CONSTANT)
    /// [{group, title, state, text}]: why a group is short, or that it is empty.
    Q_PROPERTY(QVariantList groups READ groups NOTIFY changed)
    /// loading | ready | offline | signedout | refused | error, of the controller's part
    Q_PROPERTY(QString state READ state NOTIFY changed)
    Q_PROPERTY(QString stateText READ stateText NOTIFY changed)
    /// On screen: asked now and again every `refreshMs`.
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(int refreshMs READ refreshMs WRITE setRefreshMs NOTIFY activeChanged)
public:
    explicit PlacesEngine(QObject *parent = nullptr);
    void setClient(Taos::Client *c);
    Taos::JsonListModel *rows() { return &m_rows; }
    QVariantList groups() const { return m_groups; }
    QString state() const { return m_state; }
    QString stateText() const { return stateWords(m_state); }
    bool active() const { return m_active; }
    void setActive(bool on);
    int refreshMs() const { return m_timer.interval(); }
    void setRefreshMs(int ms);
    Q_INVOKABLE void refresh();

Q_SIGNALS:
    void changed();
    void activeChanged();

private:
    Taos::Client *client() const;
    void ask(Source Known::*source, const QString &path, const QString &items);
    void forget();
    void rebuild();

    QPointer<Taos::Client> m_client;
    Taos::JsonListModel m_rows;
    Known m_known;
    QVariantList m_groups;
    QTimer m_timer;
    QString m_state = QStringLiteral("loading");
    bool m_active = false;
    int m_waiting = 0; ///< answers of the present asking still to come
    int m_gen = 0; ///< bumped on every asking: older answers are dropped
};

} // namespace Taos::FilesApp

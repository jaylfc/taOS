// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// How many things wait in the person's Decisions inbox: the number on the Decisions icon. It counts what the Pending
// tab of the Decisions app shows (pending decisions, a pairing request among them, and pending agent access and scope
// requests). Asked when the controller's event stream says something changed and every 30 s; -1 is "unknown".
#include <QByteArray>
#include <QNetworkAccessManager>
#include <QObject>
#include <QPointer>
#include <QTimer>

#include "desktopcreds.h"

class DockModel;
class QNetworkReply;

class DecisionCountSource : public QObject {
    Q_OBJECT
public:
    explicit DecisionCountSource(QObject *parent = nullptr);
    // The one call the dock makes: a source that keeps `model`'s count current.
    static DecisionCountSource *attach(DockModel *model, QObject *parent);
    void start();
    void refresh();
signals:
    void changed(int count);
private:
    void connectStream();
    void streamData();
    void ask(const Taos::Shell::Credentials &c, int step, int sum);
    void finish(int n);
    QNetworkAccessManager m_net;
    QTimer m_poll, m_soon, m_reconnect;
    QPointer<QNetworkReply> m_stream;
    QByteArray m_buf;
    int m_count = -1, m_backoff = 1000;
    bool m_busy = false, m_again = false;
};

// SPDX-License-Identifier: GPL-3.0-or-later
// The HTTPS half of the Moonlight protocol: what the host runs, start, resume, close.
// Every call goes over TLS with our certificate, and only to the pinned host certificate.
#pragma once
#include "identity.h"
#include <QString>
#include <QUrlQuery>
#include <atomic>

struct HostInfo { QString appVersion, gfeVersion; int codecs = 0; int currentApp = 0; };

class Host {
public:
    Host(QString address, int basePort, Identity id, QSslCertificate pinned, std::atomic<bool> *stop)
        : m_address(std::move(address)), m_port(basePort), m_id(std::move(id)), m_pinned(std::move(pinned)), m_stop(stop) {}

    bool info(HostInfo *out, QString *error);
    bool findApp(const QString &title, int *id, QString *error);
    // verb: "launch" or "resume". Gives the address of the stream.
    bool start(const QString &verb, const QUrlQuery &q, QString *rtspUrl, QString *error);
    bool cancel(QString *error);
    // true: the host answered and said no (a retry will not help by itself)
    bool refused() const { return m_refused; }

private:
    bool get(const QString &path, QUrlQuery q, QByteArray *body, QString *error, int timeoutMs = 6000, bool stoppable = true);
    QString m_address;
    int m_port;
    Identity m_id;
    QSslCertificate m_pinned;
    std::atomic<bool> *m_stop;
    bool m_refused = false;
};

// SPDX-License-Identifier: GPL-3.0-or-later
// This device's own certificate and key. Made once; the key never leaves the device.
#pragma once
#include <QSslCertificate>
#include <QSslKey>
struct Identity {
    QSslCertificate cert;
    QSslKey key;
    static bool loadOrCreate(const QString &dir, Identity *out, QString *error);
};

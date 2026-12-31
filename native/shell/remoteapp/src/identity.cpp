// SPDX-License-Identifier: GPL-3.0-or-later
#include "identity.h"

#include <QDir>
#include <QFile>
#include <QSaveFile>

#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/rsa.h>
#include <openssl/x509v3.h>

#include <memory>

static QByteArray take(BIO *b) {
    char *p = nullptr;
    const long n = BIO_get_mem_data(b, &p);
    const QByteArray r(p, qsizetype(n));
    BIO_free(b);
    return r;
}

static bool make(QByteArray *certPem, QByteArray *keyPem) {
    std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)> k(EVP_RSA_gen(2048), EVP_PKEY_free);
    std::unique_ptr<X509, decltype(&X509_free)> x(X509_new(), X509_free);
    if (!k || !x) return false;
    X509_set_version(x.get(), 2);
    ASN1_INTEGER_set(X509_get_serialNumber(x.get()), 1);
    X509_gmtime_adj(X509_getm_notBefore(x.get()), -86400);
    X509_gmtime_adj(X509_getm_notAfter(x.get()), 60L * 60 * 24 * 365 * 20);
    X509_set_pubkey(x.get(), k.get());
    X509_NAME *n = X509_get_subject_name(x.get());
    X509_NAME_add_entry_by_txt(n, "CN", MBSTRING_ASC, reinterpret_cast<const unsigned char *>("taOS remote app"), -1, -1, 0);
    X509_set_issuer_name(x.get(), n);
    if (!X509_sign(x.get(), k.get(), EVP_sha256())) return false;
    BIO *cb = BIO_new(BIO_s_mem()), *kb = BIO_new(BIO_s_mem());
    const bool ok = PEM_write_bio_X509(cb, x.get()) && PEM_write_bio_PrivateKey(kb, k.get(), nullptr, nullptr, 0, nullptr, nullptr);
    *certPem = take(cb);
    *keyPem = take(kb);
    return ok;
}

static bool save(const QString &path, const QByteArray &data, QFile::Permissions p) {
    QSaveFile f(path);
    return f.open(QIODevice::WriteOnly) && f.setPermissions(p) && f.write(data) == data.size() && f.commit();
}

bool Identity::loadOrCreate(const QString &dir, Identity *out, QString *error) {
    const auto mine = QFile::ReadOwner | QFile::WriteOwner;
    const QString cp = dir + "/client.pem", kp = dir + "/client.key";
    if (!QFile::exists(cp) || !QFile::exists(kp)) {
        QByteArray c, k;
        if (!QDir().mkpath(dir) || !QFile::setPermissions(dir, mine | QFile::ExeOwner) || !make(&c, &k) || !save(kp, k, mine) || !save(cp, c, mine)) {
            *error = "Could not make this device's key in " + dir;
            return false;
        }
    }
    QFile cf(cp), kf(kp);
    if (cf.open(QIODevice::ReadOnly)) out->cert = QSslCertificate(cf.readAll());
    if (kf.open(QIODevice::ReadOnly)) out->key = QSslKey(kf.readAll(), QSsl::Rsa);
    if (out->cert.isNull() || out->key.isNull()) {
        *error = "This device's key in " + dir + " cannot be read";
        return false;
    }
    return true;
}

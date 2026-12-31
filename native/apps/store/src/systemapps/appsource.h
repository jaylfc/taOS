// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Contract between the Store pages and every app source (Flathub, Debian, server apps, web apps).
// All calls return at once; answers come as signals. Pages build on this interface (and on the fake in tests).
#include <QObject>
#include <QString>
#include <QStringList>

namespace Taos::Store {

struct AppVersion {
    QString source; // flathub | debian
    QString package, version, licence;
    bool proprietary = false;
    bool verified = false;
    qint64 download = -1;
    qint64 installed = -1;
    qint64 sharedMissing = -1; // -1 = not known
    QStringList access;
};

struct SysApp {
    QString id, name, summary, description, categoryKey, iconPath, homepage, ageRating, keywords;
    bool fitsPhone = false;
    QList<AppVersion> versions; // first = the one Get takes
};

struct InstallRequest {
    QString id, source, place = QStringLiteral("here");
    bool licenceAccepted = false;
};

struct AppUpdate {
    QString id, source, name, from, to;
    qint64 download = -1;
    QStringList newAccess;
};

class AppSource : public QObject {
    Q_OBJECT
public:
    using QObject::QObject;
    virtual QString key() const = 0;
    virtual bool available() const = 0;
    virtual QStringList installedIds() const = 0;
    virtual void prepare() = 0;                    // remote + catalogue there and fresh
    virtual void details(const QString &id) = 0;
    virtual void install(const InstallRequest &r) = 0;
    virtual void remove(const QString &id) = 0;
    virtual void cancel(const QString &id) = 0;
    virtual void checkUpdates() = 0;
    virtual void update(const QString &id) = 0;
    virtual void dataSize(const QString &id) = 0;
    virtual void dataToBin(const QString &id) = 0;
    virtual void unusedShared() = 0;
    virtual void freeUnusedShared() = 0;

Q_SIGNALS:
    void prepared(bool ok, const QString &errorKey);
    void detailsReady(const QString &id, const Taos::Store::AppVersion &version);
    void progress(const QString &id, const QString &step, qint64 done, qint64 total);
    void finished(const QString &id, bool ok, const QString &errorKey, const QString &errorText);
    void updatesReady(const QList<Taos::Store::AppUpdate> &updates);
    void dataSizeReady(const QString &id, qint64 bytes);
    void unusedSharedReady(qint64 bytes);
    void installedChanged();
};
// step: waiting | downloading | installing | removing. errorKey: no-room (errorText = "needed;free" in bytes) | licence | busy |
// network | refused | belongs-to-taos | would-remove | cancelled | failed. A source that cannot do a call answers `failed`, never silence.

} // namespace Taos::Store

Q_DECLARE_METATYPE(Taos::Store::AppVersion)
Q_DECLARE_METATYPE(Taos::Store::SysApp)
Q_DECLARE_METATYPE(Taos::Store::InstallRequest)
Q_DECLARE_METATYPE(Taos::Store::AppUpdate)
Q_DECLARE_METATYPE(QList<Taos::Store::AppUpdate>)

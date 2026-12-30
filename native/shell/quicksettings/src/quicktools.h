// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What quick settings needs to know about the session: is it locked (nothing personal then), who is signed in,
// and which of the programs behind its buttons are really there (no dead buttons).
#include <QDBusConnection>
#include <QObject>
#include <QString>
#include <QUrl>

#include <functional>

#include "lockwatch.h"

class QuickTools : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool locked READ locked NOTIFY changed)
    Q_PROPERTY(QString userName READ userName NOTIFY changed)          // "" while locked
    Q_PROPERTY(QUrl userPicture READ userPicture NOTIFY changed)       // empty while locked or without one
    Q_PROPERTY(bool hasScreenshot READ hasScreenshot NOTIFY changed)
    Q_PROPERTY(bool hasSettings READ hasSettings NOTIFY changed)
public:
    struct Person { QString login, gecos, home, iconsDir = QStringLiteral("/var/lib/AccountsService/icons"); };
    using HasProgram = std::function<bool(const QString &)>;
    static Person currentPerson();

    explicit QuickTools(const QDBusConnection &bus, const Person &person = currentPerson(), HasProgram has = {}, QObject *parent = nullptr);

    bool locked() const { return m_lock.locked(); }
    QString userName() const { return locked() ? QString() : m_name; }
    QUrl userPicture() const { return locked() ? QUrl() : m_picture; }
    bool hasScreenshot() const { return m_screenshot; }
    bool hasSettings() const { return m_settings; }

    Q_INVOKABLE void refresh();   // programs and picture may have been added since

signals:
    void changed();

private:
    Person m_person;
    HasProgram m_has;
    Taos::Pairing::LockWatch m_lock;
    QString m_name;
    QUrl m_picture;
    bool m_screenshot = false, m_settings = false;
};

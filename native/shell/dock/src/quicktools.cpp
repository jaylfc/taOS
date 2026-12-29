// SPDX-License-Identifier: AGPL-3.0-or-later
#include "quicktools.h"

#include <QStandardPaths>
#include <pwd.h>
#include <unistd.h>

#include "usermodel.h"   // the login screen's rules for a person's name and picture

QuickTools::Person QuickTools::currentPerson() {
    Person p;
    if (const passwd *pw = getpwuid(getuid())) {
        p.login = QString::fromLocal8Bit(pw->pw_name);
        p.gecos = QString::fromUtf8(pw->pw_gecos);
        p.home = QString::fromLocal8Bit(pw->pw_dir);
    }
    return p;
}

QuickTools::QuickTools(const QDBusConnection &bus, const Person &person, HasProgram has, QObject *parent)
    : QObject(parent), m_person(person), m_has(std::move(has)), m_lock(bus) {
    if (!m_has)
        m_has = [](const QString &program) { return !QStandardPaths::findExecutable(program).isEmpty(); };
    connect(&m_lock, &Taos::Pairing::LockWatch::lockedChanged, this, &QuickTools::changed);
    refresh();
    m_lock.start();
}

void QuickTools::refresh() {
    m_name = m_person.login.isEmpty() ? QString() : UserDiscovery::displayNameFromGecos(m_person.gecos, m_person.login);
    const QString face = UserDiscovery::findIcon(m_person.login, QString(), m_person.home, m_person.iconsDir);
    m_picture = face.isEmpty() ? QUrl() : QUrl::fromLocalFile(face);
    m_screenshot = m_has(QStringLiteral("spectacle"));
    m_settings = m_has(QStringLiteral("taos-settings"));
    emit changed();
}

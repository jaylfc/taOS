// SPDX-License-Identifier: AGPL-3.0-or-later
#include "menuregistrar.h"

#include <QDBusConnectionInterface>
#include <QDBusServiceWatcher>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>

namespace {
const QString kName = QStringLiteral("com.canonical.AppMenu.Registrar");  // the interface, and the name others ask for
const QString kOwnName = QStringLiteral("org.taos.AppMenu.Registrar");
const QString kPath = QStringLiteral("/com/canonical/AppMenu/Registrar");
constexpr int kMaxRegistrations = 256;
constexpr int kMaxPerProcess = 32;
}  // namespace

MenuRegistrar::MenuRegistrar(const QDBusConnection &bus, const QString &stateFile, QObject *parent)
    : QObject(parent), m_bus(bus), m_stateFile(stateFile) {
    m_clock.start();
    m_settle.setSingleShot(true);
    m_settle.setInterval(450);
    connect(&m_settle, &QTimer::timeout, this, &MenuRegistrar::match);
    m_watch = new QDBusServiceWatcher(this);
    m_watch->setConnection(bus);
    m_watch->setWatchMode(QDBusServiceWatcher::WatchForUnregistration);
    connect(m_watch, &QDBusServiceWatcher::serviceUnregistered, this, &MenuRegistrar::forget);
    connect(this, &MenuRegistrar::changed, this, &MenuRegistrar::tell);
}

void MenuRegistrar::tell() {
    if (!m_active) {
        m_told.clear();  // the apps see the name go
        return;
    }
    for (const MenuRegistration &r : std::as_const(m_regs)) {
        if (!r.ours()) continue;
        const bool drawn = !r.uuid.isEmpty();
        if (m_told.value(r.service + r.path) == drawn) continue;
        m_told.insert(r.service + r.path, drawn);
        QDBusMessage s = QDBusMessage::createTargetedSignal(r.service, kPath, kName, QStringLiteral("Shown"));
        s.setArguments({QVariant::fromValue(QDBusObjectPath(r.path)), drawn});
        m_bus.send(s);
    }
}

MenuRegistrar::~MenuRegistrar() {
    setForeign(false);
    if (m_active) m_bus.unregisterService(kOwnName);
}

void MenuRegistrar::start() {
    m_bus.registerObject(kPath, this, QDBusConnection::ExportScriptableSlots);
    load();
}

void MenuRegistrar::setActive(bool active) {
    if (active == m_active) return;
    if (active) {
        m_active = m_bus.registerService(kOwnName);
    } else {
        m_bus.unregisterService(kOwnName);
        m_active = false;
        const qsizetype before = m_regs.size();
        // Menus that other programs handed over stay: they have them nowhere else.
        m_regs.removeIf([](const MenuRegistration &r) { return r.ours(); });
        if (m_regs.size() != before) save();
    }
    ownForeign();
    emit changed();
}

void MenuRegistrar::setForeign(bool foreign) {
    if (foreign == m_foreign) return;
    m_foreign = foreign;
    ownForeign();
    emit changed();
}

void MenuRegistrar::ownForeign() {
    if (m_active && m_foreign) m_bus.registerService(kName);
    else m_bus.unregisterService(kName);
}

qint64 MenuRegistrar::pidOf(const QString &service) const {
    QDBusConnectionInterface *iface = m_bus.interface();
    if (!iface || service.isEmpty()) return 0;
    const QDBusReply<uint> r = iface->servicePid(service);
    return r.isValid() ? qint64(r.value()) : 0;
}

void MenuRegistrar::RegisterWindow(uint windowId, const QDBusObjectPath &menuObjectPath) {
    if (!calledFromDBus()) return;
    const QString service = message().service();
    const QString path = menuObjectPath.path();
    const qint64 pid = pidOf(service);  // from the bus, never from the caller
    if (pid <= 0 || path.isEmpty() || path.size() > 256) return;
    m_regs.removeIf([&](const MenuRegistration &r) { return r.service == service && r.path == path; });
    m_told.remove(service + path);  // a new announcement starts from "not drawn"
    int mine = 0;
    for (const MenuRegistration &r : std::as_const(m_regs)) mine += r.pid == pid;
    if (m_regs.size() >= kMaxRegistrations || mine >= kMaxPerProcess) return;
    m_regs.append({service, path, pid, windowId, m_clock.elapsed(), QString()});
    m_watch->addWatchedService(service);
    match();
    m_settle.start();
    save();
    emit changed();
}

void MenuRegistrar::UnregisterWindow(uint windowId) {
    if (!calledFromDBus()) return;
    const QString service = message().service();
    const qsizetype before = m_regs.size();
    m_regs.removeIf([&](const MenuRegistration &r) { return r.service == service && r.windowId == windowId; });
    if (m_regs.size() == before) return;
    save();
    emit changed();
}

void MenuRegistrar::UnregisterMenu(const QDBusObjectPath &menuObjectPath) {
    if (!calledFromDBus()) return;
    const QString service = message().service(), path = menuObjectPath.path();
    const qsizetype before = m_regs.size();
    m_regs.removeIf([&](const MenuRegistration &r) { return r.service == service && r.path == path; });
    m_told.remove(service + path);
    if (m_regs.size() == before) return;
    save();
    emit changed();
}

QList<MenuRegistration> MenuRegistrar::unmatched(qint64 pid) const {
    QList<MenuRegistration> out;
    for (const MenuRegistration &r : m_regs)
        if (pid > 0 && r.pid == pid && r.uuid.isEmpty() && !r.ours()) out.append(r);
    return out;
}

void MenuRegistrar::FocusMenu() {
    if (!calledFromDBus()) return;
    const qint64 pid = pidOf(message().service());
    if (pid > 0) emit focusMenuRequested(pid);
}

void MenuRegistrar::forget(const QString &service) {
    m_watch->removeWatchedService(service);
    const qsizetype before = m_regs.size();
    m_regs.removeIf([&](const MenuRegistration &r) { return r.service == service; });
    if (m_regs.size() == before) return;
    save();
    emit changed();
}

void MenuRegistrar::setWindows(const QList<TrackedWindow> &windows) {
    const qint64 now = m_clock.elapsed();
    QList<WindowSeen> seen;
    bool fresh = false;
    for (const TrackedWindow &w : windows) {
        // Only a window of this computer: an app group's or a container's arrives through a proxy process.
        if (w.location != QLatin1String("host") || w.dialog || w.pid <= 0) continue;
        qint64 since = -1;
        for (const WindowSeen &old : std::as_const(m_seen))
            if (old.uuid == w.uuid) since = old.since;
        fresh = fresh || since < 0;
        seen.append({w.uuid, w.pid, since < 0 ? now : since});
    }
    m_seen = seen;
    bool lost = false;
    // A menu whose window is gone waits for another one.
    for (MenuRegistration &r : m_regs) {
        if (r.uuid.isEmpty()) continue;
        bool there = false;
        for (const WindowSeen &w : std::as_const(m_seen)) there = there || (w.uuid == r.uuid && w.pid == r.pid);
        if (!there) r.uuid.clear();
        lost = lost || !there;
    }
    match();
    if (lost) emit changed();
    if (fresh) m_settle.start();
}

void MenuRegistrar::match() {
    if (!menupairing::pair(&m_regs, m_seen, m_clock.elapsed())) return;
    save();
    emit changed();
}

MenuRegistration MenuRegistrar::menuFor(const QString &uuid) const {
    for (const MenuRegistration &r : m_regs)
        if (!uuid.isEmpty() && r.uuid == uuid) return r;
    return {};
}

void MenuRegistrar::save() const {
    if (m_stateFile.isEmpty()) return;
    QJsonArray a;
    for (const MenuRegistration &r : m_regs)
        a.append(QJsonObject{{QStringLiteral("service"), r.service}, {QStringLiteral("path"), r.path},
                             {QStringLiteral("pid"), r.pid}, {QStringLiteral("window"), qint64(r.windowId)},
                             {QStringLiteral("uuid"), r.uuid}});
    QSaveFile f(m_stateFile);
    if (!f.open(QIODevice::WriteOnly)) return;
    f.setPermissions(QFile::ReadOwner | QFile::WriteOwner);
    f.write(QJsonDocument(a).toJson(QJsonDocument::Compact));
    if (!f.commit()) qWarning("taos-bar: cannot save the registered menus to %s", qUtf8Printable(m_stateFile));
}

void MenuRegistrar::load() {
    QFile f(m_stateFile);
    if (m_stateFile.isEmpty() || !f.open(QIODevice::ReadOnly) || f.size() > 256 * 1024) return;
    const QJsonArray a = QJsonDocument::fromJson(f.readAll()).array();
    for (const QJsonValue &v : a) {
        const QJsonObject o = v.toObject();
        MenuRegistration r;
        r.service = o.value(QStringLiteral("service")).toString();
        r.path = o.value(QStringLiteral("path")).toString();
        r.pid = o.value(QStringLiteral("pid")).toInteger();
        r.windowId = uint(o.value(QStringLiteral("window")).toInteger());
        r.uuid = o.value(QStringLiteral("uuid")).toString();
        // Only a connection that is still there and is still that process. taOS apps register again by
        // themselves when the name returns.
        if (r.windowId == 0 || m_regs.size() >= kMaxRegistrations || !r.service.startsWith(QLatin1Char(':'))
            || pidOf(r.service) != r.pid) continue;
        m_watch->addWatchedService(r.service);
        m_regs.append(r);
    }
}

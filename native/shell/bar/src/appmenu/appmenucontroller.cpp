// SPDX-License-Identifier: AGPL-3.0-or-later
#include "appmenucontroller.h"

#include <QProcess>
#include <QTimer>

#include "applaunch.h"
#include "dbusmenuclient.h"

namespace {
constexpr int kMaxTitles = 24;
constexpr int kMaxTitleChars = 40;
constexpr int kMaxRowChars = 96;

QVariantMap appRow(const QString &id, const QString &text) {
    return {{QStringLiteral("id"), id}, {QStringLiteral("text"), text}, {QStringLiteral("enabled"), true}};
}
}  // namespace

AppMenuController::AppMenuController(WindowTracker *windows, MenuRegistrar *registrar, const QDBusConnection &bus,
                                     QObject *parent)
    : QObject(parent), m_windows(windows), m_registrar(registrar), m_bus(bus) {
    connect(windows, &WindowTracker::changed, this, [this] {
        if (m_registrar) m_registrar->setWindows(m_windows->windows());
        update();
    });
    if (registrar) {
        connect(registrar, &MenuRegistrar::changed, this, &AppMenuController::update);
        connect(registrar, &MenuRegistrar::focusMenuRequested, this, [this](qint64 pid) {
            if (pid == m_pid && !m_uuid.isEmpty()) emit focusMenuRequested();
        });
    }
}

AppMenuController::~AppMenuController() = default;

void AppMenuController::clearTarget() {
    m_client.reset();
    m_uuid.clear();
    m_service.clear();
    m_path.clear();
    m_location.clear();
    m_pid = 0;
    m_info = {};
    m_titles.clear();
    m_titleIds.clear();
}

void AppMenuController::update() {
    // Locked, lock state unknown, or no window list: nothing at all.
    const bool blind = m_locked() || !m_windows->known();
    const auto w = blind ? std::nullopt : m_windows->focused();
    if (!blind && !w && m_open) {
        // The open menu has the keyboard. Only a window that is gone ends it.
        for (const TrackedWindow &other : m_windows->windows())
            if (other.uuid == m_uuid) return;
        if (m_uuid.isEmpty()) return;
    }

    QString name, uuid, service, path;
    if (w && !w->isPrivate) {
        uuid = w->uuid;
        if (m_registrar && w->location == QLatin1String("host")) {
            const MenuRegistration reg = m_registrar->menuFor(uuid);
            service = reg.service;
            path = reg.path;
        }
    } else if (!blind && !w) {
        name = tr("Desktop");
    }

    const bool same = uuid == m_uuid && service == m_service && path == m_path;
    if (w) m_output = w->output;
    if (same && !uuid.isEmpty()) return;
    if (same && name == m_appName) return;

    const bool wasOpen = m_open;
    clearTarget();
    ++m_serial;
    m_appName = name;
    if (!uuid.isEmpty()) {
        m_uuid = uuid;
        m_pid = w->pid;
        m_location = w->location;
        m_info = appinfo::lookup(w->appId, w->resClass);
        m_appName = m_info.name;
        m_service = service;
        m_path = path;
        if (!service.isEmpty()) {
            m_client = std::make_unique<DBusMenuClient>(m_bus, service, path);
            connect(m_client.get(), &DBusMenuClient::modelChanged, this, &AppMenuController::rebuild);
            m_client->getLayout(0, -1);
        }
    }
    emit changed();
    ++m_revision;
    emit rowsChanged();
    if (wasOpen) emit targetLost();
}

void AppMenuController::rebuild() {
    if (!m_client) return;
    QStringList titles;
    QList<int> ids;
    const QList<MenuModel::Item> top = m_client->model()->rows(0);
    for (const MenuModel::Item &item : top) {
        const QString text = appinfo::plain(item.label, kMaxTitleChars);
        if (!item.visible || item.isSeparator || text.isEmpty()) continue;
        titles << text;
        ids << item.id;
        if (titles.size() >= kMaxTitles) break;
    }
    ++m_revision;
    if (titles != m_titles || ids != m_titleIds) {
        m_titles = titles;
        m_titleIds = ids;
        emit changed();
    }
    emit rowsChanged();
}

QVariantList AppMenuController::rows(int menu) const {
    if (menu == -1) return appRows();
    if (!m_client || menu < 0 || menu >= m_titleIds.size()) return {};
    int total = 0;
    return rowsBelow(m_titleIds.at(menu), 1, &total);
}

QVariantList AppMenuController::rowsBelow(int parentId, int depth, int *total) const {
    QVariantList out;
    bool separator = false;
    const QList<MenuModel::Item> items = m_client->model()->rows(parentId);
    for (const MenuModel::Item &item : items) {
        if (!item.visible || *total >= MenuCaps::MaxTotalRows) continue;
        if (item.isSeparator) {
            separator = !out.isEmpty();
            continue;
        }
        const QString text = appinfo::plain(item.label, kMaxRowChars);
        if (text.isEmpty()) continue;
        if (separator) out.append(QVariantMap{{QStringLiteral("separator"), true}});
        separator = false;
        ++*total;
        QVariantMap row{{QStringLiteral("id"), QStringLiteral("m:%1").arg(item.id)},
                        {QStringLiteral("text"), text},
                        {QStringLiteral("enabled"), item.enabled},
                        {QStringLiteral("check"), item.toggleType == QLatin1String("none") ? QString() : item.toggleType},
                        {QStringLiteral("checked"), item.toggleState == 1},
                        {QStringLiteral("icon"), item.iconName.contains(QLatin1Char('/')) ? QString() : item.iconName},
                        {QStringLiteral("shortcut"), appinfo::plain(item.shortcut.value(0), 32)
                             .replace(QStringLiteral("Control"), QStringLiteral("Ctrl"))}};
        if (!item.enabled) row.insert(QStringLiteral("reason"), appinfo::plain(item.accessibleDesc, kMaxRowChars));
        if (item.hasSubmenu && depth < MenuCaps::MaxMenuDepth && item.id != parentId) {
            const QVariantList below = rowsBelow(item.id, depth + 1, total);
            row.insert(QStringLiteral("submenu"), true);
            row.insert(QStringLiteral("rows"), below);
        }
        out.append(row);
    }
    return out;
}

void AppMenuController::aboutToShow(int menu) {
    if (!m_client || menu < 0 || menu >= m_titleIds.size()) return;
    m_client->aboutToShow(m_titleIds.at(menu));
}

QStringList AppMenuController::windowsOfTarget() const {
    if (m_location != QLatin1String("host") || m_pid <= 0) return {m_uuid};
    QStringList out;
    for (const TrackedWindow &w : m_windows->windows())
        if (w.pid == m_pid && w.location == m_location) out << w.uuid;
    return out;
}

QVariantList AppMenuController::appRows() const {
    if (m_uuid.isEmpty()) return {};
    QVariantList out;
    if (!m_info.aboutExec.isEmpty()) out << appRow(QStringLiteral("app.about"), tr("About %1").arg(m_appName));
    if (!m_info.settingsExec.isEmpty()) out << appRow(QStringLiteral("app.settings"), tr("Settings"));
    if (!out.isEmpty()) out << QVariantMap{{QStringLiteral("separator"), true}};
    out << appRow(QStringLiteral("app.hide"), tr("Hide %1").arg(m_appName))
        << QVariantMap{{QStringLiteral("separator"), true}}
        << appRow(QStringLiteral("app.quit"), tr("Quit %1").arg(m_appName));
    return out;
}

bool AppMenuController::targetStillFocused() const {
    if (m_uuid.isEmpty() || m_locked()) return false;
    const auto w = m_windows->focused();
    if (w) return w->uuid == m_uuid;
    if (!m_open) return false;
    for (const TrackedWindow &other : m_windows->windows())
        if (other.uuid == m_uuid) return true;
    return false;
}

bool AppMenuController::pressAppRow(const QString &id) {
    if (id == QLatin1String("app.hide") || id == QLatin1String("app.quit")) {
        const QString verb = id == QLatin1String("app.hide") ? QStringLiteral("minimise") : QStringLiteral("close");
        const QStringList all = windowsOfTarget();
        for (const QString &uuid : all) m_windows->verb(verb, uuid);
        return true;
    }
    const QString exec = id == QLatin1String("app.about") ? m_info.aboutExec
                       : id == QLatin1String("app.settings") ? m_info.settingsExec : QString();
    QStringList args = QProcess::splitCommand(exec);
    args.removeIf([](const QString &a) { return a.size() == 2 && a.startsWith(QLatin1Char('%')); });
    if (args.isEmpty()) return false;
    const QString program = args.takeFirst();
    return taos::launchApp(program, args);
}

// Is there an enabled row with this id that leads nowhere further?
static bool pressable(const QVariantList &rows, const QString &id) {
    for (const QVariant &v : rows) {
        const QVariantMap r = v.toMap();
        if (r.value(QStringLiteral("submenu")).toBool()) {
            if (r.value(QStringLiteral("enabled")).toBool() && pressable(r.value(QStringLiteral("rows")).toList(), id))
                return true;
        } else if (r.value(QStringLiteral("id")).toString() == id) {
            return r.value(QStringLiteral("enabled")).toBool();
        }
    }
    return false;
}

bool AppMenuController::press(int serial, const QString &id) {
    if (serial != m_serial || !targetStillFocused()) return false;
    if (id.startsWith(QLatin1String("app."))) return pressable(appRows(), id) && pressAppRow(id);
    if (!m_client) return false;
    bool there = false;
    for (int i = 0; i < m_titleIds.size() && !there; ++i) there = pressable(rows(i), id);
    if (!there) return false;
    // The window gets the keyboard back first: an edit command acts on what has it.
    m_windows->verb(QStringLiteral("focus"), m_uuid);
    m_client->sendEvent(id.mid(2).toInt(), QStringLiteral("clicked"));
    return true;
}

void AppMenuController::choose(int serial, const QString &id) {
    m_choosing = true;
    QTimer::singleShot(120, this, [this, serial, id] {
        press(serial, id);
        m_choosing = false;
        setOpen(false);
    });
}

void AppMenuController::setOpen(bool open) {
    if (open == m_open || (!open && m_choosing)) return;
    m_open = open;
    if (!open) update();
}

void AppMenuController::giveBackFocus() {
    if (!m_uuid.isEmpty() && !m_locked()) m_windows->verb(QStringLiteral("focus"), m_uuid);
}

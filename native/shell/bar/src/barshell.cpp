// SPDX-License-Identifier: AGPL-3.0-or-later
#include "barshell.h"

#include <QDBusConnection>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQuickImageProvider>
#include <QtQml>

#include "appmenu/appmenucontroller.h"
#include "barmanager.h"
#include "barprefs.h"
#include "lockwatch.h"
#include "menuhost.h"
#include "tray/statusicons.h"

namespace {
// image://statusicons/<revision>/<id>
class StatusImages : public QQuickImageProvider {
public:
    explicit StatusImages(const StatusIcons *icons) : QQuickImageProvider(QQuickImageProvider::Image), m_icons(icons) {}
    QImage requestImage(const QString &id, QSize *size, const QSize &) override {
        const QImage image = m_icons->icon(id.section(QLatin1Char('/'), 1));
        if (size) *size = image.size();
        return image;
    }

private:
    const StatusIcons *m_icons;
};

QString json(const QVariant &v) {
    return QStringLiteral("ok ") + QString::fromUtf8(QJsonDocument::fromVariant(v).toJson(QJsonDocument::Compact));
}
}  // namespace

BarShell::BarShell(Taos::Pairing::LockWatch *lock, MenuHost *host, QObject *parent) : QObject(parent), m_host(host), m_lock(lock) {
    const QDBusConnection bus = QDBusConnection::sessionBus();
    const QString runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    m_windows = std::make_unique<WindowTracker>(bus);
    m_registrar = std::make_unique<MenuRegistrar>(
        bus, runtime.isEmpty() ? QString() : runtime + QStringLiteral("/taos-bar-menus.json"));
    m_menu = std::make_unique<AppMenuController>(m_windows.get(), m_registrar.get(), bus);
    m_menu->setLockProbe([lock] { return lock->locked(); });
    connect(lock, &Taos::Pairing::LockWatch::lockedChanged, m_menu.get(), &AppMenuController::update);
    connect(host, &MenuHost::openChanged, this, [this] {
        m_menu->setOpen(m_host->isOpen() && m_host->menuKind() == QLatin1String("app"));
    });
    m_prefs = std::make_unique<BarPrefs>();
    m_status = std::make_unique<StatusIcons>(bus);
    m_status->setLockProbe([lock] { return lock->locked(); });
    connect(lock, &Taos::Pairing::LockWatch::lockedChanged, m_status.get(), &StatusIcons::refresh);
    m_registrar->start();
    m_windows->start();
}

BarShell::~BarShell() = default;

void BarShell::registerQml() {
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "AppMenu", m_menu.get());
    qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "StatusIcons", m_status.get());
}

void BarShell::attach(BarManager *bars) {
    m_bars = bars;
    connect(bars, &BarManager::surfacesChanged, this, &BarShell::apply);
    // The window under an open menu changed or went: close it, never draw another app's rows under it.
    connect(m_menu.get(), &AppMenuController::targetLost, bars, [bars] {
        if (bars->openKind() == QLatin1String("app")) bars->closeMenu();
    });
    bars->engine()->addImageProvider(QStringLiteral("statusicons"), new StatusImages(m_status.get()));
    connect(m_prefs.get(), &BarPrefs::changed, this, &BarShell::apply);
    connect(m_status.get(), &StatusIcons::changed, this, &BarShell::remember);
    // An icon menu never outlives its icon, and nothing of a program stays open over a lock screen.
    connect(m_status.get(), &StatusIcons::gone, bars, [this](const QString &id) {
        if (m_bars->openKind() == QLatin1String("status") && m_host->statusId() == id) m_bars->closeMenu();
    });
    connect(m_lock, &Taos::Pairing::LockWatch::lockedChanged, bars, [this] {
        const QString kind = m_bars->openKind();
        if (m_lock->locked() && (kind == QLatin1String("status") || kind == QLatin1String("app"))) m_bars->closeMenu();
    });
    apply();
}

// The names are owned only while a top bar draws what they bring: else programs keep menus and icons their way.
void BarShell::apply() {
    const bool shown = m_bars && m_bars->showsAppMenus();
    m_registrar->setForeign(m_prefs->foreignMenus());
    m_registrar->setActive(shown && m_prefs->globalMenu());
    m_status->setOrder(m_prefs->statusOrder());
    m_status->setActive(shown && m_prefs->statusIcons());
}

// The order and names Settings lists; a new icon goes to the end.
void BarShell::remember() {
    QVariantMap running;
    const QVariantList items = m_status->items();
    for (const QVariant &v : items)
        running.insert(v.toMap().value(QStringLiteral("id")).toString(), v.toMap().value(QStringLiteral("name")));
    m_prefs->remember(running);
}

QString BarShell::command(const QStringList &w) {
    if (m_lock->locked()) return QStringLiteral("error: the desktop is locked");
    const QString area = w.value(0), verb = w.value(1);
    const QString usage = QStringLiteral("error: use menu list|press <serial> <id>|focus, status list|menu <id>|press <id> <row>|"
                                         "activate <id>|secondary <id>, prefs [set global-menu|foreign-menus|status-icons on|off|status-order a,b]");
    if (area == QLatin1String("menu")) {
        if (verb == QLatin1String("list")) {
            QVariantList menus;
            if (m_menu->hasAppMenu())
                menus.append(QVariantMap{{"menu", m_menu->appName()}, {"items", m_menu->rows(-1)}});
            for (int i = 0; i < m_menu->titles().size(); ++i) {
                m_menu->aboutToShow(i);
                menus.append(QVariantMap{{"menu", m_menu->titles().at(i)}, {"items", m_menu->rows(i)}});
            }
            return json(QVariantMap{{"app", m_menu->appName()}, {"serial", m_menu->serial()}, {"menus", menus}});
        }
        // The serial of the list names the window: a press never reaches another app than the one listed.
        if (verb == QLatin1String("press") && w.size() == 4)
            return m_menu->press(w.at(2).toInt(), w.at(3))
                ? QStringLiteral("ok") : QStringLiteral("error: that row is gone, disabled, or another window has the focus");
        if (verb == QLatin1String("focus")) {
            m_menu->requestFocusMenu();
            return QStringLiteral("ok");
        }
        return usage;
    }
    if (area == QLatin1String("status")) {
        if (verb == QLatin1String("list")) return json(m_status->items());
        const QString id = w.value(2);
        bool known = false;
        for (const QVariant &v : m_status->items()) known = known || v.toMap().value("id").toString() == id;
        if (!known) return QStringLiteral("error: no status icon '%1' (see status list)").arg(id);
        if (verb == QLatin1String("menu")) {
            m_status->openMenu(id);
            return json(m_status->rows(id));
        }
        if (verb == QLatin1String("press") && w.size() == 4)
            return m_status->press(id, w.at(3))
                ? QStringLiteral("ok") : QStringLiteral("error: no enabled row with that id (run status menu first)");
        if (verb == QLatin1String("activate")) { m_status->activate(id); return QStringLiteral("ok"); }
        if (verb == QLatin1String("secondary")) { m_status->secondaryActivate(id); return QStringLiteral("ok"); }
        return usage;
    }
    if (verb.isEmpty())
        return json(QVariantMap{{"globalMenu", m_prefs->globalMenu()}, {"statusIcons", m_prefs->statusIcons()},
                                {"statusOrder", m_prefs->statusOrder()}, {"foreignMenus", m_prefs->foreignMenus()}});
    const QString key = w.value(2), value = w.value(3);
    if (verb != QLatin1String("set") || value.isEmpty()) return usage;
    if (key == QLatin1String("status-order")) {
        m_prefs->setStatusOrder(value.split(QLatin1Char(','), Qt::SkipEmptyParts));
        return QStringLiteral("ok");
    }
    if (value != QLatin1String("on") && value != QLatin1String("off")) return usage;
    if (key == QLatin1String("global-menu")) m_prefs->setGlobalMenu(value == QLatin1String("on"));
    else if (key == QLatin1String("foreign-menus")) m_prefs->setForeignMenus(value == QLatin1String("on"));
    else if (key == QLatin1String("status-icons")) m_prefs->setStatusIcons(value == QLatin1String("on"));
    else return usage;
    return QStringLiteral("ok");
}

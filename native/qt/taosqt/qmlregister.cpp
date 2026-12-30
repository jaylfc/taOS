// SPDX-License-Identifier: AGPL-3.0-or-later
// Compiled only when Qt Qml is available (TAOSQT_WITH_QML).
#include <QtQml/qqml.h>
#include <QJSEngine>
#include <QJSValue>

#include "taosqt/api.h"
#include "taosqt/client.h"
#include "taosqt/eventstream.h"
#include "taosqt/jsonmodel.h"
#include "taosqt/livequery.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"
#include "taosqt/windowcontrol.h"
#include "taosqt/qmlapp.h"

#ifdef TAOSQT_WITH_MENU
#include <QDBusConnection>
#include <QGuiApplication>
#include "menuexporter.h"
namespace {
// The window's menus on the person's session bus. An offscreen window (tests, renders) has no bar: no bus at all.
QDBusConnection menuBus() {
    return QGuiApplication::platformName() == QLatin1String("offscreen") ? QDBusConnection(QStringLiteral("none"))
                                                                        : QDBusConnection::sessionBus();
}
class SessionMenuExport : public MenuExporter {
public:
    explicit SessionMenuExport(QObject *parent = nullptr) : MenuExporter(menuBus(), parent) {}
};
}  // namespace
#endif

namespace Taos {

void registerQmlTypes()
{
    const char *uri = "Taos";
    qmlRegisterUncreatableType<Client>(uri, 1, 0, "Client", QStringLiteral("owned by the Session"));
    qmlRegisterUncreatableType<Session>(uri, 1, 0, "Session", QStringLiteral("created by the app"));
    qmlRegisterUncreatableType<EventStream>(uri, 1, 0, "EventStream", QStringLiteral("created by C++"));
    // for TaosStyle.phoneRoom: asked once by each engine, when its style is first used
    qmlRegisterSingletonType(uri, 1, 0, "PhoneChrome", [](QQmlEngine *, QJSEngine *js) {
        QJSValue o = js->newObject();
        o.setProperty(QStringLiteral("on"), phoneChrome());
        return o;
    });
    // for TaosWindow: who draws the window frame
    qmlRegisterSingletonType(uri, 1, 0, "WindowFrame", [](QQmlEngine *, QJSEngine *js) {
        QJSValue o = js->newObject();
        o.setProperty(QStringLiteral("byDesktop"), desktopDrawsFrame());
        return o;
    });
#ifdef TAOSQT_WITH_MENU
    qmlRegisterType<SessionMenuExport>(uri, 1, 0, "MenuExport"); // TaosAppMenu.qml
#endif
    qmlRegisterType<WindowControl>(uri, 1, 0, "WindowControl"); // the title bar buttons; needs no setup
    qmlRegisterType<LiveQuery>(uri, 1, 0, "LiveQuery"); // declared in QML, uses the default Client
    qmlRegisterUncreatableType<JsonListModel>(uri, 1, 0, "JsonListModel", QStringLiteral("created by C++"));
    // Named TaosError: a QML type called Error would shadow the JavaScript global.
    qmlRegisterUncreatableMetaObject(Error::staticMetaObject, uri, 1, 0, "TaosError", QStringLiteral("enum only"));
}

} // namespace Taos

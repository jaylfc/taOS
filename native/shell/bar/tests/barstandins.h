// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the bar's QML asks for besides Theme and MenuHost, with fixed answers: a phone with a battery at 100 %, a
// display and two tray icons. A call of a stand-in's method counts up its property "calls".
#include <QtQml>

inline QVariantMap trayIcon(const QString &id) {
    return {{"id", id}, {"name", id}, {"description", QString()}, {"icon", QString()}, {"symbolic", false},
            {"attention", false}, {"hasMenu", false}, {"itemIsMenu", false}};
}

inline void registerBarStandIns(bool homePanel) {
    auto jsObj = [&](const QVariantMap &props, const QStringList &methods = {}) {
        return [props, methods](QQmlEngine *, QJSEngine *js) {
            QJSValue o = js->newObject();
            for (auto it = props.cbegin(); it != props.cend(); ++it)
                o.setProperty(it.key(), js->toScriptValue(it.value()));
            for (const QString &m : methods)
                o.setProperty(m, js->evaluate(QStringLiteral("(function(){ this.calls = (this.calls || 0) + 1 })")));
            return o;
        };
    };

    qmlRegisterSingletonType("Taos.Bar", 1, 0, "DockPresence",
                             jsObj({{"activeOutputs", QVariantList()}}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "DesktopView",
                             jsObj({{"overview", false}}, QStringList{"toggle"}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "Launcher",
                             jsObj({}, QStringList{"launch"}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "Network",
                             jsObj({{"description", QString("Network")}, {"kind", 0}, {"strength", 3}}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "Audio",
                             jsObj({{"description", QString("Audio")}, {"level", 50}, {"hasOutput", true},
                                    {"muted", false}, {"percent", 50}}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "Battery",
                             jsObj({{"present", true}, {"description", QString("Battery")}, {"percent", 100},
                                    {"charging", false}}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "Clock",
                             jsObj({{"date", QString("Mon 1 Jan")}, {"time", QString("12:00")}}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "Display",
                             jsObj({{"outputs", QVariantList{QVariantMap{{"name", "DSI-1"}}}}}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "StatusIcons",
                             jsObj({{"items", QVariantList{trayIcon("one"), trayIcon("two")}}}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "Workspaces",
                             jsObj({{"list", QVariantList()}}));
    qmlRegisterSingletonType("Taos.Bar", 1, 0, "SystemMenu",
                             jsObj({{"canOpenHomePanel", homePanel}}, QStringList{"openHomePanel"}));
}

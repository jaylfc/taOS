// SPDX-License-Identifier: AGPL-3.0-or-later
// A plugin engine for the host's tests. Its mode is the file $TAOS_PLUGIN_DATA/mode (default "ok"):
//   ok       takes its bus name, answers GetState, records each Invoke in $TAOS_PLUGIN_DATA/invokes.log
//   crash    exits with status 3 at once (counts its starts in $TAOS_PLUGIN_DATA/starts.log)
//   garbage  like ok, but every state value has the wrong type
//   stubborn like ok, but ignores SIGTERM (only a kill stops it)
#include <QCoreApplication>
#include <QDBusAbstractAdaptor>
#include <QDBusConnection>
#include <QDBusVariant>
#include <QFile>
#include <QTimer>
#include <signal.h>

class Engine : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.taos.Plugin1")
public:
    QString data, mode;
    QVariantMap state;
public slots:
    Q_SCRIPTABLE QVariantMap GetState() { return state; }
    Q_SCRIPTABLE void Invoke(const QString &action, const QDBusVariant &value) {
        QFile f(data + QStringLiteral("/invokes.log"));
        if (f.open(QIODevice::Append)) f.write((action + QLatin1Char(' ') + value.variant().toString() + QLatin1Char('\n')).toUtf8());
        if (action == QLatin1String("setMode")) state[QStringLiteral("mode")] = value.variant().toString();
        if (action == QLatin1String("setOn")) state[QStringLiteral("on")] = value.variant().toBool();
        if (action == QLatin1String("rename")) state[QStringLiteral("name")] = value.variant().toString();
        emit StateChanged(state);
    }
signals:
    Q_SCRIPTABLE void StateChanged(const QVariantMap &state);
};

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    Engine e;
    e.data = qEnvironmentVariable("TAOS_PLUGIN_DATA");
    {
        QFile s(e.data + QStringLiteral("/starts.log"));
        if (s.open(QIODevice::Append)) s.write("start\n");
    }
    QFile m(e.data + QStringLiteral("/mode"));
    e.mode = m.open(QIODevice::ReadOnly) ? QString::fromUtf8(m.readAll()).trimmed() : QStringLiteral("ok");
    if (e.mode == QLatin1String("crash")) return 3;
    if (e.mode == QLatin1String("stubborn")) signal(SIGTERM, SIG_IGN);
    if (e.mode == QLatin1String("garbage")) {
        e.state = {{QStringLiteral("present"), QStringLiteral("yes")}, {QStringLiteral("left"), QStringLiteral("eighty")},
                   {QStringLiteral("modes"), 42}, {QStringLiteral("mode"), QVariantList{1, 2}}, {QStringLiteral("on"), QStringLiteral("true")},
                   {QStringLiteral("name"), QVariantMap{{QStringLiteral("x"), 1}}}};
    } else {
        e.state = {{QStringLiteral("present"), true}, {QStringLiteral("ready"), true}, {QStringLiteral("name"), QStringLiteral("Demo Buds")},
                   {QStringLiteral("model"), QStringLiteral("<b>Demo</b> Model")}, {QStringLiteral("left"), 80}, {QStringLiteral("right"), 75},
                   {QStringLiteral("case"), -1}, {QStringLiteral("rightCharging"), true},
                   {QStringLiteral("modes"), QStringList{QStringLiteral("off"), QStringLiteral("on"), QStringLiteral("listen"), QStringLiteral("adaptive")}}, {QStringLiteral("mode"), QStringLiteral("off")},
                   {QStringLiteral("on"), true}};
    }
    QDBusConnection bus = QDBusConnection::sessionBus();
    bus.registerObject(QStringLiteral("/org/taos/Plugin"), &e, QDBusConnection::ExportScriptableSlots | QDBusConnection::ExportScriptableSignals);
    if (!bus.registerService(qEnvironmentVariable("TAOS_PLUGIN_BUS_NAME"))) return 4;
    return app.exec();
}
#include "fakeengine.moc"

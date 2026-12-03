// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-default-apps-picker: asks the person which app should open a link, and prints the chosen app's id.
//   taos-default-apps-picker --kind browser --url <url> --from <group> --mode once|always --candidates <json>
// Exit 0 with the id on stdout when one is chosen, 1 when the person cancels. Started by `taos-appgroups` (the link
// service) when no app is chosen yet; the choice is remembered by the engine, not here.
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickWindow>
#include <QTextStream>
#include <QTimer>
#include <QUrl>
#include <QtQml/qqml.h>

#include "taosqt/app.h"
#include "taosqt/appcontext.h"
#include "taosqt/client.h"
#include "taosqt/desktopsession.h"
#include "taosqt/qmlregister.h"

#include "theme.h"
#include "thememanager.h"

using namespace Qt::StringLiterals;

namespace {

class PickerArgs : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString kind MEMBER m_kind CONSTANT)
    Q_PROPERTY(QString mode MEMBER m_mode CONSTANT)
    Q_PROPERTY(QString displayUrl MEMBER m_display CONSTANT)
    Q_PROPERTY(QVariantList candidates MEMBER m_cands CONSTANT)
public:
    QString m_kind = u"browser"_s, m_mode = u"once"_s, m_display;
    QVariantList m_cands;
    Q_INVOKABLE void choose(const QString &id)
    {
        QTextStream(stdout) << id << Qt::endl;
        QCoreApplication::exit(0);
    }
    Q_INVOKABLE void cancel() { QCoreApplication::exit(1); }
    Q_INVOKABLE void openSettings() { QProcess::startDetached(u"taos-settings"_s, {u"--section"_s, u"defaults"_s}); }
};

// What the person sees of the link: scheme and address, never the query (it can carry a sign-in token).
QString displayOf(const QString &url)
{
    const QUrl u(url);
    if (!u.isValid() || u.host().isEmpty())
        return u.scheme() + u"://"_s;
    return u.scheme() + u"://"_s + u.host() + (u.port() > 0 ? u":%1"_s.arg(u.port()) : QString()) + (u.path().size() > 1 ? u.path() : QString());
}

} // namespace

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    Taos::App::configure({u"my.taos.defaultpicker"_s, u"Choose an app"_s, u"0.1"_s});
    PickerArgs args;
    const QStringList a = app.arguments().mid(1);
    QString url;
    for (int i = 0; i + 1 < a.size(); i += 2) {
        if (a[i] == u"--kind"_s) args.m_kind = a[i + 1];
        else if (a[i] == u"--mode"_s) args.m_mode = a[i + 1];
        else if (a[i] == u"--url"_s) url = a[i + 1];
        else if (a[i] == u"--candidates"_s)
            args.m_cands = QJsonDocument::fromJson(a[i + 1].toUtf8()).array().toVariantList();
    }
    args.m_display = displayOf(url);
    if (args.m_cands.isEmpty()) {
        QTextStream(stderr) << "taos-default-apps-picker: no candidates given\n";
        return 2;
    }

    // Only the theme: no display, sound or network engine is started for a dialog.
    Theme theme;
    Style style(&theme);
    ThemeManager::Options to;
    to.pinnedTheme = qEnvironmentVariable("TAOS_THEME");
    to.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT");
    to.reduceMotion = qEnvironmentVariableIsSet("TAOS_REDUCE_MOTION");
    ThemeManager themes(&theme, to);
    QString themeErr;
    if (!themes.start(&themeErr))
        qWarning("taos-default-apps-picker: theme not loaded (%s)", qUtf8Printable(themeErr));

    Taos::ClientOptions copts;
    Taos::Session session(copts);
    session.setTokenSource(new Taos::DesktopSessionTokenSource);
    Taos::setDefaultClient(session.client());
    Taos::registerQmlTypes();
    Taos::AppContext context(&session, u"my.taos.defaultpicker"_s);
    context.setStyle(&style);

    QQmlApplicationEngine engine;
    context.setEngine(&engine);
    qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
    engine.addImportPath(u"qrc:/taos/qml"_s);
    engine.rootContext()->setContextProperty(u"PickerArgs"_s, &args);
    engine.load(QUrl(u"qrc:/my.taos.settings/AppPicker.qml"_s));
    if (engine.rootObjects().isEmpty())
        return 1;
    auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().value(0));
    session.start();

    if (qEnvironmentVariableIsSet("TAOS_SCREENSHOT") && window) {
        const QStringList sz = qEnvironmentVariable("TAOS_SCREENSHOT_SIZE").split(u'x');
        if (sz.size() == 2)
            window->resize(sz[0].toInt(), sz[1].toInt());
        QTimer::singleShot(qEnvironmentVariableIntValue("TAOS_SCREENSHOT_DELAY_MS") > 0 ? qEnvironmentVariableIntValue("TAOS_SCREENSHOT_DELAY_MS") : 1500, &app, [&app, window] {
            app.exit(window->grabWindow().save(qEnvironmentVariable("TAOS_SCREENSHOT")) ? 0 : 3);
        });
    }
    return app.exec();
}

#include "pickermain.moc"

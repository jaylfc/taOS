// SPDX-License-Identifier: AGPL-3.0-or-later
#include "viewloader.h"

#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <cstdio>

#include "formfactor.h"

bool taos::loadView(QQuickView *view, const QUrl &qml, const char *what, const QVariantMap &props, QString *errors) {
    QQmlEngine *engine = view->engine();
    auto *ctx = new QQmlContext(engine->rootContext(), view);
    ctx->setContextProperty(QStringLiteral("FormFactor"), FormFactor::forWindow(view, view));
    auto *component = new QQmlComponent(engine, qml, view);
    QObject *root = component->createWithInitialProperties(props, ctx);
    if (!qobject_cast<QQuickItem *>(root)) {
        QStringList lines;
        for (const auto &e : component->errors()) lines << e.toString();
        if (lines.isEmpty()) lines << QStringLiteral("%1: the root is not an Item").arg(qml.toString());
        if (errors) *errors = lines.join(QLatin1Char('\n'));
        else for (const QString &l : std::as_const(lines)) fprintf(stderr, "%s: %s\n", what, qPrintable(l));
        delete root;
        return false;
    }
    view->setContent(qml, component, root);
    return true;
}

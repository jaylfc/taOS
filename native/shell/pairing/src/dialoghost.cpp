// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dialoghost.h"

#include <QLoggingCategory>

#include <QGuiApplication>
#include <QQmlEngine>
#include <QQmlError>
#include <QQuickView>
#include <QScreen>
#include <QtQml>

#include <cstdio>

#include "pairingcontroller.h"
#include "qritem.h"

namespace Taos::Pairing {

void registerQmlTypes()
{
    qmlRegisterType<QrItem>("Taos.Pairing", 1, 0, "QrView");
}

namespace {
QLoggingCategory::CategoryFilter previousFilter = nullptr;

// Qt's text shaper, when its debug output is on, prints every string it draws, and the PIN is one. It stays off
// in a program that shows the PIN, whatever the logging rules say.
void noTextInTheLog(QLoggingCategory *category)
{
    if (previousFilter)
        previousFilter(category);
    if (qstrncmp(category->categoryName(), "qt.text", 7) == 0)
        category->setEnabled(QtDebugMsg, false);
}
} // namespace

DialogHost::DialogHost(PairingController *pairing, QQmlEngine *engine, Placer placeSurface, Keyboard giveKeyboard,
                       QObject *parent)
    : QObject(parent), m_pairing(pairing), m_engine(engine), m_place(std::move(placeSurface)),
      m_keyboard(std::move(giveKeyboard))
{
    static const bool installed = [] {
        previousFilter = QLoggingCategory::installFilter(noTextInTheLog);
        return true;
    }();
    Q_UNUSED(installed)
    connect(pairing, &PairingController::changed, this, &DialogHost::sync);
    connect(qGuiApp, &QGuiApplication::screenRemoved, this, [this](QScreen *s) {
        if (m_view && m_view->screen() == s)
            close();
        QMetaObject::invokeMethod(this, &DialogHost::sync, Qt::QueuedConnection);
    });
    connect(qGuiApp, &QGuiApplication::primaryScreenChanged, this, [this] {
        close();
        sync();
    });
}

DialogHost::~DialogHost() { delete m_view; }

void DialogHost::sync()
{
    if (m_pairing->view() == PairingController::Hidden) {
        close();
        return;
    }
    if (!m_view) {
        if (QScreen *s = QGuiApplication::primaryScreen())
            open(s);
    }
}

void DialogHost::open(QScreen *screen)
{
    auto *v = new QQuickView(m_engine, nullptr);
    v->setScreen(screen);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeViewToRootObject);
    v->setTitle(QStringLiteral("Pair a new device"));
    v->setInitialProperties({{QStringLiteral("pairing"), QVariant::fromValue<QObject *>(m_pairing)}});
    v->setSource(QUrl(QStringLiteral("qrc:/taos/pairing/qml/PairDialog.qml")));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors())
            fprintf(stderr, "taos-bar: pairing qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    v->create(); // the platform window must exist before the layer surface can be configured
    if (m_place)
        m_place(v, screen);
    m_view = v;
    m_hasKeyboard = false;
    v->installEventFilter(this);
    v->show();
}

void DialogHost::takeKeyboard()
{
    if (!m_view || m_hasKeyboard)
        return;
    m_hasKeyboard = true;
    if (m_keyboard)
        m_keyboard(m_view);
    m_view->requestActivate();
}

bool DialogHost::eventFilter(QObject *watched, QEvent *event)
{
    if (watched == m_view && (event->type() == QEvent::MouseButtonPress || event->type() == QEvent::TouchBegin))
        takeKeyboard();
    return false; // the press still reaches the button under it
}

void DialogHost::close()
{
    if (!m_view)
        return;
    QQuickView *v = m_view;
    m_view = nullptr;
    v->hide();
    v->deleteLater(); // may run from inside the dialog's own button
}

} // namespace Taos::Pairing

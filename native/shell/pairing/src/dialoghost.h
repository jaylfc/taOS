// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Puts the pairing dialog on the main screen while there is something to show, as a layer surface above
// the windows, and takes it away again. It reserves nothing and dims nothing.
#include <QObject>
#include <QPointer>
#include <QQuickView>
#include <functional>

class QQmlEngine;
class QScreen;

namespace Taos::Pairing {

class PairingController;

/// QML types of the dialog (QrView in Taos.Pairing). Call once per process.
void registerQmlTypes();

class DialogHost : public QObject
{
    Q_OBJECT
public:
    /// `placeSurface` configures the view's platform window before it is shown (layer shell in the bar); it
    /// must not give it the keyboard. `giveKeyboard` does that later, when the person asks for it.
    using Keyboard = std::function<void(QQuickView *)>;
    using Placer = std::function<void(QQuickView *, QScreen *)>;
    DialogHost(PairingController *pairing, QQmlEngine *engine, Placer placeSurface, Keyboard giveKeyboard = {},
               QObject *parent = nullptr);
    ~DialogHost() override;
    QQuickView *view() const { return m_view; }
    /// A press on the dialog, or its key: from here on it takes the keyboard.
    void takeKeyboard();
    bool eventFilter(QObject *watched, QEvent *event) override;

private:
    void sync();
    void open(QScreen *screen);
    void close();

    PairingController *m_pairing;
    QQmlEngine *m_engine;
    Placer m_place;
    Keyboard m_keyboard;
    bool m_hasKeyboard = false;
    QPointer<QQuickView> m_view;
};

} // namespace Taos::Pairing

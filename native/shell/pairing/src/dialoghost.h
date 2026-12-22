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
    /// `placeSurface` configures the view's platform window before it is shown (layer shell in the bar).
    using Placer = std::function<void(QQuickView *, QScreen *)>;
    DialogHost(PairingController *pairing, QQmlEngine *engine, Placer placeSurface, QObject *parent = nullptr);
    ~DialogHost() override;
    QQuickView *view() const { return m_view; }

private:
    void sync();
    void open(QScreen *screen);
    void close();

    PairingController *m_pairing;
    QQmlEngine *m_engine;
    Placer m_place;
    QPointer<QQuickView> m_view;
};

} // namespace Taos::Pairing

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the toast QML sees as the `Toasts` singleton: the model, the settings, and the two things the surface
// itself must do for a toast (take the keyboard while a reply is typed, open the Notifications app).
#include <QObject>
#include <QQuickImageProvider>
#include <functional>

class ToastModel;
class ToastSettings;

class ToastController : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QObject *model READ modelObject CONSTANT)
    Q_PROPERTY(QObject *settings READ settingsObject CONSTANT)
    Q_PROPERTY(bool keyboard READ keyboard NOTIFY keyboardChanged)
public:
    ToastController(ToastModel *model, ToastSettings *settings, QObject *parent = nullptr);
    QObject *modelObject() const;
    QObject *settingsObject() const;
    bool keyboard() const { return m_keyboard; }
    /// Tests replace how an app is started.
    void setLauncher(std::function<bool(const QString &program)> launch) { m_launch = std::move(launch); }

    /// A reply field opened (on) or closed (off): the surface asks the compositor for focus only then. The layer
    /// shell interactivity itself stays OnDemand while a surface is mapped (a toast can always be reached with
    /// the keyboard); this only decides when the surface *takes* the keyboard.
    Q_INVOKABLE void requestKeyboard(bool on);
    /// The overflow line: the Notifications app holds everything.
    Q_INVOKABLE void openHistory();

Q_SIGNALS:
    void keyboardChanged();

private:
    ToastModel *m_model;
    ToastSettings *m_settings;
    bool m_keyboard = false;
    std::function<bool(const QString &)> m_launch;
};

/// `image://toasticon/<name or absolute path or file:// url>`: a theme icon or an image file; an empty pixmap when
/// there is none (the QML draws the app's initial then).
class ToastIconProvider : public QQuickImageProvider
{
public:
    ToastIconProvider() : QQuickImageProvider(QQuickImageProvider::Pixmap) {}
    QPixmap requestPixmap(const QString &id, QSize *size, const QSize &requested) override;
};

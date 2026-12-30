// SPDX-License-Identifier: AGPL-3.0-or-later
#include "windowpreviews.h"

#include "dockcontroller.h"

WindowPreviews::WindowPreviews(DockController *dock, const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_dock(dock), m_bus(bus), m_lock(bus) {
    for (QTimer *t : {&m_delay, &m_grace}) t->setSingleShot(true);
    m_grace.setInterval(kGraceMs);
    m_refresh.setInterval(kRefreshMs);
    connect(&m_delay, &QTimer::timeout, this, [this] { show(m_pendingKey); });
    connect(&m_grace, &QTimer::timeout, this, &WindowPreviews::dismiss);
    connect(&m_refresh, &QTimer::timeout, this, [this] { pictureRound(true); });
    connect(&m_lock, &Taos::Pairing::LockWatch::lockedChanged, this, [this](bool locked) { if (locked) dismiss(); });
    m_lock.start();
    // The dock's model is updated by the dock's own connection, made before this one.
    connect(dock->engine(), &WindowEngine::windowsChanged, this, [this] {
        if (!m_open) return;
        if (!allowed()) dismiss(); else rebuild();
    });
    connect(dock, &DockController::menuRequested, this, &WindowPreviews::dismiss);
    connect(dock, &DockController::quickSettingsRequested, this, &WindowPreviews::dismiss);
    connect(dock, &DockController::editingChanged, this, &WindowPreviews::dismiss);
    connect(dock, &DockController::keyboardActiveChanged, this, [this] { if (!m_dock->keyboardActive() && m_keyboard) dismiss(); });
    connect(dock->settings(), &DockSettings::changed, this, [this] {
        if (!m_dock->settings()->previews()) { dismiss(); return; }
        if (m_open && !m_dock->settings()->previewPictures()) {
            m_refresh.stop();
            m_queue.clear();
            m_asked.clear();
            m_store->clear();
            m_pictures.clear();
            emit picturesChanged();
        } else if (m_open && m_dock->settings()->previewPictures()) {
            m_refresh.start();
            pictureRound(true);
        }
    });
}

// Unknown lock state counts as locked (lockwatch.h): nothing is shown and no window is asked for.
bool WindowPreviews::allowed() const {
    if (!m_dock->settings()->previews() || m_lock.locked() || m_dock->editing()) return false;
    for (const WindowInfo &w : m_dock->model()->windows())
        if (w.fullscreen && w.focused && !w.minimised) return false;
    return true;
}

int WindowPreviews::windowCount(int row) const {
    const auto &items = m_dock->model()->items();
    return row >= 0 && row < items.size() ? items[row].windows.size() : 0;
}

bool WindowPreviews::hover(int row, bool inside, const QString &output) {
    m_onItem = inside;
    if (!inside) {
        m_delay.stop();
        graceStart();
        return false;
    }
    m_grace.stop();
    if (windowCount(row) == 0 || !allowed()) {
        m_delay.stop();
        dismiss();
        return false;
    }
    const QString key = m_dock->model()->items()[row].key;
    if (!output.isEmpty()) m_output = output;
    if (m_open) {
        if (key != m_key) show(key);   // already looking: the next app at once
    } else {
        m_pendingKey = key;
        m_delay.start(m_dock->settings()->previewDelay());
    }
    return true;
}

void WindowPreviews::hoverDock(bool inside) {
    m_onDock = inside;
    if (inside) return;
    m_onItem = false;
    m_delay.stop();
    graceStart();
}

void WindowPreviews::hoverPanel(bool inside) {
    m_onPanel = inside;
    if (inside) m_grace.stop(); else graceStart();
}

void WindowPreviews::graceStart() {
    if (m_open && !m_keyboard && !m_onPanel && !m_onItem) m_grace.start();
}

bool WindowPreviews::openFromKeyboard(int row, const QString &output) {
    if (windowCount(row) == 0 || !allowed()) return false;
    if (!output.isEmpty()) m_output = output;
    m_keyboard = true;
    m_current = 0;
    show(m_dock->model()->items()[row].key);
    emit currentChanged();
    return m_open;
}

void WindowPreviews::show(const QString &key) {
    if (!allowed()) return;
    const bool was = m_open;
    if (was && key != m_key) {   // another app: nothing of the last one stays
        ++m_generation;
        m_store->clear();
        m_pictures.clear();
        m_queue.clear();
        m_asked.clear();
        m_current = 0;
    }
    m_delay.stop();
    m_grace.stop();
    m_key = key;
    m_open = true;
    if (!was) {
        m_refused = false;
        m_dock->hideTip();
        m_dock->setHeld(true);
        m_refresh.start();
    }
    rebuild();
    if (m_open && !m_keyboard && !m_onItem && !m_onPanel) m_grace.start();
}

void WindowPreviews::rebuild() {
    const int row = m_dock->model()->rowForKey(m_key);
    if (windowCount(row) == 0) { dismiss(); return; }
    const DockItem &it = m_dock->model()->items()[row];
    m_appName = it.name;
    m_icon = it.icon;
    QVariantList cards;
    QStringList kept;
    for (int id : it.windows) {
        for (const WindowInfo &w : m_dock->model()->windows()) {
            if (w.id != id) continue;
            cards << QVariantMap{{QStringLiteral("id"), w.id}, {QStringLiteral("title"), w.title.isEmpty() ? it.name : w.title},
                                 {QStringLiteral("location"), w.location == QLatin1String("host") ? QString() : w.location},
                                 {QStringLiteral("minimised"), w.minimised}, {QStringLiteral("focused"), w.focused}};
            if (!w.noCapture) kept << QString::number(w.id);
        }
    }
    for (const QString &id : m_pictures.keys()) {
        if (kept.contains(id)) continue;
        m_store->drop(m_pictures.take(id).toString().section(QLatin1Char('/'), -1));
    }
    m_cards = cards;
    if (m_current >= m_cards.size()) setCurrent(m_cards.size() - 1);
    emit changed();
    emit picturesChanged();
    // The list changes with every title, many times a second for some programs: only a new window is asked for here.
    pictureRound(false);
}

void WindowPreviews::pictureRound(bool all) {
    if (!m_open || m_refused || !m_dock->settings()->previewPictures()) return;
    for (const QVariant &c : std::as_const(m_cards)) {
        const int id = c.toMap().value(QStringLiteral("id")).toInt();
        if (m_queue.contains(id) || (!all && m_asked.contains(id))) continue;
        m_queue << id;
        m_asked << id;
    }
    nextPicture();
}

// KWin's id of a window that is there and may be pictured, else empty.
QString WindowPreviews::captureHandle(int id) const {
    for (const WindowInfo &w : m_dock->model()->windows())
        if (w.id == id && !w.noCapture) return w.handle;
    return {};
}

// One picture at a time: a window is megabytes and KWin draws it on the GPU the person is using.
void WindowPreviews::nextPicture() {
    while (!m_busy && m_open && !m_refused && !m_lock.locked() && m_dock->settings()->previewPictures() && !m_queue.isEmpty()) {
        const int id = m_queue.takeFirst();
        const QString handle = captureHandle(id);
        if (handle.isEmpty()) continue;
        m_busy = true;
        const quint64 generation = m_generation;
        PreviewShot::take(m_bus, handle, this, [this, generation, id](const QImage &picture, bool refused) {
            m_busy = false;
            // Asked again: the window may have closed, or begun to forbid capture, while its picture was coming.
            if (generation == m_generation && m_open && !m_lock.locked() && m_dock->settings()->previewPictures()) {
                const QString key = QString::number(id);
                if (refused) { m_refused = true; m_queue.clear(); }
                else if (!picture.isNull() && !captureHandle(id).isEmpty()) {
                    const QString name = QStringLiteral("%1-%2-%3").arg(m_generation).arg(id).arg(++m_shot);
                    m_store->put(name, picture);
                    const QString old = m_pictures.value(key).toString();
                    m_pictures.insert(key, QStringLiteral("image://dockpreview/") + name);
                    emit picturesChanged();
                    if (!old.isEmpty()) m_store->drop(old.section(QLatin1Char('/'), -1));
                }
            }
            nextPicture();
        });
    }
}

void WindowPreviews::setCurrent(int i) {
    const int n = m_cards.size();
    m_current = n ? qBound(0, i, n - 1) : 0;
    emit currentChanged();
}

bool WindowPreviews::key(int key, int modifiers) {
    if (!m_open || !m_keyboard) return false;
    const int n = m_cards.size();
    const int id = n ? m_cards.value(m_current).toMap().value(QStringLiteral("id")).toInt() : 0;
    switch (key) {
    case Qt::Key_Left: case Qt::Key_Backtab: setCurrent((m_current + n - 1) % qMax(1, n)); break;
    case Qt::Key_Right: case Qt::Key_Tab: setCurrent((m_current + 1) % qMax(1, n)); break;
    case Qt::Key_Up: setCurrent(m_current - m_columns); break;
    case Qt::Key_Down: setCurrent(m_current + m_columns); break;
    case Qt::Key_Home: setCurrent(0); break;
    case Qt::Key_End: setCurrent(n - 1); break;
    case Qt::Key_Return: case Qt::Key_Enter: case Qt::Key_Space: choose(id); break;
    case Qt::Key_Delete: case Qt::Key_Backspace: closeWindow(id); break;
    case Qt::Key_W: if (modifiers & Qt::ControlModifier) closeWindow(id); break;
    case Qt::Key_Escape: dismiss(); break;
    default: break;   // the dock's cursor stays where it is while the panel has the keys
    }
    return true;
}

void WindowPreviews::choose(int windowId) {
    if (!m_open) return;
    const bool keyboard = m_keyboard;
    dismiss();
    if (keyboard) m_dock->releaseKeyboard();   // first, so that the window can take the keys
    m_dock->engine()->focus(windowId);
}

void WindowPreviews::closeWindow(int windowId) {
    if (m_open) m_dock->engine()->close(windowId);   // the card goes when the window list says so
}

void WindowPreviews::dismiss() {
    m_delay.stop();
    m_grace.stop();
    m_refresh.stop();
    if (!m_open) return;
    ++m_generation;
    m_open = false;
    m_keyboard = false;
    m_onPanel = false;
    m_current = 0;
    m_store->clear();
    m_pictures.clear();
    m_queue.clear();
    m_asked.clear();
    m_cards.clear();
    m_key.clear();
    m_dock->setHeld(false);
    emit changed();
    emit picturesChanged();
    emit currentChanged();
}

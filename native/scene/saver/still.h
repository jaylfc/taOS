// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QImage>
#include <QLocalServer>
#include <QObject>
#include <functional>

namespace saver {

// Gives a picture of what this program shows, as a PNG, to whoever connects to its socket: `taos-power picture`,
// so that a person or an agent can see the screensaver, also above the lock screen. The socket is in the person's
// own runtime folder and only that account can open it. It has only this program's own windows to give, never the
// desktop or the lock screen, and it reads nothing from the other end. One picture at a time.
class Still : public QObject {
    Q_OBJECT
public:
    explicit Still(std::function<QImage()> take, QObject *parent = nullptr);
    static QString socketPath();    // empty without a runtime folder
    bool listen(const QString &path);

private:
    void answer();

    std::function<QImage()> m_take;
    QLocalServer m_server;
    bool m_busy = false;
};

}

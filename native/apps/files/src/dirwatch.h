// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Says that something in one folder changed (inotify): a name came, went or was renamed, a file was written
// and closed, or its rights or times changed. It never polls.
#include <QObject>
#include <QSocketNotifier>
#include <memory>

namespace Taos::FilesApp {

class DirWatch : public QObject
{
    Q_OBJECT
public:
    explicit DirWatch(QObject *parent = nullptr);
    ~DirWatch() override;
    /// Watch `dir` in place of the folder before. False when the system does not allow it.
    bool watch(const QString &dir);
    void stop();

Q_SIGNALS:
    void changed();

private:
    void drain();
    std::unique_ptr<QSocketNotifier> m_notifier;
    int m_fd = -1, m_wd = -1;
};

} // namespace Taos::FilesApp

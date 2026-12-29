// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dirwatch.h"

#include <QFile>

#include <sys/inotify.h>
#include <unistd.h>

namespace Taos::FilesApp {

DirWatch::DirWatch(QObject *parent) : QObject(parent), m_fd(::inotify_init1(IN_NONBLOCK | IN_CLOEXEC))
{
    if (m_fd < 0)
        return;
    m_notifier = std::make_unique<QSocketNotifier>(m_fd, QSocketNotifier::Read);
    connect(m_notifier.get(), &QSocketNotifier::activated, this, &DirWatch::drain);
}

DirWatch::~DirWatch()
{
    m_notifier.reset(); // before its descriptor closes
    if (m_fd >= 0)
        ::close(m_fd);
}

bool DirWatch::watch(const QString &dir)
{
    stop();
    if (m_fd < 0)
        return false;
    m_wd = ::inotify_add_watch(m_fd, QFile::encodeName(dir).constData(),
                               IN_CREATE | IN_DELETE | IN_MOVED_FROM | IN_MOVED_TO | IN_CLOSE_WRITE | IN_ATTRIB
                                   | IN_DELETE_SELF | IN_MOVE_SELF | IN_ONLYDIR);
    return m_wd >= 0;
}

void DirWatch::stop()
{
    if (m_wd >= 0)
        ::inotify_rm_watch(m_fd, m_wd);
    m_wd = -1;
}

void DirWatch::drain()
{
    alignas(inotify_event) char buffer[4096];
    bool ours = false;
    for (;;) {
        const ssize_t n = ::read(m_fd, buffer, sizeof buffer);
        if (n <= 0)
            break;
        for (ssize_t at = 0; at < n;) {
            const auto *e = reinterpret_cast<const inotify_event *>(buffer + at);
            // an event of the folder watched before is not news; a full queue is
            ours = ours || (e->wd == m_wd && !(e->mask & IN_IGNORED)) || (e->mask & IN_Q_OVERFLOW);
            at += ssize_t(sizeof(inotify_event) + e->len);
        }
    }
    if (ours)
        Q_EMIT changed();
}

} // namespace Taos::FilesApp

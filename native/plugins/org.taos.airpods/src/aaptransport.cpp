// SPDX-License-Identifier: AGPL-3.0-or-later
#include "aaptransport.h"

#include <cerrno>
#include <cstring>
#include <endian.h>
#include <fcntl.h>
#include <sys/socket.h>
#include <unistd.h>

#include "aap.h"

// The kernel's Bluetooth socket ABI (linux/bluetooth.h, l2cap.h), spelled out here so the shell
// needs no BlueZ development headers.
namespace {
constexpr int kAfBluetooth = 31;
constexpr int kBtProtoL2cap = 0;
constexpr int kSolBluetooth = 274;
constexpr int kBtSecurity = 4;
constexpr quint8 kBtSecurityMedium = 2;  // encrypted link (the AirPods are paired with this computer)
struct BtSecurity { quint8 level; quint8 keySize; };
struct BdAddr { quint8 b[6]; } __attribute__((packed));
struct SockaddrL2 {
    sa_family_t l2_family;
    unsigned short l2_psm;
    BdAddr l2_bdaddr;
    unsigned short l2_cid;
    quint8 l2_bdaddr_type;
};
QString errnoText(int e) { return QString::fromLocal8Bit(strerror(e)); }
// Notifiers are let go of from inside their own signal: never deleted on the spot.
void drop(std::unique_ptr<QSocketNotifier> &n) {
    if (!n) return;
    n->setEnabled(false);
    n.release()->deleteLater();
}
}  // namespace

SeqPacketTransport::~SeqPacketTransport() { close(); }

void SeqPacketTransport::adopt(int fd) {
    close();
    m_fd = fd;
    startReading();
}

void SeqPacketTransport::startReading() {
    fcntl(m_fd, F_SETFL, fcntl(m_fd, F_GETFL) | O_NONBLOCK);
    m_read = std::make_unique<QSocketNotifier>(m_fd, QSocketNotifier::Read);
    connect(m_read.get(), &QSocketNotifier::activated, this, &SeqPacketTransport::onReadable);
}

void SeqPacketTransport::watchConnect(int fd) {
    close();
    m_fd = fd;
    m_write = std::make_unique<QSocketNotifier>(m_fd, QSocketNotifier::Write);
    connect(m_write.get(), &QSocketNotifier::activated, this, &SeqPacketTransport::onWritable);
}

void SeqPacketTransport::onWritable() {
    drop(m_write);
    int err = 0;
    socklen_t len = sizeof err;
    if (getsockopt(m_fd, SOL_SOCKET, SO_ERROR, &err, &len) < 0) err = errno;
    if (err) {
        close();
        emit failed(errnoText(err));
        return;
    }
    startReading();
    emit connected();
}

void SeqPacketTransport::onReadable() {
    char buf[1024];
    for (;;) {
        const ssize_t n = ::recv(m_fd, buf, sizeof buf, 0);
        if (n > 0) {
            emit packet(QByteArray(buf, int(n)));
            if (m_fd < 0) return;  // a handler closed the link
            continue;
        }
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) return;
        if (n < 0 && errno == EINTR) continue;
        const QString why = n == 0 ? QStringLiteral("The AirPods closed the connection") : errnoText(errno);
        close();
        emit failed(why);
        return;
    }
}

bool SeqPacketTransport::write(const QByteArray &p) {
    if (m_fd < 0) return false;
    const ssize_t n = ::send(m_fd, p.constData(), size_t(p.size()), MSG_NOSIGNAL | MSG_DONTWAIT);
    return n == p.size();
}

void SeqPacketTransport::close() {
    drop(m_read);
    drop(m_write);
    if (m_fd >= 0) ::close(m_fd);
    m_fd = -1;
}

bool L2capTransport::toBdaddr(const QString &address, quint8 out[6]) {
    const QStringList parts = address.split(QLatin1Char(':'));
    if (parts.size() != 6) return false;
    for (int i = 0; i < 6; ++i) {
        bool ok = false;
        const uint v = parts.at(i).toUInt(&ok, 16);
        if (!ok || parts.at(i).size() != 2 || v > 0xFF) return false;
        out[5 - i] = quint8(v);  // bdaddr_t is least significant byte first
    }
    return true;
}

void L2capTransport::open(const QString &address) {
    SockaddrL2 sa;
    memset(&sa, 0, sizeof sa);
    if (!toBdaddr(address, sa.l2_bdaddr.b)) {
        QMetaObject::invokeMethod(this, [this] { emit failed(QStringLiteral("Not a Bluetooth address")); }, Qt::QueuedConnection);
        return;
    }
    sa.l2_family = kAfBluetooth;
    sa.l2_psm = htole16(Aap::kPsm);
    const int fd = ::socket(kAfBluetooth, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, kBtProtoL2cap);
    if (fd < 0) {
        const QString why = errnoText(errno);
        QMetaObject::invokeMethod(this, [this, why] { emit failed(why); }, Qt::QueuedConnection);
        return;
    }
    const BtSecurity sec{kBtSecurityMedium, 0};
    if (::setsockopt(fd, kSolBluetooth, kBtSecurity, &sec, sizeof sec) < 0) {
        const QString why = errnoText(errno);
        ::close(fd);
        QMetaObject::invokeMethod(this, [this, why] { emit failed(why); }, Qt::QueuedConnection);
        return;
    }
    if (::connect(fd, reinterpret_cast<sockaddr *>(&sa), sizeof sa) < 0 && errno != EINPROGRESS) {
        const QString why = errnoText(errno);
        ::close(fd);
        QMetaObject::invokeMethod(this, [this, why] { emit failed(why); }, Qt::QueuedConnection);
        return;
    }
    watchConnect(fd);  // connected() or failed() when the kernel has an answer
}

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QByteArray>
#include <QObject>
#include <QSocketNotifier>
#include <memory>

// A packet channel to one pair of AirPods. Asynchronous: open() returns at once and the
// result arrives as connected() or failed(). Packets keep their boundaries.
class AapTransport : public QObject {
    Q_OBJECT
public:
    using QObject::QObject;
    virtual void open(const QString &address) = 0;
    virtual bool write(const QByteArray &packet) = 0;
    virtual void close() = 0;
signals:
    void connected();
    void packet(const QByteArray &data);
    void failed(const QString &why);  // could not open, or the link dropped
};

// A connected SOCK_SEQPACKET descriptor, read through a QSocketNotifier: never blocks the thread.
class SeqPacketTransport : public AapTransport {
    Q_OBJECT
public:
    using AapTransport::AapTransport;
    ~SeqPacketTransport() override;
    // Takes an already connected descriptor (tests: one end of a socketpair).
    void adopt(int fd);
    void open(const QString &) override {}
    bool write(const QByteArray &packet) override;
    void close() override;
    int fd() const { return m_fd; }
protected:
    void watchConnect(int fd);  // non-blocking connect() in progress: connected() or failed() follows
private:
    void startReading();
    void onReadable();
    void onWritable();
    int m_fd = -1;
    std::unique_ptr<QSocketNotifier> m_read, m_write;
};

// The real link: an L2CAP socket on the AAP PSM. Needs the device connected in BlueZ first.
class L2capTransport : public SeqPacketTransport {
    Q_OBJECT
public:
    using SeqPacketTransport::SeqPacketTransport;
    void open(const QString &address) override;
    // "AA:BB:CC:DD:EE:FF" to the kernel's bdaddr_t (least significant byte first). False if malformed.
    static bool toBdaddr(const QString &address, quint8 out[6]);
};

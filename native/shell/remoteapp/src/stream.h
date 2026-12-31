// SPDX-License-Identifier: GPL-3.0-or-later
// One remote app: connect, keep going, join again when the network was away, close.
#pragma once
#include "audio.h"
#include "decoder.h"
#include "host.h"
#include <QMutex>
#include <QObject>
#include <QSize>
#include <QThread>
#include <QWaitCondition>
#include <atomic>

struct StreamConfig {
    QString address, machine, title;
    int port = 30989, appId = 0, fps = 60, kbps = 20000;
    QSize size;           // real pixels
    double scale = 2;
    bool hevc = true, hardware = true;
    Identity id;
    QSslCertificate pinned;
};

class Stream : public QThread {
    Q_OBJECT
public:
    enum State { Connecting, Running, Rejoining, Failed };
    static constexpr int kPatienceMs = 20000;
    Q_ENUM(State)
    explicit Stream(StreamConfig c, std::function<void(FramePtr)> out);
    ~Stream() override;

    void resize(QSize pixels, double scale);  // a new picture size: stop and join again with it
    Q_SLOT void retry();
    void setSeen(bool seen);          // nobody can see the window: no stream, the app stays open there
    void finish();                    // the window is closed: ask the app to close
    static QString startQuery(const StreamConfig &c, const QByteArray &key, quint32 keyId, bool withExtras);
    static int pauseMs(int attempt);  // 250 ms, doubling, never over 5 s

    // virtual for the tests
    virtual void mousePosition(double x, double y, double w, double h);
    virtual void mouseMotion(double dx, double dy, double w, double h);
    virtual void mouseButton(int b, bool down);
    virtual void wheel(int v, int h);
    virtual void key(int vk, bool down, char mods);
    virtual void text(const QString &s);
    QString decoderName() const { return QString::fromStdString(m_decoder.name()); }
    int received() const { return m_received; }

signals:
    void stateChanged(int state, const QString &message);

protected:
    void run() override;

private:
    enum class Leave { Lost, Resize, Stop, Ended, Unseen };
    bool connectOnce(bool *hopeless, QString *error);
    Leave waitForEnd();
    void sleepFor(int ms);

    friend struct Glue;
    StreamConfig m_c;
    std::function<void(FramePtr)> m_out;
    Decoder m_decoder;
    Audio m_audio;
    std::vector<uint8_t> m_unit;
    QMutex m_lock;
    QWaitCondition m_wake;
    std::atomic<bool> m_stop{false}, m_live{false};
    bool m_terminated = false, m_resize = false, m_retry = false, m_starting = false, m_seen = true;
    int m_endCode = 0;
    std::atomic<int> m_received{0};
    double m_restX = 0, m_restY = 0;
};

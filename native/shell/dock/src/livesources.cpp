// SPDX-License-Identifier: AGPL-3.0-or-later
#include "livesources.h"

#include <QDir>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkReply>
#include <QRegularExpression>
#include <QStandardPaths>
#include <unistd.h>

#include "controllerrequest.h"

DownloadsWatch::DownloadsWatch(const QString &dir, QObject *parent)
    : QObject(parent), m_dir(dir.isEmpty() ? QStandardPaths::writableLocation(QStandardPaths::DownloadLocation) : dir) {
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(250);   // a download writes many times; count once it settles
    connect(&m_debounce, &QTimer::timeout, this, &DownloadsWatch::rescan);
    connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] { m_debounce.start(); });
    rescan();
}

void DownloadsWatch::rescan() {
    const QDir d(m_dir);
    int count = -1;
    QString newest;
    if (d.exists()) {
        if (!m_watch.directories().contains(m_dir)) m_watch.addPath(m_dir);
        const QFileInfoList l = d.entryInfoList(QDir::AllEntries | QDir::NoDotAndDotDot, QDir::Time);
        count = int(l.size());
        if (!l.isEmpty()) newest = l.first().fileName();
    }
    if (count == m_count && newest == m_newest) return;
    m_count = count;
    m_newest = newest;
    emit changed(count, newest);
}

NotifyCountSource::NotifyCountSource(QObject *parent) : QObject(parent) {
    m_timer.setInterval(30000);
    connect(&m_timer, &QTimer::timeout, this, &NotifyCountSource::refresh);
}

void NotifyCountSource::start() { refresh(); m_timer.start(); }

int NotifyCountSource::parse(const QByteArray &body) {
    static const QRegularExpression re(QStringLiteral("data-count=['\"](\\d{1,7})['\"]"));
    const QRegularExpressionMatch m = re.match(QString::fromUtf8(body));
    return m.hasMatch() ? m.captured(1).toInt() : -1;
}

void NotifyCountSource::refresh() {
    if (m_inflight) return;
    const QString run = qEnvironmentVariable("XDG_RUNTIME_DIR");
    const QString path = run + QStringLiteral("/taos/session");
    const QFileInfo fi(path);
    // Same trust rule as taos-notifyd: our own regular file, not a link, readable by nobody else.
    if (run.isEmpty() || !fi.exists() || !fi.isFile() || fi.isSymLink() || fi.ownerId() != ::getuid()
        || (fi.permissions() & (QFileDevice::ReadGroup | QFileDevice::WriteGroup | QFileDevice::ReadOther | QFileDevice::WriteOther))) {
        set(-1);
        return;
    }
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) { set(-1); return; }
    const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
    const QString base = o.value(QStringLiteral("base_url")).toString(), ua = o.value(QStringLiteral("user_agent")).toString(),
                  session = o.value(QStringLiteral("session")).toString();
    if (base.isEmpty() || ua.isEmpty() || session.isEmpty()) { set(-1); return; }
    QNetworkRequest req = controllerRequest(base, QStringLiteral("/api/notifications/count"), session, ua);
    req.setRawHeader("Accept", "*/*");   // the answer is a piece of HTML
    req.setTransferTimeout(10000);
    m_inflight = true;
    QNetworkReply *r = m_net.get(req);
    connect(r, &QNetworkReply::finished, this, [this, r] {
        m_inflight = false;
        r->deleteLater();
        const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        set(r->error() == QNetworkReply::NoError && status == 200 ? parse(r->readAll()) : -1);
    });
}

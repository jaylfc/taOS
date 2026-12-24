// SPDX-License-Identifier: AGPL-3.0-or-later
#include "updatepage.h"

#include <QDateTime>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLocale>
#include <QProcess>

using namespace Qt::StringLiterals;

namespace TaosSettings {

UpdatePage::UpdatePage(const Programs &p, QObject *parent) : QObject(parent), m_programs(p)
{
    m_poll.setInterval(p.pollMs);
    connect(&m_poll, &QTimer::timeout, this, &UpdatePage::poll);
}

void UpdatePage::run(const QString &program, const QStringList &args, const Done &done)
{
    auto *proc = new QProcess(this);
    connect(proc, &QProcess::finished, this, [proc, done](int code, QProcess::ExitStatus how) {
        done(how == QProcess::NormalExit ? code : -1, proc->readAllStandardOutput(), proc->readAllStandardError());
        proc->deleteLater();
    });
    connect(proc, &QProcess::errorOccurred, this, [proc, done](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart) return;   // anything else also ends in finished()
        done(-1, {}, proc->errorString().toUtf8());
        proc->deleteLater();
    });
    proc->start(program, args);
}

void UpdatePage::readStatus(const std::function<void()> &then)
{
    run(m_programs.program, {u"status"_s}, [this, then](int code, const QByteArray &out, const QByteArray &) {
        if (code == 0)
            m_status = QJsonDocument::fromJson(out).object();
        emit changed();
        if (then) then();
    });
}

void UpdatePage::refresh()
{
    if (m_checking || m_acting)
        return;
    if (!QFileInfo(m_programs.program).isExecutable()) {
        emit changed();
        return;
    }
    m_checking = true;
    emit changed();
    readStatus([this] {
        const QJsonObject progress = m_status.value("progress"_L1).toObject();
        if (progress.value("phase"_L1).toString() == "working"_L1) {   // started elsewhere: follow it
            m_checking = false;
            m_acting = true;
            m_since = 0;
            m_deadline = 0;
            m_poll.start();
            emit changed();
            return;
        }
        run(m_programs.program, {u"check"_s}, [this](int code, const QByteArray &out, const QByteArray &) {
            m_check = code == 0 ? QJsonDocument::fromJson(out).object() : QJsonObject();
            m_message = m_check.value("message"_L1).toString();
            if (m_check.isEmpty())
                m_message = tr("The check did not run.");
            m_checking = false;
            emit changed();
        });
    });
}

void UpdatePage::install()
{
    const QString commit = m_check.value("offer"_L1).toObject().value("commit"_L1).toString();
    if (view() == "available"_L1 && !commit.isEmpty())
        act({u"install"_s, commit});
}

void UpdatePage::goBack()
{
    if (canGoBack() && !m_acting)
        act({u"back"_s});
}

void UpdatePage::act(const QStringList &args)
{
    if (m_acting)
        return;
    m_acting = true;
    m_outcome.clear();
    m_outcomeText.clear();
    m_status.remove("progress"_L1);
    m_since = QDateTime::currentMSecsSinceEpoch() / 1000.0 - 1;
    emit changed();
    run(m_programs.elevate, QStringList{m_programs.program} + args, [this](int code, const QByteArray &, const QByteArray &err) {
        if (code == 126 || code == 127) {
            finish(u"failed"_s, tr("This needs an administrator's permission, so nothing was changed."));
        } else if (code != 0) {
            const QString why = QString::fromUtf8(err).trimmed().section(u'\n', -1);
            finish(u"failed"_s, why.isEmpty() ? tr("The update did not start.") : why);
        } else {   // accepted: it runs on its own now, follow it
            m_deadline = QDateTime::currentMSecsSinceEpoch() + m_programs.startTimeoutMs;
            m_poll.start();
        }
    });
}

void UpdatePage::poll()
{
    readStatus([this] {
        if (!m_acting)
            return;
        const QJsonObject p = m_status.value("progress"_L1).toObject();
        const QString phase = p.value("phase"_L1).toString();
        if (p.value("time"_L1).toDouble() < m_since || phase == "idle"_L1) {
            if (m_deadline && QDateTime::currentMSecsSinceEpoch() > m_deadline)
                finish(u"failed"_s, tr("The update did not start. Nothing was changed."));
        } else if (phase == "done"_L1 || phase == "failed"_L1) {
            finish(phase, p.value("message"_L1).toString());
        }
    });
}

void UpdatePage::finish(const QString &outcome, const QString &text)
{
    m_poll.stop();
    m_acting = false;
    m_outcome = outcome;
    m_outcomeText = text;
    emit changed();
    refresh();   // what is installed and offered now
}

QString UpdatePage::view() const
{
    if (!QFileInfo(m_programs.program).isExecutable())
        return u"missing"_s;
    if (m_acting)
        return u"working"_s;
    if (m_checking || m_check.isEmpty())
        return m_checking || m_message.isEmpty() ? u"checking"_s : u"error"_s;
    const QString state = m_check.value("state"_L1).toString();
    return state == "up-to-date"_L1 ? u"uptodate"_s : state;
}

QString UpdatePage::installed() const
{
    const QString v = m_status.value("installed"_L1).toString();
    return v.isEmpty() ? tr("Installed by hand") : v;
}

QString UpdatePage::previous() const { return m_status.value("previous"_L1).toString(); }

QString UpdatePage::offerText() const
{
    const QJsonObject offer = m_check.value("offer"_L1).toObject();
    if (offer.isEmpty())
        return {};
    const qint64 size = offer.value("size"_L1).toInteger();
    const QString name = tr("Version %1").arg(offer.value("commit"_L1).toString().left(7));
    return size > 0 ? tr("%1, %2 download").arg(name, QLocale().formattedDataSize(size, 0, QLocale::DataSizeSIFormat)) : name;
}

QVariantList UpdatePage::changes() const
{
    return m_check.value("offer"_L1).toObject().value("changes"_L1).toArray().toVariantList();
}

QString UpdatePage::step() const
{
    const QString s = m_status.value("progress"_L1).toObject().value("step"_L1).toString();
    if (s == "download"_L1) return tr("Downloading");
    if (s == "unpack"_L1) return tr("Unpacking beside the version you are using");
    if (s == "check"_L1) return tr("Checking");
    if (s == "switch"_L1) return tr("Switching over");
    if (s == "restart"_L1) return tr("Restarting the desktop. Your windows stay open");
    return tr("Starting");
}

int UpdatePage::percent() const { return m_status.value("progress"_L1).toObject().value("percent"_L1).toInt(); }

QVariantList UpdatePage::history() const
{
    QVariantList out;
    const auto name = [](const QJsonValue &v) { return v.toString().isEmpty() ? tr("installed by hand") : v.toString(); };
    for (const QJsonValue &v : m_status.value("history"_L1).toArray()) {
        const QJsonObject h = v.toObject();
        const QString result = h.value("result"_L1).toString();
        out << QVariantMap{
            {u"when"_s, QLocale().toString(QDateTime::fromSecsSinceEpoch(h.value("time"_L1).toInteger()), QLocale::ShortFormat)},
            {u"what"_s, h.value("from"_L1).isNull() && h.value("to"_L1).isNull()
                            ? QString() : tr("%1 to %2").arg(name(h.value("from"_L1)), name(h.value("to"_L1)))},
            {u"result"_s, result.left(1).toUpper() + result.mid(1)}};
    }
    return out;
}

} // namespace TaosSettings

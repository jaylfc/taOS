// SPDX-License-Identifier: AGPL-3.0-or-later
#include "kscreenrunner.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QElapsedTimer>
#include <QProcess>
#include <QProcessEnvironment>
#include <QRegularExpression>
#include <QStandardPaths>
#include <QStringList>
#include <QtMath>

#include "applaunch.h"

namespace {
QString kscreenProgram(const QString &given) {
    if (!given.isEmpty()) return given;
    const QString env = qEnvironmentVariable("TAOS_KSCREEN_DOCTOR");
    if (!env.isEmpty()) return env;
    return QStringLiteral("kscreen-doctor");
}

QProcessEnvironment cleanEnv(const QProcessEnvironment &in) {
    QProcessEnvironment out = taos::cleanAppEnvironment(in);
    for (const QString &n : {QStringLiteral("LD_LIBRARY_PATH"), QStringLiteral("QT_PLUGIN_PATH"),
                             QStringLiteral("QML_IMPORT_PATH"), QStringLiteral("QML2_IMPORT_PATH")})
        out.remove(n);
    for (const QString &k : out.keys())
        if (k.startsWith(QStringLiteral("QT_QPA_PLATFORM"))) out.remove(k);
    return out;
}

bool runProcess(const QString &program, const QStringList &args, const QProcessEnvironment &env,
                QByteArray *stdoutData, QString *error, int timeoutMs = 5000) {
    QProcess p;
    p.setProcessEnvironment(env);
    QElapsedTimer timer;
    timer.start();
    p.start(program, args);
    if (!p.waitForStarted(qMin(3000, timeoutMs))) {
        if (error) *error = QStringLiteral("The part of the system that sets the screens is missing.");
        return false;
    }
    const int remaining = timeoutMs - static_cast<int>(timer.elapsed());
    if (!p.waitForFinished(remaining > 0 ? remaining : 0)) {
        p.kill();
        p.waitForFinished(1000);
        if (error) *error = QStringLiteral("The screens did not answer in time.");
        return false;
    }
    if (stdoutData) *stdoutData = p.readAllStandardOutput();
    const QByteArray stderrData = p.readAllStandardError();
    if (p.exitStatus() != QProcess::NormalExit || p.exitCode() != 0) {
        QString e = QString::fromUtf8(stderrData).trimmed();
        if (e.isEmpty()) e = QString::fromUtf8(stdoutData ? *stdoutData : QByteArray()).trimmed();
        if (e.isEmpty()) e = QStringLiteral("The screens could not be read or changed.");
        if (error) *error = e;
        return false;
    }
    return true;
}

QJsonObject modeToSway(const QJsonObject &m) {
    QJsonObject o;
    const QJsonObject size = m.value(QStringLiteral("size")).toObject();
    o.insert(QStringLiteral("width"), size.value(QStringLiteral("width")).toInt());
    o.insert(QStringLiteral("height"), size.value(QStringLiteral("height")).toInt());
    const double refresh = m.value(QStringLiteral("refreshRate")).toDouble();
    o.insert(QStringLiteral("refresh"), qRound(refresh * 1000.0));
    return o;
}

QString rotationToTransform(const QJsonValue &v) {
    if (v.isString()) {
        const QString s = v.toString().trimmed().toLower();
        if (s == QStringLiteral("normal") || s == QStringLiteral("none") || s == QStringLiteral("0") || s == QStringLiteral("1"))
            return QStringLiteral("normal");
        if (s == QStringLiteral("left") || s == QStringLiteral("90") || s == QStringLiteral("2")) return QStringLiteral("90");
        if (s == QStringLiteral("inverted") || s == QStringLiteral("180") || s == QStringLiteral("4")) return QStringLiteral("180");
        if (s == QStringLiteral("right") || s == QStringLiteral("270") || s == QStringLiteral("8")) return QStringLiteral("270");
        return s;
    }
    const int r = v.toInt();
    if (r == 1 || r == 0) return QStringLiteral("normal");
    if (r == 2) return QStringLiteral("90");
    if (r == 4) return QStringLiteral("180");
    if (r == 8) return QStringLiteral("270");
    return QStringLiteral("normal");
}

bool parseKScreen(const QByteArray &raw, QJsonObject *out, QString *error) {
    QJsonParseError pe;
    const QJsonDocument d = QJsonDocument::fromJson(raw, &pe);
    if (pe.error != QJsonParseError::NoError || !d.isObject()) {
        if (error) *error = QStringLiteral("The answer about the screens could not be read.");
        return false;
    }
    *out = d.object();
    return true;
}

QJsonArray convertOutputs(const QJsonObject &root) {
    QJsonArray result;
    const QJsonArray outputs = root.value(QStringLiteral("outputs")).toArray();
    for (const QJsonValue &v : outputs) {
        const QJsonObject o = v.toObject();
        if (!o.value(QStringLiteral("connected")).toBool(false)) continue;
        QJsonObject s;
        const QString name = o.value(QStringLiteral("name")).toString();
        if (name.isEmpty()) continue; // KScreen's stand-in when it cannot reach the compositor
        s.insert(QStringLiteral("name"), name);
        // KScreen names no maker or model. The connector keeps the saved
        // settings of two screens apart.
        s.insert(QStringLiteral("serial"), name);
        const QJsonObject mm = o.value(QStringLiteral("sizeMM")).toObject();
        if (mm.value(QStringLiteral("width")).toDouble() > 0 && mm.value(QStringLiteral("height")).toDouble() > 0)
            s.insert(QStringLiteral("physical_size"), mm);
        s.insert(QStringLiteral("active"), o.value(QStringLiteral("enabled")).toBool(false));
        if (o.contains(QStringLiteral("scale")))
            s.insert(QStringLiteral("scale"), o.value(QStringLiteral("scale")).toDouble(1.0));

        const QString currentId = o.value(QStringLiteral("currentModeId")).toString();
        const QString preferredId = o.value(QStringLiteral("preferredModes")).toArray().first().toString();
        const QJsonArray modes = o.value(QStringLiteral("modes")).toArray();
        QJsonArray swayModes;
        QJsonObject currentMode;
        bool haveCurrent = false;
        for (const QJsonValue &mv : modes) {
            const QJsonObject m = mv.toObject();
            QJsonObject sm = modeToSway(m);
            if (!preferredId.isEmpty() && m.value(QStringLiteral("id")).toString() == preferredId)
                sm.insert(QStringLiteral("preferred"), true);
            swayModes.append(sm);
            if (!currentId.isEmpty() && m.value(QStringLiteral("id")).toString() == currentId) {
                currentMode = sm;
                haveCurrent = true;
            }
        }
        s.insert(QStringLiteral("modes"), swayModes);
        if (haveCurrent) s.insert(QStringLiteral("current_mode"), currentMode);

        const QJsonObject pos = o.value(QStringLiteral("pos")).toObject();
        QJsonObject rect;
        QJsonObject size = o.value(QStringLiteral("size")).toObject();
        if (haveCurrent) {
            size = currentMode;
            // currentMode has width/height/refresh; use its width/height
        }
        rect.insert(QStringLiteral("x"), pos.value(QStringLiteral("x")).toInt(0));
        rect.insert(QStringLiteral("y"), pos.value(QStringLiteral("y")).toInt(0));
        rect.insert(QStringLiteral("width"), size.value(QStringLiteral("width")).toInt(0));
        rect.insert(QStringLiteral("height"), size.value(QStringLiteral("height")).toInt(0));
        s.insert(QStringLiteral("rect"), rect);

        s.insert(QStringLiteral("transform"), rotationToTransform(o.value(QStringLiteral("rotation"))));
        result.append(s);
    }
    return result;
}

bool modeMatches(const QJsonObject &m, int w, int h, int mHz) {
    const QJsonObject size = m.value(QStringLiteral("size")).toObject();
    if (size.value(QStringLiteral("width")).toInt() != w) return false;
    if (size.value(QStringLiteral("height")).toInt() != h) return false;
    const double refresh = m.value(QStringLiteral("refreshRate")).toDouble();
    return qAbs(qRound(refresh * 1000.0) - mHz) <= 100;
}
} // namespace

KScreenRunner::KScreenRunner(QString program, QProcessEnvironment env)
    : m_program(kscreenProgram(std::move(program))), m_env(cleanEnv(env.isEmpty() ? QProcessEnvironment::systemEnvironment() : env)) {
}

SwayRunner::Result KScreenRunner::run(const QStringList &args) {
    Result r;
    // get_outputs
    if (args.size() >= 2 && args.at(0) == QStringLiteral("-t") && args.at(1) == QStringLiteral("get_outputs")) {
        QByteArray raw;
        QString err;
        if (!runProcess(m_program, {QStringLiteral("-j")}, m_env, &raw, &err)) {
            r.error = err.isEmpty() ? QStringLiteral("Cannot read the displays.") : err;
            return r;
        }
        if (raw.trimmed().isEmpty()) {
            r.error = QStringLiteral("The screens did not answer.");
            return r;
        }
        QJsonObject root;
        QString parseErr;
        if (!parseKScreen(raw, &root, &parseErr)) {
            r.error = parseErr;
            return r;
        }
        if (!root.contains(QStringLiteral("outputs"))) {
            r.error = QStringLiteral("The answer names no screens.");
            return r;
        }
        const QJsonArray converted = convertOutputs(root);
        if (converted.isEmpty()) {
            r.error = QStringLiteral("No screen is connected.");
            return r;
        }
        r.ok = true;
        r.out = QJsonDocument(converted).toJson(QJsonDocument::Compact);
        return r;
    }

    // get_tree: KScreen does not report X11 clients.
    if (args.size() >= 2 && args.at(0) == QStringLiteral("-t") && args.at(1) == QStringLiteral("get_tree")) {
        r.ok = true;
        r.out = QByteArrayLiteral("{}");
        return r;
    }

    // output <name> mode WxH@R
    if (args.size() == 4 && args.at(0) == QStringLiteral("output") && args.at(2) == QStringLiteral("mode")) {
        const QString name = args.at(1);
        const QString modeArg = args.at(3);
        const QRegularExpression re(QStringLiteral("^(\\d+)x(\\d+)@([0-9.]+)Hz$"));
        const QRegularExpressionMatch m = re.match(modeArg);
        if (!m.hasMatch()) {
            r.error = QStringLiteral("That display mode is not understood.");
            return r;
        }
        const int w = m.captured(1).toInt();
        const int h = m.captured(2).toInt();
        const int mHz = qRound(m.captured(3).toDouble() * 1000.0);

        // find matching mode id
        QByteArray raw;
        QString err;
        if (!runProcess(m_program, {QStringLiteral("-j")}, m_env, &raw, &err)) {
            r.error = err.isEmpty() ? QStringLiteral("Cannot read the displays.") : err;
            return r;
        }
        QJsonObject root;
        QString parseErr;
        if (!parseKScreen(raw, &root, &parseErr)) {
            r.error = parseErr;
            return r;
        }
        QString modeId;
        for (const QJsonValue &v : root.value(QStringLiteral("outputs")).toArray()) {
            const QJsonObject o = v.toObject();
            if (o.value(QStringLiteral("name")).toString() != name) continue;
            for (const QJsonValue &mv : o.value(QStringLiteral("modes")).toArray()) {
                const QJsonObject mode = mv.toObject();
                if (modeMatches(mode, w, h, mHz)) { modeId = mode.value(QStringLiteral("id")).toString(); break; }
            }
            break;
        }
        if (modeId.isEmpty()) {
            r.error = QStringLiteral("That refresh rate is not available on this screen.");
            return r;
        }

        const QString cmd = QStringLiteral("output.%1.mode.%2").arg(name, modeId);
        QByteArray out2;
        QString err2;
        if (!runProcess(m_program, {cmd}, m_env, &out2, &err2)) {
            r.error = err2.isEmpty() ? QStringLiteral("The display refused that mode.") : err2;
            return r;
        }

        // read back
        QByteArray raw2;
        QString err3;
        if (!runProcess(m_program, {QStringLiteral("-j")}, m_env, &raw2, &err3)) {
            r.error = QStringLiteral("The display did not confirm the new mode.");
            return r;
        }
        QJsonObject root2;
        if (!parseKScreen(raw2, &root2, nullptr)) {
            r.error = QStringLiteral("The display did not confirm the new mode.");
            return r;
        }
        bool holds = false;
        for (const QJsonValue &v : root2.value(QStringLiteral("outputs")).toArray()) {
            const QJsonObject o = v.toObject();
            if (o.value(QStringLiteral("name")).toString() != name) continue;
            const QString cid = o.value(QStringLiteral("currentModeId")).toString();
            // find current mode
            for (const QJsonValue &mv : o.value(QStringLiteral("modes")).toArray()) {
                const QJsonObject mode = mv.toObject();
                if (mode.value(QStringLiteral("id")).toString() != cid) continue;
                const QJsonObject size = mode.value(QStringLiteral("size")).toObject();
                const int cw = size.value(QStringLiteral("width")).toInt();
                const int ch = size.value(QStringLiteral("height")).toInt();
                const int cr = qRound(mode.value(QStringLiteral("refreshRate")).toDouble() * 1000.0);
                holds = (cw == w && ch == h && qAbs(cr - mHz) <= 100) && o.value(QStringLiteral("enabled")).toBool(false);
            }
        }
        if (!holds) {
            r.error = QStringLiteral("The display did not take that mode.");
            return r;
        }
        r.ok = true;
        r.out = out2;
        return r;
    }

    // output <name> scale S
    if (args.size() == 4 && args.at(0) == QStringLiteral("output") && args.at(2) == QStringLiteral("scale")) {
        const QString name = args.at(1);
        const QString scaleStr = args.at(3);
        bool okNum = false;
        const double scale = scaleStr.toDouble(&okNum);
        if (!okNum) {
            r.error = QStringLiteral("That scale is not understood.");
            return r;
        }
        const QString cmd = QStringLiteral("output.%1.scale.%2").arg(name, scaleStr);
        QByteArray out2;
        QString err2;
        if (!runProcess(m_program, {cmd}, m_env, &out2, &err2)) {
            r.error = err2.isEmpty() ? QStringLiteral("The display refused that scale.") : err2;
            return r;
        }

        // read back
        QByteArray raw2;
        QString err3;
        if (!runProcess(m_program, {QStringLiteral("-j")}, m_env, &raw2, &err3)) {
            r.error = QStringLiteral("The display did not confirm the new scale.");
            return r;
        }
        QJsonObject root2;
        if (!parseKScreen(raw2, &root2, nullptr)) {
            r.error = QStringLiteral("The display did not confirm the new scale.");
            return r;
        }
        bool holds = false;
        for (const QJsonValue &v : root2.value(QStringLiteral("outputs")).toArray()) {
            const QJsonObject o = v.toObject();
            if (o.value(QStringLiteral("name")).toString() != name) continue;
            holds = qAbs(o.value(QStringLiteral("scale")).toDouble() - scale) < 0.001;
        }
        if (!holds) {
            r.error = QStringLiteral("The display did not take that scale.");
            return r;
        }
        r.ok = true;
        r.out = out2;
        return r;
    }

    // Anything else.
    r.error = QStringLiteral("That display command is not supported by this compositor.");
    return r;
}

std::unique_ptr<SwayRunner> makeOutputsRunner() {
    const QString xdg = qEnvironmentVariable("XDG_CURRENT_DESKTOP");
    bool kwin = false;
    for (const QString &d : xdg.split(QLatin1Char(':'), Qt::SkipEmptyParts)) {
        const QString low = d.trimmed().toLower();
        if (low == QStringLiteral("kde") || low == QStringLiteral("kwin") || low == QStringLiteral("plasma") ||
            low == QStringLiteral("taos"))
            kwin = true;
    }
    const QString sessionDesktop = qEnvironmentVariable("XDG_SESSION_DESKTOP").toLower();
    if (sessionDesktop.contains(QStringLiteral("kwin")) || sessionDesktop.contains(QStringLiteral("kde")) ||
        sessionDesktop.contains(QStringLiteral("taos-kwin")) || sessionDesktop == QStringLiteral("taos"))
        kwin = true;
    if (kwin)
        return std::make_unique<KScreenRunner>();
    return std::make_unique<SwayMsg>();
}

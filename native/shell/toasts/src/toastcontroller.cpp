// SPDX-License-Identifier: AGPL-3.0-or-later
#include "toastcontroller.h"

#include <QFileInfo>
#include <QIcon>
#include <QPainter>
#include <QUrl>
#include <cstdio>

#include "applaunch.h"
#include "toastmodel.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

ToastController::ToastController(ToastModel *model, ToastSettings *settings, QObject *parent)
    : QObject(parent), m_model(model), m_settings(settings)
{
    auto *icons = new taos::IconWatch({}, this);
    connect(icons, &taos::IconWatch::changed, this, &ToastController::iconsChanged);
    m_launch = [](const QString &program) {
        QString err;
        if (taos::launchApp(program, {}, &err))
            return true;
        fprintf(stderr, "taos-toasts: cannot start %s: %s\n", qPrintable(program), qPrintable(err));
        return false;
    };
}

QObject *ToastController::modelObject() const { return m_model; }
QObject *ToastController::settingsObject() const { return m_settings; }

void ToastController::requestKeyboard(bool on)
{
    if (m_keyboard == on)
        return;
    m_keyboard = on;
    Q_EMIT keyboardChanged();
}

void ToastController::requestFocus()
{
    if (!m_model->rowCount())
        return; // nothing to focus
    requestKeyboard(true);
    Q_EMIT focusRequested();
}

void ToastController::openHistory() { m_launch(u"taos-notifications"_s); }

namespace {
// A picture that fills its square to the corners (a photo, a full bleed tile) is cut round, like the circle it sits
// in. Anything with a shape of its own (most icons) is left as it is.
QPixmap roundedIfFullSquare(const QPixmap &pm)
{
    const QImage img = pm.toImage();
    const int w = img.width() - 1, h = img.height() - 1;
    if (img.width() < 8 || img.width() != img.height())
        return pm;
    for (const QPoint &p : {QPoint(0, 0), QPoint(w, 0), QPoint(0, h), QPoint(w, h), QPoint(w / 2, 0), QPoint(0, h / 2),
                            QPoint(w, h / 2), QPoint(w / 2, h)})
        if (img.pixelColor(p).alpha() < 250)
            return pm;
    QImage out(img.size(), QImage::Format_ARGB32_Premultiplied);
    out.fill(Qt::transparent);
    QPainter g(&out);
    g.setRenderHint(QPainter::Antialiasing);
    g.setPen(Qt::NoPen);
    g.setBrush(QBrush(img));
    g.drawEllipse(QRectF(QPointF(0, 0), QSizeF(img.size())));
    g.end();
    return QPixmap::fromImage(out);
}
} // namespace

QPixmap ToastIconProvider::requestPixmap(const QString &rawId, QSize *size, const QSize &requested)
{
    const QSize want = requested.isValid() && requested.width() > 0 ? requested : QSize(64, 64);
    // The id arrives percent-encoded from QML (a path has slashes and maybe spaces).
    QString id = QUrl::fromPercentEncoding(taos::IconWatch::plainId(rawId).toUtf8());
    if (id.startsWith(u"file://"_s))
        id = QUrl(id).toLocalFile();
    QIcon ic;
    if (id.startsWith(u'/')) {
        if (QFileInfo(id).isFile())
            ic = QIcon(id);
    } else if (!id.isEmpty()) {
        ic = QIcon::fromTheme(id);
        if (ic.isNull())
            ic = QIcon::fromTheme(id.toLower());
        if (ic.isNull()) // a hicolor tree without an index.theme (a bare prefix): look for the scalable file
            for (const QString &d : QIcon::themeSearchPaths()) {
                const QString f = d + u"/hicolor/scalable/apps/"_s + id + u".svg"_s;
                if (QFileInfo::exists(f)) { ic = QIcon(f); break; }
            }
    }
    QPixmap pm = ic.isNull() ? QPixmap() : roundedIfFullSquare(ic.pixmap(want));
    if (pm.isNull()) {
        pm = QPixmap(1, 1); // "no icon": the QML draws the app's initial
        pm.fill(Qt::transparent);
    }
    if (size)
        *size = pm.size();
    return pm;
}

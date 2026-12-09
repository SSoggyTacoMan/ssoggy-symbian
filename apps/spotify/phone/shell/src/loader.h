#ifndef SYMSPOT_LOADER_H
#define SYMSPOT_LOADER_H

#include <QDeclarativeContext>
#include <QDeclarativeError>
#include <QDeclarativeView>
#include <QStringList>
#include <QUrl>

#include "startuplog.h"

// Loads the UI; if it fails (a QML error, or the relay is down in dev mode),
// shows the errors on a fallback page instead of a blank screen.
class QmlLoader : public QObject
{
    Q_OBJECT
public:
    QmlLoader(QDeclarativeView *view, const QUrl &source, const QUrl &fallback)
        : m_view(view), m_source(source), m_fallback(fallback), m_reported(false)
    {
        connect(view, SIGNAL(statusChanged(QDeclarativeView::Status)), this,
                SLOT(onStatus(QDeclarativeView::Status)));
    }

    void start()
    {
        m_view->setSource(m_source);
        onStatus(m_view->status());   // a local source can finish inside setSource()
    }

private slots:
    void onStatus(QDeclarativeView::Status status)
    {
        if (m_view->source() == m_fallback)
            return;
        // The outcome goes to startup.log once the main QML has finished loading, which is
        // later than start() for a remote (dev) source.
        if (status == QDeclarativeView::Ready && !m_reported) {
            startupStep("ui loaded");
            m_reported = true;
        }
        if (status != QDeclarativeView::Error)
            return;
        if (!m_reported) {
            startupStep("ui failed, error page shown");
            m_reported = true;
        }
        // Show what went wrong instead of a blank screen.
        QStringList lines;
        foreach (const QDeclarativeError &e, m_view->errors())
            lines << e.toString();
        m_view->rootContext()->setContextProperty("loadErrors", lines.join(QLatin1String("\n\n")));
        m_view->rootContext()->setContextProperty("loadSource", m_source.toString());
        // The window itself isn't locked (pages set their own orientation),
        // and the fallback is a plain item, not a page: keep it portrait.
        m_view->setAttribute(Qt::WA_LockPortraitOrientation);
        m_view->setSource(m_fallback);
    }

private:
    QDeclarativeView *m_view;
    QUrl m_source;
    QUrl m_fallback;
    bool m_reported;
};

#endif

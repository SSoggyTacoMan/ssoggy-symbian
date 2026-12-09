#ifndef SYMSPOT_LOADER_H
#define SYMSPOT_LOADER_H

#include <QDeclarativeContext>
#include <QDeclarativeError>
#include <QDeclarativeView>
#include <QStringList>
#include <QUrl>

// Loads the UI; if it fails (a QML error, or the relay is down in dev mode),
// shows the errors on a fallback page instead of a blank screen.
class QmlLoader : public QObject
{
    Q_OBJECT
public:
    QmlLoader(QDeclarativeView *view, const QUrl &source, const QUrl &fallback)
        : m_view(view), m_source(source), m_fallback(fallback), m_report(0)
    {
        connect(view, SIGNAL(statusChanged(QDeclarativeView::Status)), this,
                SLOT(onStatus(QDeclarativeView::Status)));
    }

    // Called with "ui loaded" or "ui failed, error page shown" once the main QML has finished
    // loading, which is later than start() for a remote (dev) source.
    void setReporter(void (*report)(const char *)) { m_report = report; }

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
        if (status == QDeclarativeView::Ready && m_report) {
            m_report("ui loaded");
            m_report = 0;
        }
        if (status != QDeclarativeView::Error)
            return;
        if (m_report) {
            m_report("ui failed, error page shown");
            m_report = 0;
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
    void (*m_report)(const char *);
};

#endif

#ifndef RUNNER_H
#define RUNNER_H
#include <QtCore/QObject>
#include <QtCore/QStringList>
#include <QtCore/QUrl>
#include <QtDeclarative/QDeclarativeView>

// What Drive.qml can do from inside the engine.
class Harness : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QStringList opened READ opened)
public:
    Harness(QDeclarativeView *view, const QString &work) : m_view(view), m_work(work), m_finished(false) {}
    QStringList opened() const { return m_opened; }
    bool finished() const { return m_finished; }    // Drive.qml got to its end

public slots:
    void log(const QString &text);
    void fail(const QString &text);
    void shot(const QString &name);
    void open(const QUrl &url);
    void done();

private:
    QDeclarativeView *m_view;
    QString m_work;
    QStringList m_opened;
    bool m_finished;
};
#endif

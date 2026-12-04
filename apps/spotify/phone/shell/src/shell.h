// Symspot shell: hosts the QML UI. During development the QML is loaded over
// HTTP from the relay, so UI changes need no reinstall (PLAN.md, D5).
#ifndef SYMSPOT_SHELL_H
#define SYMSPOT_SHELL_H

#include <QtCore/QObject>
#include <QtCore/QUrl>
#include <QtDeclarative/QDeclarativeView>

class Shell : public QObject
{
    Q_OBJECT
public:
    explicit Shell(QDeclarativeView *view, QObject *parent = 0);
    void start();

private slots:
    void onStatusChanged(QDeclarativeView::Status status);

private:
    QUrl relayQmlUrl() const;
    void showMessage(const QString &message);

    QDeclarativeView *m_view;
    QUrl m_relayUrl;
    bool m_showingMessage;
};

#endif // SYMSPOT_SHELL_H

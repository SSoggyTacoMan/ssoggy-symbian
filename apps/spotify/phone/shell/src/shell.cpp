#include "shell.h"

#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QTextStream>
#include <QtDeclarative/QDeclarativeContext>
#include <QtDeclarative/QDeclarativeError>

// The relay address lives in a one-line text file, so it can be changed from
// the phone's file manager without rebuilding. Memory card first, then phone.
static const char *const kConfigFiles[] = {
    "E:/Data/Symspot/relay.txt",
    "C:/Data/Symspot/relay.txt"
};

// Shown when there is no relay address, or the relay can't be reached.
// The text comes in through a context property, so no escaping is needed.
static const char kMessageQml[] =
    "import QtQuick 1.1\n"
    "Rectangle {\n"
    "    color: \"black\"\n"
    "    Column {\n"
    "        anchors.centerIn: parent\n"
    "        width: parent.width - 48\n"
    "        spacing: 24\n"
    "        Text { text: \"Symspot\"; color: \"#1DB954\"; font.pixelSize: 40 }\n"
    "        Text { text: shellMessage; color: \"white\"; font.pixelSize: 22;\n"
    "               width: parent.width; wrapMode: Text.WordWrap }\n"
    "    }\n"
    "}\n";

Shell::Shell(QDeclarativeView *view, QObject *parent)
    : QObject(parent), m_view(view), m_showingMessage(false)
{
    connect(m_view, SIGNAL(statusChanged(QDeclarativeView::Status)),
            this, SLOT(onStatusChanged(QDeclarativeView::Status)));
}

void Shell::start()
{
    m_relayUrl = relayQmlUrl();
    if (!m_relayUrl.isValid()) {
        showMessage(QString::fromLatin1(
            "No relay address set.\n\n"
            "Create the file E:\\Data\\Symspot\\relay.txt containing the address "
            "of the computer running the relay, for example:\n\n"
            "http://192.168.1.20:8800"));
        return;
    }
    m_view->setSource(m_relayUrl);
}

QUrl Shell::relayQmlUrl() const
{
    for (unsigned i = 0; i < sizeof(kConfigFiles) / sizeof(kConfigFiles[0]); ++i) {
        QFile file(QString::fromLatin1(kConfigFiles[i]));
        if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
            continue;
        QString base = QTextStream(&file).readLine().trimmed();
        while (base.endsWith(QLatin1Char('/')))
            base.chop(1);
        if (base.startsWith(QLatin1String("http://")))
            return QUrl(base + QLatin1String("/qml/main.qml"));
    }
    return QUrl();
}

void Shell::onStatusChanged(QDeclarativeView::Status status)
{
    if (status != QDeclarativeView::Error || m_showingMessage)
        return;
    QString details;
    foreach (const QDeclarativeError &error, m_view->errors())
        details += error.toString() + QLatin1Char('\n');
    showMessage(QString::fromLatin1("Could not load the UI from\n%1\n\n%2")
                    .arg(m_relayUrl.toString(), details));
}

void Shell::showMessage(const QString &message)
{
    m_showingMessage = true;
    m_view->rootContext()->setContextProperty(QLatin1String("shellMessage"), message);
    QFile file(QDir::temp().filePath(QLatin1String("symspot_message.qml")));
    if (file.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
        file.write(kMessageQml, sizeof(kMessageQml) - 1);
        file.close();
        m_view->setSource(QUrl::fromLocalFile(file.fileName()));
    }
}

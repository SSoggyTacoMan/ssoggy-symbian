// qml4check: compile an app's QML and JavaScript with the real Qt 4.8 QML engine.
//
// The phones run Qt 4.7.4 / QtQuick 1.1. A QML or JS file Qt 4 cannot parse leaves the
// app on a white screen with no message, and the desktop harnesses (Qt 6) accept syntax
// Qt 4 rejects. This compiles every .qml file on its own (QDeclarativeComponent), checks
// every .js file with QScriptEngine::checkSyntax (Qt 4's JavaScriptCore, as on the phone),
// then creates main.qml and lets it run for a few seconds to collect its warnings.
//
// usage: qml4check QML_DIR IMPORT_DIR [main.qml] [seconds]
// Exit status 1 if any file fails to compile or main.qml cannot be created.

#include <QtCore/QDir>
#include <QtCore/QDirIterator>
#include <QtCore/QFile>
#include <QtCore/QStringList>
#include <QtCore/QTextStream>
#include <QtCore/QTimer>
#include <QtGui/QApplication>
#include <QtDeclarative/QDeclarativeComponent>
#include <QtDeclarative/QDeclarativeContext>
#include <QtDeclarative/QDeclarativeEngine>
#include <QtDeclarative/QDeclarativeError>
#include <QtDeclarative/QDeclarativePropertyMap>
#include <QtDeclarative/QDeclarativeView>
#include <QtCore/QVariantMap>
#include <QtScript/QScriptEngine>
#include <cstdio>

static QStringList g_messages;

static void handler(QtMsgType type, const char *msg)
{
    const char *kind = "error";
    if (type == QtDebugMsg)
        kind = "debug";
    else if (type == QtWarningMsg)
        kind = "warning";
    if (type != QtDebugMsg)
        g_messages << QString::fromLatin1("%1: %2").arg(QLatin1String(kind), QString::fromLocal8Bit(msg));
    if (type == QtFatalMsg)
        abort();
}

// Stand-in for the Spotify shell's Settings (apps/spotify/phone/shell/src/settings.h): the
// same invokables, kept in memory, so a fresh install's reads return their fallback instead
// of failing as an unknown member of the property map below.
class StubSettings : public QObject
{
    Q_OBJECT
public:
    Q_INVOKABLE QVariant value(const QString &key, const QVariant &fallback = QVariant()) const
    {
        return m_values.contains(key) ? m_values.value(key) : fallback;
    }
    Q_INVOKABLE void setValue(const QString &key, const QVariant &value)
    {
        m_values.insert(key, value);
        emit changed(key);
    }
    Q_INVOKABLE void remove(const QString &key)
    {
        m_values.remove(key);
        emit changed(key);
    }
signals:
    void changed(const QString &key);

private:
    QVariantMap m_values;
};

// Context properties the phones' C++ shells set. Any name works: unknown members are
// undefined at run time, which only matters for the run-time warnings.
static const char *const kContextNames[] = {
    "native", "nativeApi", "relay", "mediaKeys", "pcm", "streamProxy", "localLibrary", "nowPlaying",
    "appVersion", "qtVersion", "sslSupported", "devMode", "loadErrors", "loadSource", "audioCache",
    "bundle", "config", "downloads", "fetcher", "installer", "platform", "recorder", "registry", "uploader",
    "platformStyle", "privateStyle", "screen", "symbian", "platformPopupManager", 0};

int main(int argc, char **argv)
{
    qInstallMsgHandler(handler);
    QApplication app(argc, argv);
    if (argc < 3) {
        fprintf(stderr, "usage: qml4check QML_DIR IMPORT_DIR [main.qml] [seconds]\n");
        return 2;
    }
    QDir qmlDir(QString::fromLocal8Bit(argv[1]));
    QString imports = QString::fromLocal8Bit(argv[2]);
    QString mainFile = argc > 3 ? QString::fromLocal8Bit(argv[3]) : QString::fromLatin1("main.qml");
    int seconds = argc > 4 ? atoi(argv[4]) : 4;
    int failures = 0;

    // 1. JavaScript files, as Qt 4's JavaScriptCore reads them.
    QScriptEngine js;
    QDirIterator jsIt(qmlDir.absolutePath(), QStringList() << QLatin1String("*.js"), QDir::Files,
                      QDirIterator::Subdirectories);
    while (jsIt.hasNext()) {
        QString path = jsIt.next();
        QFile f(path);
        f.open(QIODevice::ReadOnly);
        QStringList lines = QString::fromUtf8(f.readAll()).split(QLatin1Char('\n'));
        for (int i = 0; i < lines.size(); ++i)  // QML directives, not JavaScript
            if (lines[i].trimmed().startsWith(QLatin1String(".pragma")) || lines[i].trimmed().startsWith(QLatin1String(".import")))
                lines[i] = QString();
        QScriptSyntaxCheckResult r = js.checkSyntax(lines.join(QLatin1String("\n")));
        if (r.state() != QScriptSyntaxCheckResult::Valid) {
            ++failures;
            printf("JS-ERROR %s:%d:%d: %s\n", qPrintable(qmlDir.relativeFilePath(path)), r.errorLineNumber(),
                   r.errorColumnNumber(), qPrintable(r.errorMessage()));
        }
    }

    // 2. Every QML file compiled on its own (pages pushed later are covered too).
    QDeclarativeEngine engine;
    engine.addImportPath(imports);
    QDeclarativePropertyMap anything;
    StubSettings settings;
    for (int i = 0; kContextNames[i]; ++i)
        engine.rootContext()->setContextProperty(QLatin1String(kContextNames[i]), &anything);
    engine.rootContext()->setContextProperty(QLatin1String("settings"), &settings);
    QDirIterator it(qmlDir.absolutePath(), QStringList() << QLatin1String("*.qml"), QDir::Files,
                    QDirIterator::Subdirectories);
    while (it.hasNext()) {
        QString path = it.next();
        QDeclarativeComponent c(&engine, QUrl::fromLocalFile(path));
        if (c.isError()) {
            foreach (const QDeclarativeError &e, c.errors()) {
                ++failures;
                printf("QML-ERROR %s:%d:%d: %s\n", qPrintable(qmlDir.relativeFilePath(e.url().toLocalFile())),
                       e.line(), e.column(), qPrintable(e.description()));
            }
        }
    }

    // 3. The app itself: create main.qml and let it run.
    g_messages.clear();
    QDeclarativeView view;
    view.engine()->addImportPath(imports);
    for (int i = 0; kContextNames[i]; ++i)
        view.rootContext()->setContextProperty(QLatin1String(kContextNames[i]), &anything);
    view.rootContext()->setContextProperty(QLatin1String("settings"), &settings);
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    view.resize(360, 640);
    view.setSource(QUrl::fromLocalFile(qmlDir.absoluteFilePath(mainFile)));
    if (view.status() == QDeclarativeView::Error || !view.rootObject()) {
        ++failures;
        printf("MAIN-ERROR %s cannot be created:\n", qPrintable(mainFile));
        foreach (const QDeclarativeError &e, view.errors())
            printf("  %s\n", qPrintable(e.toString()));
    }
    view.show();
    QTimer::singleShot(seconds * 1000, &app, SLOT(quit()));
    app.exec();
    g_messages.removeDuplicates();
    foreach (const QString &m, g_messages)
        printf("RUNTIME %s\n", qPrintable(m));
    printf("SUMMARY %d compile error(s), %d run-time message(s)\n", failures, g_messages.size());
    return failures ? 1 : 0;
}

#include "check.moc"

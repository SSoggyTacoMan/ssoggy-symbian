// drive: run the phone's QML in the real Qt 4 QML engine (QtQuick 1.1) with the stand-ins in mock/,
// step through the screens of a steps file and report every warning. usage: drive MAIN_QML STEPS OUT_DIR
#include <QApplication>
#include <QDeclarativeContext>
#include <QDeclarativeEngine>
#include <QDeclarativeExpression>
#include <QDeclarativeItem>
#include <QDeclarativeView>
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QPainter>
#include <QPixmap>
#include <QStringList>
#include <QTextStream>
#include <QTimer>
#include <QUrl>
#include <cstdio>
#include "attachmentsaver.h"

static QStringList messages;
static int failures = 0;

static void handler(QtMsgType, const char *msg)
{
    const QString text = QString::fromLocal8Bit(msg);
    if (!text.startsWith(QLatin1String("QSslSocket")))     // this image's Qt and OpenSSL don't match; the app uses http
        messages << text;
}

static void wait(int ms)
{
    QEventLoop loop;
    QTimer::singleShot(ms, &loop, SLOT(quit()));
    loop.exec();
}

static void fail(const QString &what)
{
    ++failures;
    printf("FAIL %s\n", what.toUtf8().constData());
}

static QVariant eval(QDeclarativeView &view, QObject *scope, const QString &code, bool report)
{
    // A page's own ids live in the context of what is declared inside it.
    QDeclarativeContext *context = QDeclarativeEngine::contextForObject(scope);
    if (scope != view.rootObject()) {
        foreach (QObject *child, scope->children()) {
            if (QDeclarativeEngine::contextForObject(child)) {
                context = QDeclarativeEngine::contextForObject(child);
                break;
            }
        }
    }
    QDeclarativeExpression expression(context, scope, code);
    const QVariant value = expression.evaluate();
    if (expression.hasError() && report)
        fail(code + QLatin1String(": ") + expression.error().toString());
    return value;
}

static QObject *find(QDeclarativeView &view, const QString &name)
{
    if (name == QLatin1String("root"))
        return view.rootObject();
    if (name == QLatin1String("page"))
        return qvariant_cast<QObject *>(eval(view, view.rootObject(), QLatin1String("app.pageStack.currentPage"), false));
    return view.rootObject()->findChild<QObject *>(name);
}

static bool truthy(const QVariant &v) { return v.isValid() && v.toBool(); }

int main(int argc, char **argv)
{
    qInstallMsgHandler(handler);
    QApplication app(argc, argv);
    if (argc != 4) {
        fprintf(stderr, "usage: drive MAIN_QML STEPS OUT_DIR\n");
        return 2;
    }
    QDir().mkpath(QString::fromLocal8Bit(argv[3]));
    QNetworkAccessManager network;
    AttachmentSaver saver(&network);
    QDeclarativeView view;
    view.engine()->addImportPath(QLatin1String("mock"));
    view.engine()->setOfflineStoragePath(QDir::tempPath() + QLatin1String("/drive-storage"));
    view.rootContext()->setContextProperty(QLatin1String("downloader"), &saver);
    view.rootContext()->setContextProperty(QLatin1String("appVersion"), QString::fromLatin1("qt4"));
    view.setResizeMode(QDeclarativeView::SizeRootObjectToView);
    view.resize(360, 640);
    view.setSource(QUrl::fromLocalFile(QString::fromLocal8Bit(argv[1])));
    view.show();
    if (!view.rootObject()) {
        foreach (const QString &m, messages)
            printf("  %s\n", m.toUtf8().constData());
        return 1;
    }

    QFile steps(QString::fromLocal8Bit(argv[2]));
    if (!steps.open(QIODevice::ReadOnly))
        return 2;
    QTextStream in(&steps);
    in.setCodec("UTF-8");
    int done = 0, shots = 0;
    while (!in.atEnd() && failures == 0) {
        const QString line = in.readLine().trimmed();
        if (line.isEmpty() || line.startsWith(QLatin1Char('#')))
            continue;
        const QString verb = line.section(QLatin1Char(' '), 0, 0);
        const QString target = line.section(QLatin1Char(' '), 1, 1);
        const QString code = line.section(QLatin1Char(' '), 2);
        ++done;
        if (verb == QLatin1String("wait")) {
            wait(target.toInt());
        } else if (verb == QLatin1String("shot")) {
            wait(300);
            QPixmap picture(view.size());
            QPainter painter(&picture);
            view.render(&painter);
            painter.end();
            picture.save(QString::fromLocal8Bit(argv[3]) + QLatin1Char('/') + target + QLatin1String(".png"));
            ++shots;
        } else if (verb == QLatin1String("dialog")) {
            int open = 0;
            foreach (QDeclarativeItem *item, view.rootObject()->findChildren<QDeclarativeItem *>()) {
                if (QString::fromLatin1(item->metaObject()->className()).startsWith(QLatin1String("QueryDialog"))
                        && item->isVisible()) {
                    eval(view, item, QLatin1String("accept()"), true);
                    ++open;
                }
            }
            if (open != 1)
                fail(QString::fromLatin1("one open dialog expected, found %1").arg(open));
        } else {
            QObject *scope = 0;
            bool met = false;
            for (int i = 0; i < (verb == QLatin1String("until") ? 100 : 1) && !met; ++i) {
                if (i)
                    wait(100);
                scope = find(view, target);
                if (!scope)
                    continue;
                if (verb == QLatin1String("run")) {
                    // an expression can't hold several statements, a function body can
                    eval(view, scope, QLatin1String("(function () { ") + code + QLatin1String(" }).call(this)"), true);
                    met = true;
                    wait(100);
                } else {
                    met = truthy(eval(view, scope, code, false));
                }
            }
            if (!met) {
                fail(line);
                if (scope)
                    printf("  it evaluated to: %s\n", eval(view, scope, code, true).toString().toUtf8().constData());
            }
        }
    }
    printf("drive: %d steps, %d screenshots, %d failed\n", done, shots, failures);
    const QRegExp broken(QLatin1String("TypeError|ReferenceError|SyntaxError|Unable to assign|Cannot assign|Binding loop|"
                                       "is not a type|is not a function|non-existent property|Cannot anchor|unavailable"));
    int errors = 0;
    foreach (const QString &m, messages) {
        const bool bad = m.contains(broken);
        errors += bad ? 1 : 0;
        printf("  %s%s\n", bad ? "ERROR " : "", m.toUtf8().constData());
    }
    return failures || errors ? 1 : 0;
}

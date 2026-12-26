// The C++ attachment downloader against server.py: whole files, no overwriting, errors, nothing half-written.
#include <QCoreApplication>
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QSignalSpy>
#include <QTimer>
#include <cstdio>
#include "attachmentsaver.h"
#include "relaytrust.h"

static int failures = 0;
static bool picture = false;    // what the last run() said about its file
static void check(bool ok, const QString &what)
{
    printf("%s %s\n", ok ? "ok  " : "FAIL", qPrintable(what));
    if (!ok)
        ++failures;
}

// Returns "saved:<path>" or "failed:<message>".
static QString run(AttachmentSaver &saver, const QString &url, const QString &name)
{
    QSignalSpy saved(&saver, SIGNAL(saved(QString,bool)));
    QSignalSpy failed(&saver, SIGNAL(failed(QString)));
    QEventLoop loop;
    QObject::connect(&saver, SIGNAL(saved(QString,bool)), &loop, SLOT(quit()));
    QObject::connect(&saver, SIGNAL(failed(QString)), &loop, SLOT(quit()));
    QTimer::singleShot(10000, &loop, SLOT(quit()));
    saver.save(url, QString::fromLatin1("tok"), name);
    if (saved.isEmpty() && failed.isEmpty())
        loop.exec();
    picture = !saved.isEmpty() && saved.at(0).at(1).toBool();
    if (!saved.isEmpty())
        return QString::fromLatin1("saved:") + saved.at(0).at(0).toString();
    return QString::fromLatin1("failed:") + (failed.isEmpty() ? QString() : failed.at(0).at(0).toString());
}

static qint64 size(const QString &result) { return QFile(result.mid(6)).size(); }

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QNetworkAccessManager network;
    AttachmentSaver saver(&network);
    saver.setIdleTimeout(3000);
    const QString base = QString::fromLatin1("http://127.0.0.1:8099/");
    const QString folder = QDir::homePath() + QString::fromLatin1("/Symmagister");

    QString r = run(saver, base + "big", "verslag.pdf");
    check(r == "saved:" + folder + "/verslag.pdf" && size(r) == 3000000, "a 3 MB file arrives whole: " + r);
    r = run(saver, base + "big", "verslag.pdf");
    check(r == "saved:" + folder + "/verslag-1.pdf", "an existing file isn't overwritten: " + r);
    r = run(saver, base + "empty", "leeg.txt");
    check(r.startsWith("failed:") || size(r) == 0, "an empty file doesn't crash: " + r);
    r = run(saver, base + "big", "../../.ssh/authorized_keys");
    check(r == "saved:" + folder + "/authorized_keys", "a path in the name is ignored: " + r);
    check(!picture, "bytes that are no image are no picture");
    r = run(saver, base + "image?1200x900", "klein.png");
    check(r.startsWith("saved:") && picture, "a small image is shown in the app");
    r = run(saver, base + "image?1200x900", "vermomd.txt");
    check(r.startsWith("saved:") && picture, "whatever its name");
    r = run(saver, base + "image?6000x4000", "groot.png");
    check(r.startsWith("saved:") && !picture, "a 24 megapixel image is left to the gallery");
    r = run(saver, base + "401", "a.txt");
    check(r.contains(QString::fromUtf8("niet meer gekoppeld")), "401: " + r);
    r = run(saver, base + "413", "a.txt");
    check(r.contains("te groot"), "413: " + r);
    r = run(saver, base + "cut", "half.bin");
    check(r.contains("mislukt"), "a cut connection fails: " + r);
    for (int i = 0; i < 20; ++i) {     // whether Qt notices is a matter of timing
        r = run(saver, base + "cut", "half.bin");
        if (!r.contains("mislukt"))
            break;
    }
    check(r.contains("mislukt"), "a cut connection fails every time: " + r);
    r = run(saver, base + "cutchunk", "stuk.bin");
    check(r.contains("mislukt"), "a cut chunked answer fails: " + r);
    r = run(saver, base + "stall", "stil.bin");
    check(r.contains("mislukt"), "a stalled download is given up: " + r);
    r = run(saver, "file:///etc/passwd", "p");
    check(r.contains("download-adres"), "only http and https: " + r);
    // The public relay over TLS, with the app's own certificate rule. server.py has "ours" on 8100 and another one on 8101.
    if (QSslSocket::supportsSsl()) {
        const QString ours = QString::fromLatin1("/tmp/tls/ours.crt"), local = QString::fromLatin1("127.0.0.1");
        RelayNetwork relay(local, QSslCertificate::fromPath(ours), 0);
        AttachmentSaver pinned(&relay);
        r = run(pinned, "https://127.0.0.1:8100/big", "tls.pdf");
        check(r.startsWith("saved:") && size(r) == 3000000, "the built-in certificate is trusted: " + r);
        r = run(pinned, "https://127.0.0.1:8101/big", "tls-ander.pdf");
        check(r.startsWith("failed:"), "another certificate isn't: " + r);
        r = run(pinned, "https://localhost:8100/big", "tls-host.pdf");
        check(r.startsWith("failed:"), "nor ours on another address: " + r);
        // A phone that knows the other one as an authority still refuses it for the relay.
        QSslConfiguration known = QSslConfiguration::defaultConfiguration();
        known.setCaCertificates(QSslCertificate::fromPath(QString::fromLatin1("/tmp/tls/other.crt")));
        QSslConfiguration::setDefaultConfiguration(known);
        r = run(pinned, "https://127.0.0.1:8101/big", "tls-bekend.pdf");
        check(r.startsWith("failed:"), "not even when the phone knows it: " + r);
        AttachmentSaver plain(&network);
        r = run(plain, "https://127.0.0.1:8101/big", "tls-gewoon.pdf");
        check(r.startsWith("saved:"), "which it does: " + r);
    } else {
        check(false, "this Qt has no TLS, so the certificate rule wasn't tested");
    }
    QStringList left = QDir(folder).entryList(QDir::Files, QDir::Name);
    check(left.filter(".part").isEmpty() && !left.contains("half.bin") && !left.contains("stuk.bin") && !left.contains("stil.bin")
          && !left.contains("a.txt"),
          "nothing half-written is left: " + left.join(" "));
    return failures ? 1 : 0;
}

#include "locallibrary.h"
#include "nowplaying.h"
#include "settings.h"
#include "sha256.h"
#include "startupguard.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImage>
#include <QTemporaryDir>
#include <QUrl>
#include <QtTest>

namespace {

QByteArray encodedSize(int size, int bytes, int bitsPerByte)
{
    QByteArray result(bytes, '\0');
    for (int i = bytes - 1; i >= 0; --i) {
        result[i] = char(size & ((1 << bitsPerByte) - 1));
        size >>= bitsPerByte;
    }
    return result;
}

QByteArray frame(const QByteArray &id, const QByteArray &payload, int version)
{
    return id + encodedSize(payload.size(), version == 2 ? 3 : 4, version == 4 ? 7 : 8)
           + QByteArray(version == 2 ? 0 : 2, '\0') + payload;
}

QByteArray id3v2(int version, const QByteArray &frames)
{
    return QByteArray("ID3") + char(version) + QByteArray(2, '\0')
           + encodedSize(frames.size(), 4, 7) + frames;
}

QByteArray id3v1(const QByteArray &title, const QByteArray &artist,
                 const QByteArray &album, char track)
{
    QByteArray tag(128, '\0');
    tag.replace(0, 3, "TAG");
    tag.replace(3, title.size(), title);
    tag.replace(33, artist.size(), artist);
    tag.replace(63, album.size(), album);
    tag[126] = track;
    return tag;
}

bool writeFile(const QString &path, const QByteArray &bytes)
{
    if (!QDir().mkpath(QFileInfo(path).absolutePath()))
        return false;
    QFile file(path);
    return file.open(QIODevice::WriteOnly) && file.write(bytes) == bytes.size();
}

class MusicRoot
{
public:
    explicit MusicRoot(const QString &path)
        : previous(qgetenv("SYMSPOT_MUSIC"))
    {
        qputenv("SYMSPOT_MUSIC", QFile::encodeName(path));
    }

    ~MusicRoot()
    {
        if (previous.isNull())
            qunsetenv("SYMSPOT_MUSIC");
        else
            qputenv("SYMSPOT_MUSIC", previous);
    }

private:
    QByteArray previous;
};

} // namespace

class PhoneShellTest : public QObject
{
    Q_OBJECT

private slots:
    // S9: the relay certificate pin is SHA-256, which Qt 4.7 can't compute.
    void sha256MatchesFipsVectors()
    {
        QCOMPARE(sha256Hex(QByteArray()),
                 QByteArray("E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855"));
        QCOMPARE(sha256Hex(QByteArray("abc")),
                 QByteArray("BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD"));
        QCOMPARE(sha256Hex(QByteArray("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq")),
                 QByteArray("248D6A61D20638B8E5C026930C3E6039A33CE45964FF2167F6ECEDD419DB06C1"));
        // Padding edges: 55 bytes fit one block, 56 need a second.
        QCOMPARE(sha256Hex(QByteArray(55, 'x')),
                 QByteArray("D5E285683CD4EFC02D021A5C62014694958901005D6F71E89E0989FAC77E4072"));
        QCOMPARE(sha256Hex(QByteArray(56, 'x')),
                 QByteArray("04C26261370EE7541549D16DEE320C723E3FD14671E66A099AFE0A377C16888E"));
        QCOMPARE(sha256Hex(QByteArray(1000000, 'a')),
                 QByteArray("CDC76E5C9914FB9281A1C7E284D73E67F1809A48A497200E046D39CCC7112CD0"));
    }

    void scannerReadsTags_data()
    {
        QTest::addColumn<int>("version");
        QTest::newRow("ID3v2.2") << 2;
        QTest::newRow("ID3v2.3") << 3;
        QTest::newRow("ID3v2.4") << 4;
    }

    void scannerReadsTags()
    {
        QFETCH(int, version);
        QTemporaryDir temp;
        QVERIFY(temp.isValid());
        // A frame over 127 bytes distinguishes a v2.4 synchsafe size from
        // a v2.3 integer size. Fields after it must still be readable.
        const QByteArray title = QByteArray("\x01\xff\xfe" "N\0" "\xe9\0", 7)
                                 + QByteArray(130, '\0');
        const QByteArray frames = frame(version == 2 ? "TT2" : "TIT2", title, version)
            + frame(version == 2 ? "TRK" : "TRCK", QByteArray("\0" "2/12", 5), version)
            + frame(version == 2 ? "TLE" : "TLEN", QByteArray("\0" "93125", 6), version);
        QVERIFY(writeFile(temp.filePath("tagged.MP3"),
                          id3v2(version, frames) + id3v1("Legacy title", "Artist", "Album", 9)));

        // Scan synchronously here; the model test covers worker delivery.
        class SynchronousScanner : public LibraryScanner
        {
        public:
            explicit SynchronousScanner(const QString &path)
                : LibraryScanner(QStringList() << path, QList<LocalTrack>(), path) {}
            using LibraryScanner::run;
        } scanner(temp.path());
        scanner.run();
        const QList<LocalTrack> tracks = scanner.result();
        QCOMPARE(tracks.size(), 1);
        QCOMPARE(tracks.first().title, QString::fromUtf8("N\xc3\xa9"));
        QCOMPARE(tracks.first().artist, QString("Artist"));
        QCOMPARE(tracks.first().album, QString("Album"));
        QCOMPARE(tracks.first().number, 2);
        QCOMPARE(tracks.first().ms, 93125);
    }

    void libraryScansFiltersAndReloadsCache()
    {
        QTemporaryDir temp;
        QVERIFY(temp.isValid());
        const QString music = temp.filePath("music");
        const QString first = music + "/Disc/one #1.mp3";
        QVERIFY(writeFile(first, id3v1("First", "The Arrows", "Record", 1)));
        QVERIFY(writeFile(music + "/Disc/two.mp3", id3v1("Second", "The Arrows", "Record", 2)));
        // Tag says a title frame has 28 bytes but ends before its payload.
        QVERIFY(writeFile(music + "/Damaged.mp3",
                          id3v2(3, QByteArray("TIT2\0\0\0\x1c\0\0", 10))));
        QVERIFY(writeFile(music + "/Private/Excluded.mp3", QByteArray()));
        QVERIFY(writeFile(music + "/notes.txt", QByteArray("not music")));

        QImage cover(20, 10, QImage::Format_RGB32);
        cover.fill(Qt::blue);
        QImage oversizedCover(1025, 1024, QImage::Format_RGB32);
        oversizedCover.fill(Qt::black);
        QVERIFY(oversizedCover.save(music + "/Disc/folder.png"));
        const QString coverPath = music + "/Disc/cover.png";
        QVERIFY(cover.save(coverPath));

        const MusicRoot root(music);
        const QString cache = temp.filePath("library.dat");
        const QString art = temp.filePath("art");
        {
            LocalLibrary library(cache, art);
            QSignalSpy completed(&library, SIGNAL(scanFinished(int)));
            library.scan();
            QTRY_COMPARE(completed.count(), 1);
            QCOMPARE(completed.first().first().toInt(), 3);
            QVERIFY(library.scanned());
            QVERIFY(!library.scanning());
            QCOMPARE(library.get(0).value("name").toString(), QString("First"));
            QCOMPARE(library.get(1).value("number").toInt(), 2);
            QCOMPARE(library.get(2).value("name").toString(), QString("Damaged"));
            QCOMPARE(library.get(2).value("artists").toString(), QString("Unknown artist"));

            const QVariantMap entry = library.get(0);
            QCOMPARE(entry.value("kind").toString(), QString("local"));
            QVERIFY(entry.value("uri").toString().contains("%23"));
            QCOMPARE(QUrl(entry.value("uri").toString()).toLocalFile(), first);
            QCOMPARE(QUrl(entry.value("img").toString()).toLocalFile(), coverPath);

            library.setFilter("  rECoRD ");
            QCOMPARE(library.entries().size(), 2);
            QCOMPARE(library.total(), 3);
            QVERIFY(library.get(-1).isEmpty());
            QVERIFY(library.get(2).isEmpty());
            library.setFilter("no such track");
            QCOMPARE(library.count(), 0);
            library.setFilter("");
            QCOMPARE(library.count(), 3);
        }
        {
            LocalLibrary cached(cache, art);
            QCOMPARE(cached.total(), 3);
            QCOMPARE(cached.get(0).value("name").toString(), QString("First"));
            QVERIFY(!cached.scanned());
        }
        QFile truncated(cache);
        QVERIFY(truncated.open(QIODevice::ReadWrite));
        QVERIFY(truncated.resize(truncated.size() - 1));
        truncated.close();
        LocalLibrary rejected(cache, art);
        QCOMPARE(rejected.total(), 0);
    }

    void nowPlayingPersistsPopupPreference()
    {
        QTemporaryDir config;
        QVERIFY(config.isValid());
        QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, config.path());
        QSettings::setPath(QSettings::IniFormat, QSettings::SystemScope, config.path());
        {
            Settings settings;
            NowPlaying nowPlaying(0, 0, &settings);
            QSignalSpy changed(&nowPlaying, SIGNAL(popupsChanged()));
            QVERIFY(nowPlaying.popups());
            QVERIFY(!nowPlaying.widgetAvailable());
            QVERIFY(!nowPlaying.bluetoothInfo());
            nowPlaying.setPopups(false);
            nowPlaying.setPopups(false);
            QCOMPARE(changed.count(), 1);
        }
        {
            Settings settings;
            NowPlaying nowPlaying(0, 0, &settings);
            QVERIFY(!nowPlaying.popups());
        }
    }

    void nowPlayingOnlyAnnouncesLatestBackgroundSong()
    {
        QTemporaryDir config;
        QVERIFY(config.isValid());
        QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, config.path());
        QSettings::setPath(QSettings::IniFormat, QSettings::SystemScope, config.path());
        Settings settings;
        NowPlaying nowPlaying(0, 0, &settings);
        nowPlaying.setPlayback(true, 0);
        QEvent background(QEvent::ApplicationDeactivate);
        QCoreApplication::sendEvent(qApp, &background);
        nowPlaying.setTrack("first", "First", "Artist", "", 90000, "");
        nowPlaying.setTrack("second", "Second", "Artist", "", 90000, "");
        QTest::ignoreMessage(QtDebugMsg, "now playing: \"Second\" - \"Artist\"");
        // Deliver the debounce callback directly. No sleeps or wall clock assumptions.
        QVERIFY(QMetaObject::invokeMethod(&nowPlaying, "announce", Qt::DirectConnection));
    }

    // startupguard.h: a launch that died in an optional native part leaves it out next time.
    void startupGuardSkipsWhatKilledTheLastLaunch_data()
    {
        QTest::addColumn<QString>("log");
        QTest::addColumn<bool>("keys");
        QTest::addColumn<bool>("widget");
        QTest::addColumn<bool>("library");
        QTest::newRow("first launch") << "" << false << false << false;
        QTest::newRow("clean run") << "start\nmedia keys\nshown\nwidget start\nwidget ok\nrunning" << false << false << false;
        QTest::newRow("closed normally") << "start\nshown\nrunning\nclosed" << false << false << false;
        QTest::newRow("died in keys") << "start\nsettings, relay\nmedia keys\n" << true << false << false;
        QTest::newRow("died in widget") << "start\nshown\nwidget start" << false << true << false;
        QTest::newRow("died in library") << "start\nplayers\nlibrary" << false << false << true;
        QTest::newRow("died in QML") << "start\nloading ui" << false << false << false;
        QTest::newRow("skips carry over") << "start\nskip:keys\nmedia keys skipped\nlibrary" << true << false << true;
        QTest::newRow("clean run ends skips") << "start\nskip:keys\nmedia keys skipped\nrunning" << false << false << false;
        QTest::newRow("widget unavailable is fine") << "start\nshown\nwidget start\nwidget unavailable" << false << false << false;
        QTest::newRow("widget skipped before running keeps skips") << "start\nskip:keys\nskip:widget\nmedia keys skipped\nwidget skipped" << true << true << false;
        QTest::newRow("widget ok before running keeps key skip") << "start\nskip:keys\nmedia keys skipped\nwidget ok" << true << false << false;
    }

    void startupGuardSkipsWhatKilledTheLastLaunch()
    {
        QFETCH(QString, log);
        QFETCH(bool, keys);
        QFETCH(bool, widget);
        QFETCH(bool, library);
        StartupGuard g = StartupGuard::decide(log.split(QLatin1Char('\n')));
        QCOMPARE(g.skipKeys, keys);
        QCOMPARE(g.skipWidget, widget);
        QCOMPARE(g.skipLibrary, library);
        QCOMPARE(g.notes.size(), int(keys) + int(widget) + int(library));
        QCOMPARE(g.skipLines().size(), g.notes.size());
    }
};

QTEST_MAIN(PhoneShellTest)
#include "tst_phone_shell.moc"

#ifndef SYMSPOT_STARTUPGUARD_H
#define SYMSPOT_STARTUPGUARD_H

#include <QFile>
#include <QString>
#include <QStringList>

// Crash-loop guard. startup.log (see startuplog.h) names each start-up step before it runs, and
// "running" once the window has been up for a few seconds. When the previous launch's log ends in
// one of the optional native parts below, that part killed Symspot last time: this launch leaves it
// out, so the app opens and can say what it skipped instead of closing again.
//
// Optional parts and the log line written just before each one starts:
//   "media keys"   volume/headset keys and Bluetooth song info (RemCon)
//   "widget start" the home screen widget (HS Widget Publisher)
//   "library"      the scan of music files on the phone
// A part stays off while "skip:<part>" lines are carried over; it comes back after a launch that
// reached "running" with it left out, so one bad start doesn't disable it forever: the next clean
// launch tries it again.
struct StartupGuard
{
    bool skipKeys;
    bool skipWidget;
    bool skipLibrary;
    QStringList notes;   // plain sentences for the Settings page

    StartupGuard() : skipKeys(false), skipWidget(false), skipLibrary(false) {}

    // `previous` is the previous launch's startup.log, one step per line.
    static StartupGuard decide(const QStringList &previous)
    {
        StartupGuard g;
        QString last;
        for (int i = previous.size() - 1; i >= 0; --i) {
            QString line = previous.at(i).trimmed();
            if (!line.isEmpty() && !line.startsWith(QLatin1String("skip:"))) {
                last = line;
                break;
            }
        }
        // Parts already skipped by the run that died stay off until a run gets to "running".
        foreach (const QString &line, previous) {
            if (line == QLatin1String("skip:keys"))
                g.skipKeys = true;
            else if (line == QLatin1String("skip:widget"))
                g.skipWidget = true;
            else if (line == QLatin1String("skip:library"))
                g.skipLibrary = true;
        }
        // A clean previous run (window up, or closed normally): try everything again.
        if (last.isEmpty() || last == QLatin1String("running") || last == QLatin1String("closed"))
            return StartupGuard();
        // It died inside an optional part: leave that part out this time. The widget
        // step finishing (ok, unavailable or skipped-by-choice) proves only the
        // widget: it adds no new skip, and the restored skips above stay in force
        // because "running" (written seconds later) was never reached.
        if (last == QLatin1String("media keys"))
            g.skipKeys = true;
        else if (last == QLatin1String("widget start"))
            g.skipWidget = true;
        else if (last == QLatin1String("library"))
            g.skipLibrary = true;
        if (g.skipKeys)
            g.notes << QLatin1String("Symspot closed while it set up the volume and headset keys, so they are off for now.");
        if (g.skipWidget)
            g.notes << QLatin1String("Symspot closed while it started the home screen widget, so the widget is off for now.");
        if (g.skipLibrary)
            g.notes << QLatin1String("Symspot closed while it read the music on this phone, so that list is off for now.");
        return g;
    }

    QStringList skipLines() const
    {
        QStringList lines;
        if (skipKeys)
            lines << QLatin1String("skip:keys");
        if (skipWidget)
            lines << QLatin1String("skip:widget");
        if (skipLibrary)
            lines << QLatin1String("skip:library");
        return lines;
    }

    // The previous startup.log, read before this launch rewrites it.
    static QStringList readLog(const QString &path)
    {
        QFile file(path);
        if (!file.open(QIODevice::ReadOnly | QIODevice::Text))
            return QStringList();
        return QString::fromLatin1(file.readAll()).split(QLatin1Char('\n'));
    }
};

#endif

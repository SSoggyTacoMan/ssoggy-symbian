# Desktop Qt 5 test target. Build out of tree with qmake and run with
# QT_QPA_PLATFORM=offscreen when a display server is unavailable.
QT += testlib widgets network
CONFIG += testcase c++11
TARGET = phone_shell_tests
INCLUDEPATH += ../shell/src
SOURCES += tst_phone_shell.cpp \
    ../shell/src/locallibrary.cpp \
    ../shell/src/libraryscanner.cpp \
    ../shell/src/id3tags.cpp \
    ../shell/src/nowplaying.cpp \
    ../shell/src/mediakeys.cpp \
    ../shell/src/settings.cpp \
    ../shell/src/sha256.cpp
HEADERS += ../shell/src/locallibrary.h \
    ../shell/src/libraryscanner.h \
    ../shell/src/id3tags.h \
    ../shell/src/nowplaying.h \
    ../shell/src/mediakeys.h \
    ../shell/src/settings.h \
    ../shell/src/sha256.h \
    ../shell/src/startuplog.h \
    ../shell/src/startupguard.h

TEMPLATE = app
TARGET = signcheck
QT += network declarative
CONFIG += console
INCLUDEPATH += ../../client/app/src
HEADERS += ../../client/app/src/relay.h ../../client/app/src/sha256.h
SOURCES += main.cpp ../../client/app/src/relay.cpp ../../client/app/src/sha256.cpp
DEFINES += BELLE_SIGNCHECK

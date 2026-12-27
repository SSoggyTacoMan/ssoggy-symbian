# Host test of src/pinning.h against two real TLS servers (run.sh).
QT += core network declarative
CONFIG += console
TARGET = pinning_test
INCLUDEPATH += ../../src
HEADERS += ../../src/pinning.h
SOURCES += test_pinning.cpp

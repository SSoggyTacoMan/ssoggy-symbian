TEMPLATE = app
TARGET = savertest
CONFIG += console
QT = core gui network testlib
QMAKE_CXXFLAGS += -std=c++98 -Wall
INCLUDEPATH += ../../../phone/src
HEADERS += ../../../phone/src/attachmentsaver.h
SOURCES += test.cpp ../../../phone/src/attachmentsaver.cpp

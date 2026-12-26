TEMPLATE = app
TARGET = savertest
CONFIG += console
QT = core gui declarative network testlib
QMAKE_CXXFLAGS += -std=c++98 -Wall
INCLUDEPATH += ../../../phone/src
HEADERS += ../../../phone/src/attachmentsaver.h ../../../phone/src/relaytrust.h
SOURCES += test.cpp ../../../phone/src/attachmentsaver.cpp

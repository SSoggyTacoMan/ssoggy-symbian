TEMPLATE = app
TARGET = drive
CONFIG += console
QT += declarative network
QMAKE_CXXFLAGS += -std=c++98
INCLUDEPATH += ../../phone/src
HEADERS += ../../phone/src/attachmentsaver.h
SOURCES += drive.cpp ../../phone/src/attachmentsaver.cpp

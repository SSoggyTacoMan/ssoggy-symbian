# Symbslack: Qt 4.7.4/4.8 + Qt Quick 1.1 + Qt Quick Components for Symbian 1.1
# Build with Qt SDK 1.2.1 (Symbian Belle target) -> produces symbslack.sis
TEMPLATE = app
TARGET = Symbslack

QT += declarative network
CONFIG += qt-components
# QtMobility (feedback, multimedia) is only imported from QML at runtime and ships in
# Belle's ROM; no C++ uses it, so no MOBILITY build config is needed.

SOURCES += main.cpp native/native.cpp native/photos.cpp native/imageprovider.cpp native/pair.cpp
HEADERS += pinning.h native/native.h native/photos.h native/imageprovider.h native/pair.h
INCLUDEPATH += native

RESOURCES += symbslack.qrc
OTHER_FILES += qml/*.qml qml/js/*.js

# `qmake CONFIG+=dev`: load QML from E:/F:/C:\Data\Symbslack\qml if present (UI iteration).
# Release builds never read that path (any app can write E:\Data).
dev: DEFINES += SYMBSLACK_DEV

symbian {
    # 0xE... = test/development UID range. Delight's InstallServer accepts unsigned .sis.
    # Not Symbiscord's UID, so both can be installed side by side.
    TARGET.UID3 = 0xE51AC500
    TARGET.CAPABILITY += NetworkServices
    # Default heap is small; QML engine + decoded images need room.
    TARGET.EPOCHEAPSIZE = 0x40000 0x4000000
    TARGET.EPOCSTACKSIZE = 0x14000

    LIBS += -lavkon -leikcore -lcone
    # Discreet popups (akndiscreetpopup.h is a platform middleware header) and minimize().
    MMP_RULES += "SYSTEMINCLUDE /epoc32/include/platform/mw"
    LIBS += -laknskins -lws32
    # random: TRandom::SecureRandomL (multipart boundaries).
    LIBS += -lrandom

    ICON = symbslack.svg

    vendorinfo = "%{\"Symbslack\"}" ":\"Symbslack\""
    my_deployment.pkg_prerules += vendorinfo
    DEPLOYMENT += my_deployment

    # Mention tone as a real file (SoundEffect cannot play from qrc on Symbian).
    tone.sources = qml/sounds/ping.wav
    tone.path = c:/data/Symbslack/sounds
    DEPLOYMENT += tone

    DEPLOYMENT.display_name = Symbslack
    VERSION = 1.0.0
}

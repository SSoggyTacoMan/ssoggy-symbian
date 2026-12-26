# Symao3: read AO3 fanfiction (EPUBs uploaded to the ao3relay) on a Symbian Belle phone.
# QML, with one native part: src/pinning.h pins the relay's self-signed certificate.
TEMPLATE = app
TARGET = Symao3
VERSION = 0.1.0
QT += declarative network

HEADERS += src/pinning.h
SOURCES += src/main.cpp
RESOURCES += app.qrc
OTHER_FILES += $$files(qml/*.qml) $$files(qml/js/*.js)

# `qmake CONFIG+=dev`: load QML from E:/F:/C:\\Data\\Symao3\\qml if present (UI iteration).
# Release builds never do this.
dev: DEFINES += SYMAO3_DEV

symbian {
    # 0xE... = unprotected test UID range, fine for self-signed installs.
    # Distinct from Symchat 0xE1B3C4A2, Symspot 0xE5F07A01, Symbiscord 0xE0D15C0D, Symstore 0xE5707E01.
    TARGET.UID3 = 0xE5A03001
    TARGET.CAPABILITY = NetworkServices
    TARGET.EPOCHEAPSIZE = 0x40000 0x2000000
    TARGET.EPOCSTACKSIZE = 0x14000
    ICON = icons/symao3.svg

    # The same Qt Quick Components dependency the other apps declare (in Belle firmware).
    vendorinfo = "%{\"Symao3\"}" ":\"Symao3\""
    componentsdep = "(0x200346DE), 1, 1, 0, {\"Qt Quick components for Symbian\"}"
    app_deployment.pkg_prerules += vendorinfo componentsdep
    DEPLOYMENT += app_deployment
    DEPLOYMENT.display_name = Symao3
}

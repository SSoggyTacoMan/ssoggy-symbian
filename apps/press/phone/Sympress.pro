# Sympress: an RSS and Dutch news reader for Symbian Belle, talking to sympress-relay.
# QML app: the only C++ is the bootstrap in src/main.cpp and the relay's certificate in src/relaytrust.h.
TEMPLATE = app
TARGET = Sympress
VERSION = 0.2.0
QT += declarative network

SOURCES += src/main.cpp
HEADERS += src/relaytrust.h
RESOURCES += app.qrc
OTHER_FILES += $$files(qml/*.qml) $$files(qml/pages/*.qml) $$files(qml/components/*.qml) $$files(qml/js/*.js)

# `qmake CONFIG+=dev`: load QML from E:/F:/C:\\Data\\Sympress\\qml if present (UI iteration).
# Release builds never do this.
dev: DEFINES += SYMPRESS_DEV

symbian {
    # 0xE... = unprotected test UID range, fine for self-signed installs.
    # Distinct from Symchat 0xE1B3C4A2, Symspot 0xE5F07A01, Symbiscord 0xE0D15C0D, Symstore 0xE5707E01, Symao3 0xE5A03001.
    TARGET.UID3 = 0xE59E5501
    TARGET.CAPABILITY = NetworkServices
    TARGET.EPOCHEAPSIZE = 0x40000 0x2000000
    TARGET.EPOCSTACKSIZE = 0x14000
    ICON = icons/sympress.svg

    # The same Qt Quick Components dependency the other apps declare (in Belle firmware).
    vendorinfo = "%{\"Sympress\"}" ":\"Sympress\""
    componentsdep = "(0x200346DE), 1, 1, 0, {\"Qt Quick components for Symbian\"}"
    app_deployment.pkg_prerules += vendorinfo componentsdep
    DEPLOYMENT += app_deployment
    DEPLOYMENT.display_name = Sympress
}

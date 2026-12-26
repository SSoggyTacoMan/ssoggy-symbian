# Symmagister: Magister (timetable, grades, messages) on a Symbian Belle phone.
# Qt Quick 1.1 app with a tiny C++ shell: QDeclarativeView bootstrap plus the attachment
# downloader (Qt Quick 1.1 XMLHttpRequest cannot save binary files).
TEMPLATE = app
TARGET = Symmagister
VERSION = 0.1.0
QT += declarative network

HEADERS += src/attachmentsaver.h src/relaytrust.h src/version.h
SOURCES += src/main.cpp src/attachmentsaver.cpp
RESOURCES += app.qrc
OTHER_FILES += $$files(qml/*.qml) $$files(qml/js/*.js)

# `qmake CONFIG+=dev`: load QML from E:/F:/C:\Data\Symmagister\qml if present.
# Release builds never do this.
dev: DEFINES += SYMMAGISTER_DEV

symbian {
    # 0xE... = unprotected test UID range, fine for self-signed installs.
    # Distinct from Symao3 0xE5A03001 and the other apps in this monorepo.
    TARGET.UID3 = 0xE5A03101
    TARGET.CAPABILITY = NetworkServices
    TARGET.EPOCHEAPSIZE = 0x40000 0x2000000
    TARGET.EPOCSTACKSIZE = 0x14000
    ICON = icons/symmagister.svg

    # The same Qt Quick Components dependency the other apps declare (in Belle firmware).
    vendorinfo = "%{\"Symmagister\"}" ":\"Symmagister\""
    componentsdep = "(0x200346DE), 1, 1, 0, {\"Qt Quick components for Symbian\"}"
    app_deployment.pkg_prerules += vendorinfo componentsdep
    DEPLOYMENT += app_deployment
    DEPLOYMENT.display_name = Symmagister
}

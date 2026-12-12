# Symchat: unofficial WhatsApp client for Symbian^3 / Belle that talks to a self-hosted relay.
TEMPLATE = app
TARGET = Symchat
VERSION = 1.1.0
QT += declarative network
# Qt Mobility 1.2 is in Belle's firmware: QtMultimediaKit records voice notes.
CONFIG += mobility
MOBILITY += multimedia

HEADERS += src/version.h src/sha256.h src/relay.h src/audiocache.h src/downloads.h \
    src/filepolicy.h src/platform.h src/recorder.h src/storage.h src/uploader.h
SOURCES += src/main.cpp src/sha256.cpp src/relay.cpp src/audiocache.cpp src/downloads.cpp \
    src/filepolicy.cpp src/platform.cpp src/recorder.cpp src/storage.cpp src/uploader.cpp
RESOURCES += app.qrc
OTHER_FILES += $$files(qml/*.qml) $$files(qml/js/*.js)

symbian {
    # 0xE... = unprotected test UID range, fine for self-signed installs
    # Kept from the Belle Chat days: the same UID upgrades installed copies in place, key and chats included.
    TARGET.UID3 = 0xE1B3C4A2
    # UserEnvironment: microphone (voice notes). Both are user-grantable for self-signed apps.
    TARGET.CAPABILITY = NetworkServices UserEnvironment
    TARGET.EPOCHEAPSIZE = 0x100000 0x4000000
    ICON = icons/symchat.svg

    # akndiscreetpopup.h lives in the platform middleware headers
    MMP_RULES += "SYSTEMINCLUDE /epoc32/include/platform/mw"
    LIBS += -lavkon -laknskins -lcone -lws32 -leikcore -lhwrmvibraclient -lprofileengine -lmediaclientaudio -lefsrv

    # localized vendor shows "Symchat"; the unique vendor must stay "Belle Chat" or installed copies refuse the upgrade
    vendorinfo = "%{\"Symchat\"}" ":\"Belle Chat\""
    # Qt Quick Components for Symbian 1.1 (in Belle firmware; the installer says so if missing)
    componentsdep = "(0x200346DE), 1, 1, 0, {\"Qt Quick components for Symbian\"}"
    app_deployment.pkg_prerules += vendorinfo componentsdep
    DEPLOYMENT += app_deployment
    DEPLOYMENT.display_name = Symchat
}

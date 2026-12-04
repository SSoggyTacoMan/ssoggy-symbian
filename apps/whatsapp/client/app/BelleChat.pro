# Belle Chat: unofficial chat client for Symbian^3 / Belle that talks to a self-hosted relay.
TEMPLATE = app
TARGET = BelleChat
VERSION = 1.0.0
QT += declarative network
DEFINES += BELLE_VERSION=\\\"$$VERSION\\\"

HEADERS += src/relay.h src/audiocache.h src/platform.h
SOURCES += src/main.cpp src/relay.cpp src/audiocache.cpp src/platform.cpp
RESOURCES += app.qrc
OTHER_FILES += $$files(qml/*.qml) $$files(qml/js/*.js)

symbian {
    # 0xE... = unprotected test UID range, fine for self-signed installs
    TARGET.UID3 = 0xE1B3C4A2
    TARGET.CAPABILITY = NetworkServices
    TARGET.EPOCHEAPSIZE = 0x100000 0x4000000
    ICON = icons/bellechat.svg

    # akndiscreetpopup.h lives in the platform middleware headers
    MMP_RULES += "SYSTEMINCLUDE /epoc32/include/platform/mw"
    LIBS += -lavkon -laknskins -lcone -lws32 -leikcore -lhwrmvibraclient

    vendorinfo = "%{\"Belle Chat\"}" ":\"Belle Chat\""
    # Qt Quick Components for Symbian 1.1 (in Belle firmware; the installer says so if missing)
    componentsdep = "(0x200346DE), 1, 1, 0, {\"Qt Quick components for Symbian\"}"
    app_deployment.pkg_prerules += vendorinfo componentsdep
    DEPLOYMENT += app_deployment
    DEPLOYMENT.display_name = Belle Chat
}

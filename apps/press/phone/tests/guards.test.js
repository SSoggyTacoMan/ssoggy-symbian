// Rules for the phone's source that no other check sees.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { PHONE, load, read } = require("./load.js");

const files = (dir, ext) => fs.readdirSync(path.join(PHONE, dir)).filter((f) => f.endsWith(ext)).map((f) => dir + "/" + f);
const qml = [...files("qml", ".qml"), ...files("qml/pages", ".qml"), ...files("qml/components", ".qml")];
const js = files("qml/js", ".js");
const code = (rel) => read(rel).replace(/^\s*\/\/.*$/gm, "").replace(/\s\/\/ .*$/gm, "");

function blocks(src, type) {
    const found = [];
    for (const m of src.matchAll(new RegExp("(?<![\\w.])" + type + "\\s*\\{", "g"))) {
        let depth = 1, i = m.index + m[0].length;
        while (depth && i < src.length) depth += { "{": 1, "}": -1 }[src[i++]] || 0;
        found.push(src.slice(m.index, i));
    }
    return found;
}

test("user-facing text lives in strings.js", () => {
    for (const f of qml) {
        const m = code(f).match(/\b(text|title|detail|label|placeholderText|titleText|message|acceptButtonText|rejectButtonText|action):\s*"[^"]*[A-Za-z]{2}[^"]*"/);
        assert.ok(!m || /^name|"(unread|today)"/.test(m[0]), f + ": " + (m && m[0]));
    }
});

test("every string that is used exists, and every string is used", () => {
    const strings = load("strings.js"), used = new Set();
    for (const f of [...qml, ...js.filter((f) => !f.endsWith("strings.js"))]) {
        const src = code(f);
        for (const m of src.matchAll(/\b(?:S|s|texts)\.([a-zA-Z]\w*)/g)) {
            if (/^(length|replace|indexOf|substring|charAt)$/.test(m[1])) continue;
            assert.ok(m[1] in strings, f + ": " + m[1]);
            used.add(m[1]);
        }
    }
    assert.deepEqual(Object.keys(strings).filter((k) => !used.has(k)), []);
});

test("text is plain, except the relay's own markup in the reader", () => {
    for (const f of qml) {
        for (const b of blocks(code(f), "Text")) assert.match(b, /textFormat: /, f + ": Text without textFormat");
        const rich = code(f).match(/RichText|StyledText|AutoText/g) || [];
        assert.equal(rich.length, f.endsWith("ReaderPage.qml") ? 1 : 0, f);
    }
});

test("versions agree", () => {
    assert.equal(load("strings.js").version, /^VERSION = (\S+)$/m.exec(read("Sympress.pro"))[1]);
    assert.match(fs.readFileSync(path.join(PHONE, "../relay/pyproject.toml"), "utf8"), /^version = "0\.1\.0"$/m);
});

test("the app's UID is its own", () => {
    const uid = /TARGET\.UID3 = (0xE[0-9A-F]{7})/.exec(read("Sympress.pro"))[1];
    const apps = path.join(PHONE, "../..");
    const others = ["ao3/phone/Symao3.pro", "discord/phone/symbiscord.pro", "slack/phone/symbslack.pro", "spotify/phone/shell/symspot.pro",
                    "store/phone/Symstore.pro", "whatsapp/client/app/Symchat.pro"];
    for (const f of others) assert.ok(!fs.readFileSync(path.join(apps, f), "utf8").includes(uid), f);
});

test("release builds never load QML from the memory card", () => {
    const src = read("src/main.cpp");
    const dev = src.slice(src.indexOf("#ifdef SYMPRESS_DEV"), src.indexOf("#endif"));
    assert.ok(dev.includes("E:/Data"));
    assert.ok(!src.replace(dev, "").includes("/Data/"));
    assert.match(read("Sympress.pro"), /^dev: DEFINES \+= SYMPRESS_DEV$/m);
});

test("the token stays out of addresses and logs", () => {
    for (const f of [...qml, ...js]) {
        assert.ok(!/console\.|print\(/.test(code(f)), f);
        for (const line of code(f).split("\n").filter((l) => /token/.test(l))) assert.ok(!/[?&]|openUrlExternally/.test(line) || /===|&&/.test(line), f + ": " + line);
    }
});

test("every relay path the phone uses is in the protocol", () => {
    const protocol = fs.readFileSync(path.join(PHONE, "../docs/PROTOCOL.md"), "utf8");
    for (const m of code("qml/components/Client.qml").matchAll(/send\("(GET|POST|DELETE)", "(\/[a-z]+)/g)) assert.ok(protocol.includes(`${m[1]} ${m[2]}`), m[0]);
});

test("the built-in relay is the one whose certificate the app carries", () => {
    const config = load("config.js");
    const host = new URL(config.relay).hostname;
    assert.ok(config.relay.startsWith("https://"));
    assert.ok(read("src/main.cpp").includes(`QLatin1String("${host}"), QLatin1String(":/certs/relay.crt")`));
    assert.equal(new URL(config.audio).hostname, host);
    assert.ok(read("app.qrc").includes("<file>certs/relay.crt</file>"));
    assert.match(read("certs/relay.crt"), /^-----BEGIN CERTIFICATE-----/);
    assert.doesNotMatch(read("certs/relay.crt"), /PRIVATE/);
    const cert = new (require("node:crypto").X509Certificate)(read("certs/relay.crt"));
    assert.ok(Date.parse(cert.validTo) > Date.now() + 365 * 86400e3, "the pinned certificate runs out within a year");
});

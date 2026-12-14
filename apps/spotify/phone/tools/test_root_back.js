// Test the root page's Back and Exit handlers without Symbian Qt.
//
//     node phone/tools/test_root_back.js

"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function readQml(file) {
    return fs.readFileSync(path.join(__dirname, "..", "qml", file), "utf8");
}

// Extract only the JS snippets and signal wiring we exercise. The full QML
// component needs Nokia's widgets and context properties to instantiate.
function snippet(source, pattern, label) {
    const match = source.match(pattern);
    assert.ok(match, "Could not find " + label);
    return match[1];
}

const main = readQml("main.qml");
const page = readQml("pages/MainPage.qml");
const rootPage = snippet(main, /^ *MainPage\s*\{\s*\n([\s\S]*?)^ {8}\}/m, "the MainPage instance");
const functions = ["askExit", "backFromRoot"].map(name => snippet(main,
    new RegExp("^ *(function " + name + "\\(\\)\\s*\\{[\\s\\S]*?^ {4}\\})", "m"), name));
const backClick = snippet(page, /iconSource:\s*"toolbar-back"\s*\n\s*onClicked:[ \t]*([^\r\n]+)/, "toolbar Back click handler");
const exitClick = snippet(page, /text:\s*"Exit"\s*\n\s*onClicked:[ \t]*([^\r\n]+)/, "menu Exit click handler");

function click(handler, store, shell = "current") {
    const actions = [];
    const context = vm.createContext({
        appStore: store,  // main.qml's Store id
        exitDialog: { open: () => actions.push("prompt") },
        Qt: { quit: () => actions.push("quit") },
        page: {},
    });
    if (shell === "current") {
        context.nowPlaying = {
            sendToBackground() {
                assert.equal(this, context.nowPlaying);
                actions.push("background");
            },
        };
    } else if (shell !== "absent") {
        context.nowPlaying = shell;
    }

    vm.runInContext(functions.join("\n"), context);
    context.window = { askExit: context.askExit, backFromRoot: context.backFromRoot };
    for (const name of ["backRequested", "exitRequested"]) {
        // A QML signal dispatches to the corresponding handler on MainPage.
        assert.match(page, new RegExp("^\\s*signal " + name + "\\s*\\(", "m"));
        const binding = "on" + name[0].toUpperCase() + name.slice(1);
        const code = snippet(rootPage, new RegExp("^\\s*" + binding + ":[ \\t]*([^\\r\\n]+)", "m"), binding);
        context.page[name] = () => vm.runInContext(code, context);
    }
    vm.runInContext(handler, context);
    return actions;
}

for (const [source, store] of [
    ["Spotify on this phone", { playing: true, onPhone: true, phoneIsPlayer: true, localMode: false }],
    ["local files", { playing: true, onPhone: true, phoneIsPlayer: false, localMode: true }],
    ["Spotify on another device", { playing: true, onPhone: false, phoneIsPlayer: false, localMode: false }],
]) {
    test("Back only backgrounds during " + source, () => {
        assert.deepEqual(click(backClick, store), ["background"]);
    });
}

test("Back quits without prompting when playback on the phone is paused", () => {
    assert.deepEqual(click(backClick, { playing: false, onPhone: true }), ["quit"]);
});

test("Back also quits when nothing is playing and the shell object is absent", () => {
    assert.deepEqual(click(backClick, { playing: false, onPhone: false }, "absent"), ["quit"]);
});

for (const [description, shell] of [
    ["absent", "absent"],
    ["too old to provide the method", {}],
    ["exposing a non-callable property", { sendToBackground: true }],
]) {
    test("Back prompts during phone playback when the shell is " + description, () => {
        assert.deepEqual(click(backClick, { playing: true, onPhone: true }, shell), ["prompt"]);
    });
}

test("Back quits with an older shell when playback is on another device", () => {
    assert.deepEqual(click(backClick, { playing: true, onPhone: false }, {}), ["quit"]);
});

test("Options → Exit prompts during phone playback even when backgrounding is available", () => {
    assert.deepEqual(click(exitClick, { playing: true, onPhone: true }), ["prompt"]);
});

test("Options → Exit quits during playback on another device", () => {
    assert.deepEqual(click(exitClick, { playing: true, onPhone: false }), ["quit"]);
});

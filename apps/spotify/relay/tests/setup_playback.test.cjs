const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");

// The pytest driver sends the rendered setup page. Use its actual IDs,
// initial visibility, and script; replace only the browser and HTTP APIs.
const page = readFileSync(0, "utf8");
const script = page.match(/<script>([\s\S]*?)<\/script>/)[1];
const stepIds = ["s1", "s2", "s3", "s4"];

function sectionMarkup(id) {
    return page.match(new RegExp('<section id="' + id + '"[^>]*>([\\s\\S]*?)</section>'))[1];
}

function setupPage() {
    const elements = new Map();
    const headings = new Map();
    for (const [, id, attrs] of page.matchAll(/<\w+\b[^>]*\bid="([^"]+)"([^>]*)>/g)) {
        elements.set(id, { hidden: /\bhidden\b/.test(attrs), addEventListener() {},
            classList: { toggle() {} }, append() {}, replaceChildren() {} });
    }
    for (const id of stepIds) {
        const heading = { textContent: sectionMarkup(id).match(/<span class="n"><span>(\d+)<\/span>/)[1] };
        headings.set("#" + id + " .n span", heading);
        elements.get(id).querySelector = (selector) => headings.get("#" + id + " " + selector);
    }
    const get = (id) => {
        assert.ok(elements.has(id), "missing page element: " + id);
        return elements.get(id);
    };
    let status = { owner: false };
    let poll;
    const context = vm.createContext({
        URLSearchParams,
        location: { search: "" },
        document: {
            getElementById: get,
            querySelector: (selector) => headings.get(selector),
            querySelectorAll: () => [],
            createElement: () => ({ append() {} }),
        },
        fetch: async (url) => {
            assert.equal(url, "/setup/status");
            const response = status;
            return { json: async () => response };
        },
        setInterval: (callback) => { poll = callback; },
    });
    vm.runInContext(script, context, { filename: "/setup" });
    return {
        get,
        visibleSteps: () => stepIds.filter((id) => !get(id).hidden)
            .map((id) => [id, Number(headings.get("#" + id + " .n span").textContent)]),
        async show(playback, overrides = {}) {
            status = {
                owner: true, public: true, client_id: "client-id", signed_in: true,
                missing_scopes: [], phones: [{ name: "N8", last_seen: 0 }],
                log: [], pending: [], tls: {}, scrobble: [],
                playback: { auto: false, detail: "", login_url: "", ...playback },
                ...overrides,
            };
            await poll();
        },
    };
}

const threeSteps = [["s1", 1], ["s2", 2], ["s4", 3]];
const fourSteps = [["s1", 1], ["s2", 2], ["s3", 3], ["s4", 4]];

test("polling hides approval during automatic sign-in, offers it on failure, and renumbers after recovery", async () => {
    const ui = setupPage();
    await ui.show({ status: "needs_login", auto: true });
    assert.deepEqual(ui.visibleSteps(), threeSteps);
    assert.equal(ui.get("nextstep").hidden, true);
    assert.equal(ui.get("s2play").hidden, false);
    assert.match(ui.get("s2play").textContent, /Setting up playback/);
    assert.equal(ui.get("forget").hidden, true);

    await ui.show({ status: "needs_login" });
    assert.deepEqual(ui.visibleSteps(), fourSteps);
    assert.equal(ui.get("playback").hidden, false);
    assert.equal(ui.get("s2play").hidden, true);
    assert.equal(ui.get("nextstep").hidden, false);
    assert.match(ui.get("nextstep").textContent, /approve playback \(step 3\)/i);

    await ui.show({ status: "starting" });
    assert.deepEqual(ui.visibleSteps(), threeSteps);
    assert.equal(ui.get("s2play").hidden, false);
    assert.match(ui.get("s2play").textContent, /Connecting to Spotify/);
    assert.equal(ui.get("nextstep").hidden, true);
    assert.equal(ui.get("forget").hidden, false);

    await ui.show({ status: "ready" });
    assert.deepEqual(ui.visibleSteps(), threeSteps);
    assert.match(ui.get("s2play").textContent, /Ready/);
    assert.equal(ui.get("forget").hidden, false);
    assert.match(sectionMarkup("s2"), /\bid="forget"/);
    assert.equal(ui.get("nextstep").hidden, false);
    assert.match(ui.get("nextstep").textContent, /All set/);

    await ui.show({ status: "ready" }, { phones: [] });
    assert.equal(ui.get("nextstep").hidden, true);
});

test("manual login is visible with its link and paste field, without another approval prompt", async () => {
    const ui = setupPage();
    const login_url = "https://accounts.example.test/approve";
    await ui.show({ status: "logging_in", login_url });
    assert.deepEqual(ui.visibleSteps(), fourSteps);
    assert.equal(ui.get("playlink").hidden, false);
    assert.equal(ui.get("playlink").href, login_url);
    assert.equal(ui.get("pastebox").hidden, false);
    assert.equal(ui.get("playback").hidden, true);
    assert.equal(ui.get("nextstep").hidden, true);

    await ui.show({ status: "logging_in", login_url, auto: true });
    assert.deepEqual(ui.visibleSteps(), threeSteps);
    assert.match(ui.get("s2play").textContent, /Setting up playback/);
});

test("error and missing player expose fallback status with the appropriate approval action", async () => {
    const ui = setupPage();
    await ui.show({ status: "error", detail: "The player could not connect." });
    assert.deepEqual(ui.visibleSteps(), fourSteps);
    assert.match(ui.get("s3status").textContent, /The player could not connect/);
    assert.equal(ui.get("playback").hidden, false);

    await ui.show({ status: "missing" });
    assert.deepEqual(ui.visibleSteps(), fourSteps);
    assert.match(ui.get("s3status").textContent, /not installed/);
    assert.equal(ui.get("playback").hidden, true);
});

test("signed-out users get sign-in guidance without a playback approval step", async () => {
    const ui = setupPage();
    await ui.show({ status: "error" }, { signed_in: false, client_id: "", phones: [] });
    assert.deepEqual(ui.visibleSteps(), threeSteps);
    assert.equal(ui.get("s2play").hidden, true);
    assert.match(ui.get("nextstep").textContent, /register Symspot.*step 1/i);

    await ui.show({ status: "error" }, { signed_in: false, phones: [] });
    assert.match(ui.get("nextstep").textContent, /sign in with Spotify.*step 2/i);
    assert.doesNotMatch(ui.get("nextstep").textContent, /last thing/);

    await ui.show({ status: "error" }, { signed_in: false });
    assert.match(ui.get("nextstep").textContent, /last thing/);
});

test("scrobbling shows a form, then who is connected, then that it has to be connected again", async () => {
    const ui = setupPage();
    const row = (name, more) => ({ name, user: "", rejected: false, approving: false, waiting: 0, ...more });
    const show = (lb, lf) => ui.show({ status: "ready" }, { scrobble: [row("listenbrainz", lb), row("lastfm", lf)] });
    await show({}, {});
    assert.deepEqual(["lbform", "lboff", "lfform", "lfwait", "lfoff"].map((id) => ui.get(id).hidden),
        [false, true, false, true, true]);

    await show({ user: "alice", waiting: 2 }, { approving: true });
    assert.deepEqual(["lbform", "lboff", "lfform", "lfwait", "lfoff"].map((id) => ui.get(id).hidden),
        [true, false, true, false, false]);
    assert.match(ui.get("lbstate").textContent, /Connected as alice\. 2 waiting/);

    await show({ user: "alice", rejected: true }, { user: "bob" });
    assert.equal(ui.get("lbform").hidden, false);
    assert.match(ui.get("lbstate").textContent, /Connect again/);
    assert.equal(ui.get("lfform").hidden, true);
    assert.equal(ui.get("lfstate").textContent, "Connected as bob.");
});

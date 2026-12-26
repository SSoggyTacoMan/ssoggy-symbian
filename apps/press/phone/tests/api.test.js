"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { load, plain } = require("./load.js");

const S = load("strings.js");

// A stand-in for XMLHttpRequest and for the one-shot timers of Client.qml.
function setup() {
    const sent = [], timers = [];
    function XHR() { this.headers = {}; this.readyState = 0; sent.push(this); }
    XHR.prototype.open = function (method, url) { this.method = method; this.url = url; };
    XHR.prototype.setRequestHeader = function (k, v) { this.headers[k] = v; };
    XHR.prototype.send = function (body) { this.body = body; };
    XHR.prototype.abort = function () { this.aborted = true; this.answer(0, ""); };      // Qt calls back on abort too
    XHR.prototype.answer = function (status, text, state) { this.readyState = state || 4; this.status = status; this.responseText = text; this.onreadystatechange(); };
    const later = (ms, fn) => {
        const t = { ms, fn, live: true, cancel() { t.live = false; } };
        timers.push(t);
        return t;
    };
    const Api = load("api.js", { XMLHttpRequest: XHR });
    const go = (extra) => {
        const got = [];
        const handle = Api.send(Object.assign({ base: "http://r:8790", token: "geheim", method: "GET", path: "/session", later, texts: S }, extra), (r) => got.push(r));
        return { got, handle, xhr: sent[sent.length - 1], timer: timers[timers.length - 1] };
    };
    return { Api, go };
}

test("a request carries the token in a header, never in the address", () => {
    const { go } = setup();
    const { xhr, got, timer } = go({ method: "POST", path: "/entries/read", body: { ids: [1] } });
    assert.equal(xhr.url, "http://r:8790/api/v1/entries/read");
    assert.equal(xhr.headers.Authorization, "Bearer geheim");
    assert.equal(xhr.body, '{"ids":[1]}');
    assert.equal(timer.ms, 15000);
    xhr.answer(200, '{"ok":true}');
    assert.equal(got.length, 1);
    assert.ok(got[0].ok);
    assert.deepEqual(plain(got[0].data), { ok: true });
    assert.equal(timer.live, false);
});

test("no token, no header", () => {
    const { xhr } = setup().go({ token: "" });
    assert.ok(!("Authorization" in xhr.headers));
});

test("a request that hangs is cut off and reported once", () => {
    const { xhr, got, timer } = setup().go({});
    timer.fn();
    assert.ok(xhr.aborted);
    assert.equal(got.length, 1);
    assert.deepEqual([got[0].ok, got[0].status, got[0].code, got[0].message], [false, 0, "offline", S.errOffline]);
    xhr.answer(200, "{}");
    assert.equal(got.length, 1);
});

// What Qt 4.8 does (tools/qt4run shows it): the answer to an error is only there while it comes in.
test("an error answer survives Qt 4 losing it at the end", () => {
    const text = '{"error":{"code":"not_a_feed","message":"Geen feed."}}';
    for (const [status, last] of [[400, 0], [403, 403], [404, 404], [429, 429]]) {
        const { xhr, got } = setup().go({});
        xhr.answer(status, "", 2);
        xhr.answer(status, text, 3);
        xhr.answer(status, "", 3);
        xhr.answer(last, "", 4);
        assert.equal(got.length, 1);
        assert.deepEqual([got[0].status, got[0].code, got[0].message], [status, "not_a_feed", "Geen feed."], String(status));
    }
});

test("an answer that breaks off is still no connection", () => {
    const { xhr, got } = setup().go({});
    xhr.answer(200, '{"entr', 3);
    xhr.answer(0, "", 4);
    assert.deepEqual([got[0].status, got[0].code], [0, "offline"]);
});

test("aborting is silent", () => {
    const { xhr, got, handle, timer } = setup().go({});
    handle.abort();
    assert.ok(xhr.aborted);
    assert.equal(timer.live, false);
    assert.equal(got.length, 0);
    handle.abort();
});

test("every failure has a Dutch message", () => {
    const { Api } = setup();
    const r = (status, text) => plain(Api.result(status, text, S));
    assert.deepEqual([r(403, '{"error":{"code":"code_invalid","message":"Deze code klopt niet."}}')].map((x) => [x.ok, x.code, x.message]), [[false, "code_invalid", "Deze code klopt niet."]]);
    assert.equal(r(502, "<html>").message, "De relay gaf een fout (502).");
    assert.equal(r(200, "<html>").code, "bad_answer");
    assert.equal(r(0, "").message, S.errOffline);
    assert.ok(r(204, "").ok);
});

test("query leaves out what is empty and encodes the rest", () => {
    const { Api } = setup();
    assert.equal(Api.query({ view: "feed", feed: 3, cursor: "", x: null, q: "a&b é" }), "?view=feed&feed=3&q=a%26b%20%C3%A9");
    assert.equal(Api.query({}), "");
    assert.equal(Api.query({ since: 0 }), "?since=0");
});

test("the long-poll outlives the relay's 25 seconds", () => {
    const { Api } = setup();
    assert.ok(Api.TIMEOUT_POLL > 25000 && Api.TIMEOUT_POLL < 40000);
});

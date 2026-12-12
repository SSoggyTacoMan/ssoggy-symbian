// Source guard for the .pragma library js files: they share one scope, so a redefined
// top-level function or var silently replaces the earlier binding. The phone would only
// show it as a wrong behaviour somewhere unrelated.
//   node --test 'phone/tests/*.test.mjs'
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";

const jsDir = new URL("../qml/js/", import.meta.url);

test("no duplicate top-level names in the .pragma library js files", () => {
    for (const name of readdirSync(jsDir).filter((f) => f.endsWith(".js")).sort()) {
        const src = readFileSync(new URL(name, jsDir), "utf8");
        const names = [...src.matchAll(/^(?:function|var)\s+([A-Za-z_$][\w$]*)/gm)].map((m) => m[1]);
        const seen = new Set();
        const dupes = new Set();
        for (const n of names) {
            if (seen.has(n)) dupes.add(n);
            seen.add(n);
        }
        assert.deepEqual([...dupes], [], name + ": duplicate top-level name(s) " + [...dupes].join(", "));
    }
});

// Qt Quick's default textFormat is AutoText: rich text auto-detects on remote input.
const REMOTE_TEXT = /\btext:\s*[^\n]*\b(author|replyAuthor|replyText|channelName|workspaceName|userName)\b/;

test("Text showing remote roles is Text.PlainText, never AutoText", async () => {
    const { readdirSync, readFileSync } = await import("node:fs");
    for (const name of readdirSync(new URL("../qml/", import.meta.url)).filter((f) => f.endsWith(".qml")).sort()) {
        const src = readFileSync(new URL(name, new URL("../qml/", import.meta.url)), "utf8");
        for (const m of src.matchAll(/\b(?:ListItemText|Text|Label|Button)\s*\{/g)) {
            let depth = 1, i = m.index + m[0].length;
            while (i < src.length && depth) {
                if (src[i] === "{") depth++;
                else if (src[i] === "}") depth--;
                i++;
            }
            const block = src.slice(m.index + m[0].length, i);
            if (/textFormat|StyledText|RichText/.test(block)) continue;
            const t = block.match(/\btext:\s*([^\n]+)/);
            if (t && REMOTE_TEXT.test(t[0])) assert.fail(name + ": remote text without PlainText: " + t[1].trim());
        }
    }
});

// Protocol parity: every route the relay serves must be answered by direct.js too —
// except the allowlist below, which is the relay-hosted pairing flow and the relay-mode
// session handshake: in direct mode the phone's own native pair server serves the code
// page and sign-in goes straight to Slack, so those routes are relay-mode only.
const PARITY_ALLOWLIST = new Set([
    "GET /", "GET /auth", "GET /auth/{code}", "GET /auth/{code}/sso", "POST /auth/{code}",
    "POST /login/confirm", "POST /session",
]);

test("every relay route is answered by direct.js (or on the parity allowlist)", () => {
    const api = readFileSync(new URL("../../relay/slackrelay/api.py", import.meta.url), "utf8");
    const direct = readFileSync(new URL("../qml/js/direct.js", import.meta.url), "utf8");
    const routes = [...api.matchAll(/add_(get|post)\("([^"]+)"/g)]
        .map((m) => (m[1] === "get" ? "GET " : "POST ") + m[2]);
    const handled = new Set([
        ...[...direct.matchAll(/case "(\/[^"]*)"/g)].map((m) => m[1]),
        ...[...direct.matchAll(/p\.path === "(\/[^"]*)"/g)].map((m) => m[1]),
    ]);
    const covers = (rp) => {
        const pat = new RegExp("^" + rp.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/\\\{[^}]+\\\}/g, "[^/]+") + "$");
        for (const h of handled) if (pat.test(h)) return true;
        return false;
    };
    const missing = routes.filter((r) => !PARITY_ALLOWLIST.has(r) && !covers(r.slice(r.indexOf(" ") + 1))).sort();
    assert.deepEqual(missing, [], "relay routes direct.js does not answer: " + missing.join(", "));
});

// A network Image without sourceSize decodes the full file — expensive on a 680 MHz phone.
const REMOTE_IMG = /\bsource:\s*[^\n"]*(relay|\/media\/|https?:\/\/|avatar|cover|thumb)/i;
const SIZED_IMG = /sourceSize|\?[a-z]*s=|&s=|&w=|avatarUrl\(|emojiUrl\(/;

test("remote Image elements have sourceSize", async () => {
    const { readdirSync, readFileSync } = await import("node:fs");
    for (const name of readdirSync(new URL("../qml/", import.meta.url)).filter((f) => f.endsWith(".qml")).sort()) {
        const src = readFileSync(new URL(name, new URL("../qml/", import.meta.url)), "utf8");
        const rel = name;
        for (const m of src.matchAll(/\bImage\s*\{/g)) {
            let depth = 1, i = m.index + m[0].length;
            while (i < src.length && depth) {
                if (src[i] === "{") depth++;
                else if (src[i] === "}") depth--;
                i++;
            }
            const block = src.slice(m.index + m[0].length, i);
            if (/sourceSize/.test(block)) continue;
            if (REMOTE_IMG.test(block) && !SIZED_IMG.test(block)) {
                const line = src.slice(0, m.index).split("\n").length;
                assert.fail(rel + ":" + line + ": remote Image without sourceSize");
            }
        }
    }
});

// The relay key is a bearer secret: it goes in the X-Relay-Key header on calls; only GET
// media URLs (QML Image can't send headers) may carry it as ?key=. The relay refuses
// ?key= on POSTs; this guard keeps the phone from ever building such a URL.
test("the relay key never rides in a request() path or xhr.open() URL", async () => {
    const qmlDir = new URL("../qml/", import.meta.url);
    const files = readdirSync(qmlDir).filter((f) => f.endsWith(".qml"))
        .concat(readdirSync(new URL("js/", qmlDir)).filter((f) => f.endsWith(".js")).map((f) => "js/" + f));
    for (const rel of files) {
        const src = readFileSync(new URL(rel, qmlDir), "utf8");
        for (const m of src.matchAll(/request\(\s*"[A-Z]+"[^\n]*[?&]key=/g))
            assert.fail(rel + ": request() path carries the key in the query: " + m[0].trim());
        for (const m of src.matchAll(/xhr\.open\([^\n]*[?&]key=/g))
            assert.fail(rel + ": xhr.open() URL carries the key in the query: " + m[0].trim());
    }
});

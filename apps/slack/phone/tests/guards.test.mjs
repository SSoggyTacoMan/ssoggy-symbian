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
        for (const m of src.matchAll(/\bText\s*\{/g)) {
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

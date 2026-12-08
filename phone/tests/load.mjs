// Loads a QML `.pragma library` JS file into a fresh context, the way Qt does: one shared
// scope, top-level functions and vars as its members. ES3 only, as on the phone.
import { readFileSync } from "node:fs";
import { createContext, runInContext } from "node:vm";

export function load(rel) {
    const path = new URL("../qml/js/" + rel, import.meta.url);
    const src = readFileSync(path, "utf8").replace(/^\.pragma library\s*$/m, "");
    const ctx = createContext({});
    runInContext(src, ctx, { filename: rel });
    return ctx;
}

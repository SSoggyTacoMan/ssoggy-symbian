// Runs the phone's QML JavaScript files in node, the way QML does: each file is its own scope.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const PHONE = path.resolve(__dirname, "..");

exports.PHONE = PHONE;
exports.read = (rel) => fs.readFileSync(path.join(PHONE, rel), "utf8");
exports.load = (name, globals) => {
    const ctx = vm.createContext(Object.assign({}, globals));
    vm.runInContext(exports.read("qml/js/" + name).replace(/^\.pragma library/m, ""), ctx, { filename: name });
    return ctx;
};
// Objects made inside the vm have other prototypes: copy them before deepEqual.
exports.plain = (v) => JSON.parse(JSON.stringify(v));

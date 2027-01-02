.pragma library
// D9: a small catalogue of connection/request failures: one sentence and one action
// per case, instead of generic errors. Loaded by Client.qml and tested by
// phone/tests (node). No tokens, no message text — only codes and our own wording.

// status: HTTP status or 0 (network/cert); code: relay error code or "".
// Returns { text, action } — action is one of "", "retry", "settings", "signin", "trust".
function describe(status, code) {
    code = String(code || "");
    if (code === "signed_out" || status === 401 || status === 403)
        return { text: "Sign-in needed: the session ended or the key was rejected.", action: "signin" };
    if (code === "bad_key" || code === "unauthorized")
        return { text: "The relay rejected its key.", action: "settings" };
    if (code === "cert_changed" || code === "cert_untrusted")
        return { text: "The relay's certificate changed or isn't trusted.", action: "trust" };
    if (code === "no_tls" || code === "tls_unsupported")
        return { text: "This phone has no working TLS. Direct mode needs the Qt TLS patch (Reborn CFW).", action: "settings" };
    if (code === "rate_limited")
        return { text: "Too many requests. Wait a moment, then try again.", action: "retry" };
    if (code === "discord_error" || (status >= 500 && status < 600))
        return { text: "Discord returned an error (" + status + ").", action: "retry" };
    if (code === "no_space" || status === 413)
        return { text: "Not enough space on the phone.", action: "" };
    if (status === 0)
        return { text: "Can't reach the relay. Check the connection or the relay address.", action: "settings" };
    if (status >= 400 && status < 500)
        return { text: "The relay refused the request (" + status + (code ? ", " + code : "") + ").", action: "retry" };
    return { text: "Connection problem (" + status + (code ? ", " + code : "") + ").", action: "retry" };
}

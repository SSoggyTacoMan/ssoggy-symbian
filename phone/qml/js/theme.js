.pragma library
// What is NOT the platform's: Slack meanings and layout numbers.
//
// Native-looking parts (menus, dialogs, toolbar, list press feedback) come from Qt Quick
// Components; everything Slack-specific is drawn with these values. platformStyle is a
// QML context property; this .pragma library can't see it.

// Surfaces: true black (the N8's AMOLED switches those pixels off), Slack dark greys above it.
// The relay bakes bg into round avatar corners (relay/slackrelay/media.py BG).
var bg         = "#000000";
var raised     = "#101214";   // cards, quote cards, thread root
var container  = "#1A1D21";   // headers, composer field, search pill
var elevated   = "#232529";   // chips, skeleton base
var pressed    = "#262626";   // press feedback on custom rows
var line       = "#26282B";   // hairlines
var lineStrong = "#323538";   // chip borders, field borders
var skeleton   = "#1E2023";

// Text
var text       = "#D1D2D3";
var textBright = "#F8F8F8";
var text2      = "#9A9C9E";   // secondary
var text3      = "#75777A";   // tertiary: times, hints

// Slack meanings, used sparingly on black.
var aubergine  = "#3F0E40";   // header strip
var aubergineHi = "#8B3A8D";  // selected tab mark, readable on black
var blue       = "#1D9BD1";   // links, "new messages" pill, your reaction chips
var blueTint   = "#0F2A38";   // your reaction chip fill (blue at ~15% on black)
var red        = "#E01E5A";   // mention badge, errors, "new" divider
var green      = "#2BAC76";   // presence active, send button
var greenDeep  = "#007A5A";
var amber      = "#ECB22E";   // mentions band
var bgMention  = "#1D1A0F";   // a message that mentions you
var unreadTint = "#0A1820";   // an unread Activity row
var link       = "#1D9BD1";

// nHD (360x640) sizes. Touch targets never below 48 px.
var fontLarge  = 22;
var fontNormal = 20;
var fontSmall  = 17;
var fontTiny   = 15;
var touch      = 56;
var pad        = 12;
var avatar     = 36;          // messages
var avatarList = 40;          // DM rows
var rowH       = 48;          // sidebar rows

// Letter-avatar palette and hash: the same as the relay's render.avatar_color, so a person's
// fallback disc has the colour of the avatar the relay draws for them (no flash of a new colour).
var palette = ["#1264a3", "#007a5a", "#e8912d", "#4a154b", "#167d8e",
               "#c05b8c", "#608813", "#de8969", "#921d21", "#112377"];
function colorFor(id) {
    var s = String(id || "") || "?", h = 0;
    for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) % 2147483648;
    return palette[h % palette.length];
}
function initials(name) {
    var parts = String(name || "?").replace(/[^A-Za-z0-9 ]/g, " ").split(" ");
    var out = "";
    for (var i = 0; i < parts.length && out.length < 2; i++) if (parts[i] !== "") out += parts[i].charAt(0);
    return (out || "?").toUpperCase();
}

function presenceLabel(p) { return p === "away" ? "Away" : "Active"; }

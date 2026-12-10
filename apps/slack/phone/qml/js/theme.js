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
var elevated   = "#2A2D31";   // chips, skeleton base (#232529 barely showed on black)
var pressed    = "#262626";   // press feedback on custom rows
var line       = "#2F3235";   // hairlines
var lineStrong = "#44484C";   // chip borders, field borders
var skeleton   = "#1E2023";

// Text
var text       = "#D1D2D3";
var textBright = "#F8F8F8";
var text2      = "#ABADB0";   // secondary: 9:1 on black (render.py EMOJI_COLOR, QUOTE_COLOR)
var text3      = "#8E9093";   // tertiary: times, hints; 6.5:1 on black, 5:1 on raised (render.py DIM_COLOR)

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
var focusLine  = "#5E6064";   // a field's border while typing
var unreadLine = "#2A4A5C";   // an unread thread card's border
var okText     = "#7BD3B0";   // "it worked" / "it failed" text and their boxes
var okBox      = "#0B2A1F";
var badText    = "#F2A1BA";
var badBox     = "#2A0F17";
var badLine    = "#7A1E3A";

// ---- light theme (Belle's light themes) --------------------------------------------
// apply("light") swaps the values above for Slack's light ones. It runs before any page is
// made (main.qml), so every binding that reads T.* picks the right set; a later change
// rebuilds the pages (main.qml setTheme). Black stays the default dark look.
var isLight = false;
var DARK = {}, LIGHT = {
    bg: "#FFFFFF", raised: "#F8F8F8", container: "#F4F4F4", elevated: "#EBEBEB", pressed: "#E3E3E3",
    line: "#E8E8E8", lineStrong: "#D2D2D2", skeleton: "#EEEEEE",
    text: "#1D1C1D", textBright: "#000000", text2: "#616061", text3: "#868686",
    aubergine: "#3F0E40", aubergineHi: "#611F69", blue: "#1264A3", blueTint: "#E3F1F9",
    red: "#E01E5A", green: "#007A5A", greenDeep: "#00664B", amber: "#ECB22E",
    bgMention: "#FEF7E1", unreadTint: "#EEF6FB", link: "#1264A3",
    focusLine: "#868686", unreadLine: "#A9CFE4",
    okText: "#007A5A", okBox: "#E8F5EF", badText: "#C4144A", badBox: "#FCE8EE", badLine: "#F0A3BA"
};
var KEYS = ["bg", "raised", "container", "elevated", "pressed", "line", "lineStrong", "skeleton",
            "text", "textBright", "text2", "text3", "aubergine", "aubergineHi", "blue", "blueTint",
            "red", "green", "greenDeep", "amber", "bgMention", "unreadTint", "link", "focusLine", "unreadLine",
            "okText", "okBox", "badText", "badBox", "badLine"];
function current() {
    return { bg: bg, raised: raised, container: container, elevated: elevated, pressed: pressed,
             line: line, lineStrong: lineStrong, skeleton: skeleton, text: text, textBright: textBright,
             text2: text2, text3: text3, aubergine: aubergine, aubergineHi: aubergineHi, blue: blue,
             blueTint: blueTint, red: red, green: green, greenDeep: greenDeep, amber: amber,
             bgMention: bgMention, unreadTint: unreadTint, link: link, focusLine: focusLine,
             unreadLine: unreadLine, okText: okText, okBox: okBox, badText: badText, badBox: badBox,
             badLine: badLine };
}
function setAll(v) {
    bg = v.bg; raised = v.raised; container = v.container; elevated = v.elevated; pressed = v.pressed;
    line = v.line; lineStrong = v.lineStrong; skeleton = v.skeleton; text = v.text; textBright = v.textBright;
    text2 = v.text2; text3 = v.text3; aubergine = v.aubergine; aubergineHi = v.aubergineHi; blue = v.blue;
    blueTint = v.blueTint; red = v.red; green = v.green; greenDeep = v.greenDeep; amber = v.amber;
    bgMention = v.bgMention; unreadTint = v.unreadTint; link = v.link; focusLine = v.focusLine;
    unreadLine = v.unreadLine; okText = v.okText; okBox = v.okBox; badText = v.badText;
    badBox = v.badBox; badLine = v.badLine;
}
// "dark" | "light". Returns whether the light set is now in use.
function apply(mode) {
    if (!DARK.bg) DARK = current();
    isLight = mode === "light";
    setAll(isLight ? LIGHT : DARK);
    return isLight;
}
// "Follow phone": a theme whose normal text is dark is a light theme. color is a QML colour
// as a string ("#rrggbb" or "#aarrggbb") from platformStyle.colorNormalLight.
function isLightText(color) {
    var c = String(color || "");
    if (c.length === 9) c = "#" + c.substring(3);
    if (c.length !== 7 || c.charAt(0) !== "#") return false;
    var r = parseInt(c.substring(1, 3), 16), g = parseInt(c.substring(3, 5), 16), b = parseInt(c.substring(5, 7), 16);
    return (0.299 * r + 0.587 * g + 0.114 * b) < 128;
}
// Message html comes from the relay (render.py) with colours picked for black. The light
// theme swaps the greys and pinks that would fade on white for its own.
// Only the generated <font color="…"> attributes change: a message that says "#abadb0" keeps its text.
var HTML_LIGHT = [[/(<font color=")#abadb0"/g, "$1#616061\""], [/(<font color=")#8e9093"/g, "$1#868686\""],
                  [/(<font color=")#f2658b"/g, "$1#c4144a\""], [/(<font color=")#1d9bd1"/g, "$1#1264a3\""]];
function html(s) {
    if (!isLight || !s) return s;
    for (var i = 0; i < HTML_LIGHT.length; i++) s = s.replace(HTML_LIGHT[i][0], HTML_LIGHT[i][1]);
    return s;
}
// A white glyph that sits on a theme surface has a dark-ink twin ("-lt") for the light theme.
// Glyphs on fixed colours (the aubergine header, green buttons, badges) keep plain names.
var INKED = { "hash-on": 1, "lock-on": 1, "thread-on": 1, "at": 1, "moon": 1, "bell": 1, "bell-off": 1,
              "link-on": 1, "search-on": 1,
              // the open tab's glyph, on Belle's inverted (light) toolbar
              "presence-active": 1, "presence-away": 1,   // the ring around the dot is the page colour
              "tab-home-on": 1, "tab-dms-on": 1, "tab-activity-on": 1, "tab-you-on": 1 };
function icon(name) {
    return "images/" + name + (isLight && INKED[name] ? "-lt" : "") + ".png";
}
// Avatars come from the relay round on black; on a light surface a mask of the row's colour
// hides the corners. "" means the page background.
function cornerMask(corners) {
    if (!isLight) return corners !== "" ? "images/mask-" + corners + ".png" : "";
    return "images/mask-lt-" + (corners !== "" ? corners : "bg") + ".png";
}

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

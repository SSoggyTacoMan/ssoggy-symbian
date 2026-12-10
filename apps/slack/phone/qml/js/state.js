// Mutable client state. Deliberately NOT `.pragma library` and imported only by
// Client.qml: QML 1 `property variant` holds *copies* of JS objects, so maps
// that must be mutated in place live here instead.

var guilds = [];          // [{id, name, icon, channels: [...]}] from /bootstrap
var channels = {};        // channelId -> {id, name, guild, kind, topic, muted, section, preview, previewTs, …}
var unread = {};          // channelId -> {unread, mentions, has_unread}
var order = {};           // guildId -> [channelId, ...]
var sections = [];        // Slack's sidebar sections [{id, title, hidden, channels: [ids]}]
var collapsed = {};       // sectionId -> true (persisted)
var homeIndex = {};       // channel id -> its rows in homeModel (Unreads can list it twice)
var homeOrder = [];       // channel ids in Home tab order (swipe / ‹ › between conversations)
var userNames = {};       // userId -> display name (DMs, @ suggestions, thread avatars)
var cache = {};           // channelId -> [message json, ...] newest last (recent channels only)
var cacheOrder = [];      // LRU of channel ids in `cache`
var typing = {};          // user name -> ms timestamp of last typing event
var outbox = [];          // [{nonce, channel, content, threadTs, broadcast, photo, ts, state, sendNote}]
var drafts = {};          // channelId (or channelId/threadTs) -> composer text
var pollXhr = null;       // in-flight long-poll XHR (a variant property would hold a useless copy)
var lastTypingSent = 0;   // ms; never in a QML `real` (32-bit float on Symbian ARM)

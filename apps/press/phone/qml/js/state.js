// Client.qml's own variables that QML properties can't hold (QML 1 copies arrays into properties).
// Not a .pragma library, and only imported by Client.qml.

var lists = { unread: [], today: [], starred: [], feed: [], search: [] };   // entries as the relay sent them
var queue = [];           // see js/util.js queueAdd
var lastEvent = 0;
var poll = null;          // the running long-poll
var pollWait = null;      // the pause before the next one
var failures = 0;         // long-polls that failed in a row
var flushing = false;
var prefetch = [];        // entry ids still to be put on the phone
var prefetching = false;
var autoUntil = 0;        // until then new articles go into the list by themselves
var rejoinedAt = 0;       // when a rejected account was last replaced by itself
var presetIds = [];
var presetUntil = 0;
var loads = { unread: 0, today: 0, starred: 0, feed: 0, search: 0 };        // number of the newest request per list

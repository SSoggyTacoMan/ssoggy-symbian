// The long-poll that is out there: a function that calls it off, or null. Not a QML property, because Qt 4 can't
// keep a JavaScript function in one.
.pragma library

var cancel = null;

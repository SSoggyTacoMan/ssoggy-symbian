// The public relay the app uses when nothing else is set. relay: "" turns it off (the tests do that).
.pragma library

var relay = "https://sympress.ssoggy.com:9443";
// Podcasts go to the phone's media player, which can't use the pinned certificate: their signed
// addresses are fetched over plain HTTP from the same relay.
var audio = "http://sympress.ssoggy.com";

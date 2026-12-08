.pragma library
// Common Slack emoji shortcodes, for the reaction picker grid and ":" autocomplete. The
// relay draws each one (GET /emoji); Symbian fonts have no emoji.
var COMMON = [
    "+1", "-1", "joy", "heart", "eyes", "fire", "pray", "raised_hands",
    "white_check_mark", "tada", "clap", "100", "thinking_face", "smile", "sweat_smile", "rofl",
    "wink", "blush", "heart_eyes", "sob", "scream", "sunglasses", "muscle", "ok_hand",
    "wave", "rocket", "star", "sparkles", "bulb", "warning", "x", "question",
    "coffee", "beers", "pizza", "birthday", "rainbow", "sunny", "zap", "skull",
    "grinning", "laughing", "slightly_smiling_face", "upside_down_face", "relieved", "grimacing",
    "neutral_face", "expressionless", "unamused", "face_with_rolling_eyes", "confused", "worried",
    "cry", "angry", "rage", "exploding_head", "partying_face", "nerd_face", "shushing_face",
    "see_no_evil", "hugging_face", "salute", "point_up", "point_down", "point_left", "point_right",
    "v", "crossed_fingers", "handshake", "writing_hand", "eyes", "brain", "heavy_check_mark",
    "heavy_plus_sign", "no_entry", "rotating_light", "hourglass", "calendar", "memo", "pushpin",
    "link", "lock", "key", "hammer_and_wrench", "bug", "gear", "computer", "iphone", "battery",
    "camera", "tv", "headphones", "musical_note", "trophy", "medal", "gift", "balloon",
    "cake", "beer", "wine_glass", "tea", "doughnut", "hamburger", "taco", "apple", "seedling",
    "evergreen_tree", "snowflake", "cloud", "umbrella", "moon", "earth_africa", "airplane", "car",
    "house", "dog", "cat", "unicorn_face", "sloth", "turtle", "penguin", "snake", "100", "boom"
];

// Shortcodes starting with `q` first, then ones containing it; `top` (most used) breaks ties.
function match(q, top, max) {
    q = String(q || "").toLowerCase();
    var seen = {}, starts = [], has = [];
    var all = (top || []).concat(COMMON);
    for (var i = 0; i < all.length; i++) {
        var n = all[i];
        if (seen[n]) continue;
        seen[n] = true;
        var at = n.indexOf(q);
        if (at === 0) starts.push(n);
        else if (at > 0) has.push(n);
    }
    return starts.concat(has).slice(0, max || 40);
}

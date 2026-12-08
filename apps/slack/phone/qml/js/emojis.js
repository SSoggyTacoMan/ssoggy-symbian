.pragma library
// Common Slack emoji shortcodes, for the reaction picker grid and ":" autocomplete.
// Symbian fonts have no emoji: every name here ships as a picture inside the app
// (phone/tools/gen_emoji_pics.py; rerun it after changing these lists).
var COMMON = [
    "+1", "-1", "joy", "heart", "eyes", "fire", "pray", "raised_hands",
    "white_check_mark", "tada", "clap", "100", "thinking_face", "smile", "sweat_smile", "rofl",
    "wink", "blush", "heart_eyes", "sob", "scream", "sunglasses", "muscle", "ok_hand",
    "wave", "rocket", "star", "sparkles", "bulb", "warning", "x", "question",
    "coffee", "beers", "pizza", "birthday", "rainbow", "sunny", "zap", "skull",
    "grinning", "laughing", "slightly_smiling_face", "upside_down_face", "relieved", "grimacing",
    "neutral_face", "expressionless", "unamused", "face_with_rolling_eyes", "confused", "worried",
    "cry", "angry", "rage", "exploding_head", "partying_face", "nerd_face", "shushing_face",
    "see_no_evil", "hugging_face", "point_up", "point_down", "point_left", "point_right",
    "v", "crossed_fingers", "handshake", "writing_hand", "brain", "heavy_check_mark",
    "heavy_plus_sign", "no_entry", "rotating_light", "hourglass", "calendar", "memo", "pushpin",
    "link", "lock", "key", "hammer_and_wrench", "bug", "gear", "computer", "iphone", "battery",
    "camera", "tv", "headphones", "musical_note", "trophy", "gift", "balloon",
    "cake", "beer", "wine_glass", "tea", "doughnut", "hamburger", "taco", "apple", "seedling",
    "evergreen_tree", "snowflake", "cloud", "umbrella", "moon", "earth_africa", "airplane", "car",
    "house", "dog", "cat", "unicorn_face", "sloth", "turtle", "penguin", "snake", "boom"
];

// The picker's categories, Slack's order. Every name here is one the relay can draw
// (checked against render.emoji_char when the list was made).
var CATEGORIES = [
    { key: "smileys", label: "Smileys", icon: "grinning",
      names: ["grinning", "smiley", "smile", "grin", "laughing", "sweat_smile", "rofl", "joy", "slightly_smiling_face", "upside_down_face", "wink", "blush", "innocent", "heart_eyes", "star-struck", "kissing_heart", "yum", "stuck_out_tongue_winking_eye", "zany_face", "hugging_face", "thinking_face", "shushing_face", "neutral_face", "expressionless", "no_mouth", "smirk", "unamused", "face_with_rolling_eyes", "grimacing", "relieved", "pensive", "sleepy", "sleeping", "mask", "face_with_thermometer", "exploding_head", "partying_face", "sunglasses", "nerd_face", "confused", "worried", "slightly_frowning_face", "open_mouth", "astonished", "flushed", "pleading_face", "cry", "sob", "scream", "disappointed", "sweat", "yawning_face", "angry", "rage", "skull"] },
    { key: "people", label: "People", icon: "wave",
      names: ["wave", "raised_back_of_hand", "hand", "ok_hand", "pinching_hand", "v", "crossed_fingers", "love_you_gesture", "call_me_hand", "point_left", "point_right", "point_up_2", "point_down", "point_up", "+1", "-1", "fist", "facepunch", "clap", "raised_hands", "open_hands", "palms_up_together", "handshake", "pray", "writing_hand", "nail_care", "selfie", "muscle", "brain", "eyes", "eye", "tongue", "lips", "baby", "boy", "girl", "man", "woman", "older_man", "older_woman", "cop", "construction_worker", "dancer", "man_dancing", "walking", "runner"] },
    { key: "nature", label: "Nature", icon: "seedling",
      names: ["dog", "cat", "mouse", "hamster", "rabbit", "fox_face", "bear", "panda_face", "koala", "tiger", "lion_face", "cow", "pig", "frog", "monkey_face", "see_no_evil", "chicken", "penguin", "bird", "eagle", "duck", "owl", "bat", "wolf", "horse", "unicorn_face", "bee", "bug", "butterfly", "snail", "turtle", "snake", "octopus", "whale", "dolphin", "fish", "shark", "sloth", "hedgehog", "cactus", "evergreen_tree", "deciduous_tree", "palm_tree", "seedling", "herb", "shamrock", "four_leaf_clover", "maple_leaf", "fallen_leaf", "mushroom", "rose", "sunflower", "tulip", "cherry_blossom", "sunny", "partly_sunny", "cloud", "zap", "snowflake", "fire", "droplet", "ocean", "rainbow"] },
    { key: "food", label: "Food", icon: "pizza",
      names: ["apple", "green_apple", "pear", "tangerine", "lemon", "banana", "watermelon", "grapes", "strawberry", "blueberries", "cherries", "peach", "mango", "pineapple", "coconut", "tomato", "avocado", "eggplant", "carrot", "corn", "hot_pepper", "broccoli", "bread", "croissant", "bagel", "pancakes", "cheese_wedge", "egg", "bacon", "hamburger", "fries", "pizza", "hotdog", "sandwich", "taco", "burrito", "sushi", "ramen", "spaghetti", "curry", "popcorn", "doughnut", "cookie", "birthday", "cake", "cupcake", "chocolate_bar", "candy", "ice_cream", "coffee", "tea", "beer", "beers", "wine_glass", "cocktail", "tropical_drink", "champagne"] },
    { key: "activity", label: "Activity", icon: "soccer",
      names: ["soccer", "basketball", "football", "baseball", "tennis", "volleyball", "rugby_football", "8ball", "ping_pong", "badminton_racquet_and_shuttlecock", "ice_hockey_stick_and_puck", "golf", "bow_and_arrow", "fishing_pole_and_fish", "boxing_glove", "martial_arts_uniform", "skateboard", "ski", "snowboarder", "surfer", "swimmer", "weight_lifter", "bicyclist", "trophy", "sports_medal", "tada", "confetti_ball", "balloon", "gift", "ribbon", "ticket", "admission_tickets", "performing_arts", "art", "video_game", "joystick", "game_die", "jigsaw", "chess_pawn", "dart", "bowling", "musical_note", "notes", "microphone", "headphones", "guitar", "musical_keyboard", "clapper"] },
    { key: "travel", label: "Travel", icon: "airplane",
      names: ["car", "taxi", "blue_car", "bus", "trolleybus", "racing_car", "police_car", "ambulance", "fire_engine", "truck", "tractor", "motor_scooter", "bike", "motorcycle", "train", "train2", "bullettrain_side", "metro", "tram", "ship", "boat", "speedboat", "sailboat", "airplane", "small_airplane", "helicopter", "rocket", "flying_saucer", "satellite", "seat", "anchor", "fuelpump", "construction", "rotating_light", "vertical_traffic_light", "world_map", "earth_africa", "earth_americas", "earth_asia", "globe_with_meridians", "mountain", "snow_capped_mountain", "volcano", "camping", "beach_with_umbrella", "desert_island", "house", "house_with_garden", "office", "hospital", "bank", "hotel", "convenience_store", "school", "church", "statue_of_liberty", "tokyo_tower", "moon", "star", "sun_with_face", "milky_way"] },
    { key: "objects", label: "Objects", icon: "bulb",
      names: ["watch", "iphone", "calling", "computer", "keyboard", "desktop_computer", "printer", "floppy_disk", "cd", "dvd", "camera", "camera_with_flash", "video_camera", "tv", "radio", "battery", "electric_plug", "bulb", "flashlight", "candle", "moneybag", "dollar", "credit_card", "gem", "wrench", "hammer", "hammer_and_wrench", "nut_and_bolt", "gear", "link", "chains", "toolbox", "magnet", "hourglass", "alarm_clock", "stopwatch", "calendar", "date", "spiral_calendar_pad", "memo", "pencil2", "pen", "paperclip", "pushpin", "scissors", "file_folder", "open_file_folder", "clipboard", "bar_chart", "chart_with_upwards_trend", "books", "book", "bookmark_tabs", "newspaper", "envelope", "email", "inbox_tray", "package", "lock", "unlock", "key", "old_key", "mag"] },
    { key: "symbols", label: "Symbols", icon: "heart",
      names: ["heart", "orange_heart", "yellow_heart", "green_heart", "blue_heart", "purple_heart", "black_heart", "white_heart", "broken_heart", "two_hearts", "sparkling_heart", "heartpulse", "100", "anger", "boom", "dizzy", "speech_balloon", "thought_balloon", "zzz", "white_check_mark", "heavy_check_mark", "ballot_box_with_check", "x", "negative_squared_cross_mark", "heavy_plus_sign", "heavy_minus_sign", "question", "grey_question", "exclamation", "grey_exclamation", "bangbang", "warning", "no_entry", "no_entry_sign", "recycle", "sparkles", "star2", "eight_spoked_asterisk", "red_circle", "large_blue_circle", "black_circle", "white_circle", "arrow_up", "arrow_down", "arrow_left", "arrow_right", "arrows_counterclockwise", "new", "free", "up", "cool", "ok", "sos", "information_source"] }
];

// Every name the picker knows: the common set, then each category's.
var ALL = (function () {
    var out = COMMON.slice(0);
    for (var i = 0; i < CATEGORIES.length; i++) out = out.concat(CATEGORIES[i].names);
    return out;
})();

// Shortcodes starting with `q` first, then ones containing it; `top` (most used) and then
// `extra` (the workspace's custom emoji) come before the standard set.
function match(q, top, max, extra) {
    q = String(q || "").toLowerCase();
    var seen = {}, starts = [], has = [];
    var all = (top || []).concat(extra || [], ALL);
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

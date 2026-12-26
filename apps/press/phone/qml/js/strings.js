// Every text the app shows, in Dutch. Nothing else in the app holds user-facing text (tested).
.pragma library

var version = "0.2.0";      // same as VERSION in Sympress.pro (tested)

// ---- tabs and page titles
var tabToday = "Vandaag";
var tabFeeds = "Feeds";
var tabStarred = "Sterren";
var tabMore = "Meer";
var search = "Zoeken";

// ---- the built-in relay
var appName = "Sympress";
var joining = "Verbinden…";
var retry = "Opnieuw proberen";
var ownRelay = "Eigen relay instellen";
var standardRelay = "Gebruik de standaard relay";
var forgetAll = "Wis mijn gegevens";
var forgetFailed = "Wissen lukt nu niet";
var forgetHereAsk = "De relay is niet bereikbaar. Alleen op deze telefoon wissen? Op de relay blijft alles staan tot hij het zelf opruimt.";
var forgetHere = "Wis hier";
var eraseFailed = "Niet alles op de telefoon kon worden gewist. Verwijder de app om alles te wissen.";
var forgetAllAsk = "Je feeds en bewaarde artikelen worden gewist, ook op de relay.";

// ---- pairing
var setupTitle = "Sympress koppelen";
var setupIntro = "Start de relay op je computer en open de pagina ervan. Daar staat de koppelcode.";
var relayAddress = "Adres van de relay";
var relayPlaceholder = "192.168.1.10:8790";
var pairCode = "Koppelcode";
var pairCodePlaceholder = "6 cijfers";
var pairButton = "Koppel";
var demoRelay = "Dit is een demo-relay";
var demoHint = "Start de relay met --demo. De code is dan 123456.";
var pairBusy = "Bezig met koppelen…";
var fillAddress = "Vul het adres van de relay in.";
var fillCode = "Vul de code van 6 cijfers in.";
var notSympress = "Op dit adres draait geen Sympress-relay.";
var paired = "Gekoppeld met ";
var deviceName = "Naam van dit toestel";
var deviceDefault = "Nokia N8";
var unpairedByRelay = "Deze telefoon is ontkoppeld. Koppel hem opnieuw.";

// ---- lists
var unreadView = "Ongelezen";
var todayView = "Vandaag";
var today = "Vandaag";
var yesterday = "Gisteren";
var allRead = "Alles gelezen";
var allReadAsk = "Alle artikelen in deze lijst als gelezen markeren?";
var allReadDone = "Alles is gelezen.";
var loading = "Laden…";
var refreshing = "Bezig met verversen…";
var updatedAt = "bijgewerkt om ";
var updatedOn = "bijgewerkt op ";
var offline = "offline";
var noUnread = "Je bent helemaal bij";
var firstFetch = "De eerste artikelen komen eraan";
var firstFetchText = "De relay haalt je feeds op. Dit duurt even.";
var noUnreadText = "Nieuwe artikelen verschijnen hier vanzelf.";
var noToday = "Vandaag nog niets";
var noEntries = "Nog geen artikelen";
var noStarred = "Nog niets bewaard";
var noStarredText = "Tik op de ster bij een artikel. Je leest het dan ook zonder verbinding.";
var noFeeds = "Nog geen feeds";
var noFeedsText = "Voeg een feed toe, of begin met de Nederlandse media.";
var offlineEmpty = "Geen verbinding met de relay";
var offlineEmptyText = "Er is op de telefoon nog niets bewaard. Staat de relay aan?";
var tryAgain = "Probeer opnieuw";
function newEntries(n) { return n === 1 ? "1 nieuw artikel" : n + " nieuwe artikelen"; }

// ---- feeds
var addFeed = "Feed toevoegen";
var addDutch = "Nederlandse media toevoegen";
var addFeedPlaceholder = "adres van de feed of site";
var add = "Voeg toe";
var addBusy = "Feed zoeken…";
var feedAdded = "Toegevoegd: ";
var feedKnown = "Deze feed had je al.";
var rename = "Andere naam";
var renamePlaceholder = "naam van de feed";
var save = "Bewaar";
var cancel = "Annuleer";
var refreshFeed = "Ververs deze feed";
var remove = "Verwijder";
var removeAsk = "Deze feed en de artikelen verwijderen? Artikelen met een ster blijven bewaard.";
var removed = "Feed verwijderd.";
var holdHint = "Houd een feed ingedrukt om hem te hernoemen of te verwijderen.";
var feedProblem = "Deze feed lukt niet";
var suggestions = "Voorstellen";
function presetText(n) { return n === 1 ? "1 feed toevoegen" : n + " feeds toevoegen"; }
function presetAdded(n) { return n + (n === 1 ? " feed" : " feeds") + " toegevoegd. De artikelen komen eraan."; }
function presetBusy(done, all) { return done + " van " + all + " opgehaald…"; }

// ---- reader
var fullArticle = "Volledig artikel";
var summaryOnly = "Samenvatting";
var reasons = {
    consent: "De site vraagt eerst om cookies.",
    paywall: "Het hele artikel is voor abonnees.",
    robots: "De site laat de relay deze pagina niet ophalen.",
    refused: "De site weigert de relay.",
    gone: "De pagina bestaat niet meer.",
    short: "Op de pagina stond geen leesbare tekst.",
    network: "De site was niet bereikbaar.",
    timeout: "De site reageerde niet.",
    http: "De site gaf een fout."
};
var pagePending = "De relay haalt het artikel nog op.";
var notSavedYet = "Dit artikel staat nog niet op de telefoon. Zodra er verbinding is, kun je het lezen.";
var truncated = "Het artikel is ingekort.";
var openInBrowser = "Open in browser";
var nextUnread = "Volgende ongelezen";
var noNextUnread = "Er is geen volgend ongelezen artikel.";
var markUnread = "Markeer als ongelezen";
var showPictures = "Toon afbeeldingen";
var hidePictures = "Verberg afbeeldingen";
var noAddress = "Dit artikel heeft geen adres.";
function readingTime(words) { return Math.max(1, Math.round(words / 200)) + " min lezen"; }

// ---- podcast
var play = "Afspelen";
var pause = "Pauze";
var playExternally = "Open in speler";
var audioFailed = "Afspelen lukt niet. Probeer de speler van de telefoon.";

// ---- search
var searchPlaceholder = "woord in titel of tekst";
var searchNothing = "Niets gevonden";
var searchOffline = "Zoeken kan alleen met verbinding.";

// ---- settings
var settingPictures = "Toon afbeeldingen";
var settingPicturesText = "In artikelen, via de relay";
var settingOnOpen = "Ververs bij openen";
var settingOnOpenText = "Haal nieuwe artikelen op als de app start";
var settingPrefetch = "Bewaar artikelen vooraf";
var settingPrefetchText = "Zet de nieuwste 20 op de telefoon, voor onderweg";
var settingLite = "Minder animatie";
var settingLiteText = "Rustiger, en sneller op deze telefoon";
var settingTextSize = "Tekstgrootte";
var settingRelay = "Relay";
var settingDevice = "Dit toestel";
var settingMeter = "Meet beeldsnelheid";
var settingMeterText = "Een teller bovenin, voor de test op de telefoon";
function meterText(fps, gap) { return fps + " fps · langste " + gap + " ms"; }
var refreshAll = "Alle feeds verversen";
var opmlHint = "Lijst importeren (OPML)";
var opmlHintText = "Open op je computer de pagina van de relay: ";
var clearCache = "Wis bewaarde artikelen";
var clearCacheText = "Alleen op deze telefoon";
var cacheCleared = "De bewaarde artikelen zijn gewist.";
var unpair = "Ontkoppel dit apparaat";
var unpairAsk = "De telefoon vergeet de relay en alle bewaarde artikelen. Op de relay blijft alles staan.";
var about = "Over Sympress";
function aboutText(v) { return "Versie " + v + ". Een RSS-lezer voor Symbian Belle. MIT-licentie."; }
var demo = "demo";

// ---- errors, for answers that bring no text of their own
var errOffline = "De relay is niet bereikbaar.";
var errServer = "De relay gaf een fout";
var errAnswer = "De relay gaf een onbegrijpelijk antwoord.";
var savedForLater = "Bewaard. De relay hoort het zodra er verbinding is.";

var back = "Terug";
var yes = "Ja";

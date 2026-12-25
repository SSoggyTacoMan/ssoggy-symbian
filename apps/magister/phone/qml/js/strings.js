// Every Dutch string shown on the phone lives here (plus the dynamic ones built by
// format.js). Kept ES3 and free of Qt so node can test it.
.pragma library

var appName = "Symmagister";

// ---- tabs and common actions
var tabToday = "Vandaag";
var tabSchedule = "Rooster";
var tabGrades = "Cijfers";
var tabMessages = "Berichten";
var tabMore = "Meer";
var refresh = "Verversen";
var refreshAll = "Alles verversen";
var retry = "Opnieuw proberen";
var back = "Terug";
var save = "Opslaan";
var download = "Downloaden";
var search = "Zoeken";
var clear = "Wissen";
var loadMore = "Meer laden";
var cancel = "Annuleren";
var markRead = "Markeer als gelezen";
var loading = "Laden…";
var busy = "Bezig…";

// ---- banners and errors
var updatedPrefix = "bijgewerkt om ";
var stalePrefix = "offline — ";
var staleNoTime = "offline — oude gegevens";
var authExpired = "Opnieuw inloggen nodig op de relay";
var globalOffline = "Geen verbinding met de relay — oude gegevens";
var unpairedNotice = "Deze telefoon is niet meer gekoppeld. Koppel opnieuw.";
var unpairedByUser = "Dit apparaat is ontkoppeld.";
var noAccountTitle = "Nog niemand ingelogd op de relay";
var noAccountBody = "Open de relay-pagina op je computer en meld je daar aan bij Magister. Kom daarna hier terug en tik op Opnieuw proberen.";
var sessionOfflineTitle = "De relay is niet bereikbaar";
var sessionOfflineBody = "Controleer of de relay aan staat en of deze telefoon op hetzelfde wifi-netwerk zit.";
var pairAgain = "Andere relay / opnieuw koppelen";
var demoBadge = "Demo-school";

function error(err) {
    if (err && err.message) return err.message;
    var code = err && err.code ? err.code : "";
    switch (code) {
    case "network": return "Geen antwoord van de relay. Controleer het wifi-netwerk en of de relay aan staat.";
    case "timeout": return "De relay antwoordde niet op tijd. Probeer het opnieuw.";
    case "bad_response": return "De relay gaf een onbegrijpelijk antwoord.";
    case "unpaired": return unpairedNotice;
    case "no_account": return noAccountBody;
    case "needs_login": return "De Magister-login is verlopen. Log opnieuw in op de relay.";
    case "code_invalid": return "De koppelcode klopt niet.";
    case "code_expired": return "De koppelcode is verlopen of al gebruikt. Vraag een nieuwe aan.";
    case "too_many_tries": return "Te vaak geprobeerd. Wacht even en probeer het opnieuw.";
    case "rate_limited": return "Magister vraagt om even te wachten. Probeer het straks opnieuw.";
    case "slow_down": return "Net al ververst. Wacht even.";
    case "busy": return "Het is even te druk. Probeer het straks opnieuw.";
    case "upstream_unavailable": return "Magister is even niet bereikbaar.";
    case "upstream_refused": return "Magister weigerde het verzoek.";
    case "upstream_changed": return "Magister is veranderd. Er is een relay-update nodig.";
    case "upstream_timeout": return "Magister was te langzaam. Probeer het zo opnieuw.";
    case "not_found": return "Dit staat niet (meer) in Magister.";
    case "not_allowed": return "De school heeft dit onderdeel uitgezet.";
    case "too_big": return "Dit bestand is te groot.";
    case "bad_school": return "Vul een geldige school in.";
    case "bad_paste": return "Die verwijzing klopt niet. Kopieer de hele adresbalk na het inloggen.";
    case "bad_state": return "Deze login hoort niet bij deze sessie. Start opnieuw.";
    case "login_expired": return "De login is verlopen. Start opnieuw.";
    case "login_refused": return "Inloggen is niet gelukt.";
    case "code_used": return "Deze code is al gebruikt. Start opnieuw.";
    case "bad_key": return "De relaysleutel klopt niet.";
    case "demo": return "In de demo-school is dit niet nodig.";
    default: return "Er ging iets mis. Probeer het opnieuw.";
    }
}

// ---- setup
var setupTitle = "Symmagister";
var setupIntro = "Vul het adres van je relay in en koppel deze telefoon met de code van de relay-pagina.";
var setupAddress = "Adres van de relay";
var setupAddressHint = "http://192.168.1.2:8787";
var setupCode = "Koppelcode";
var setupCodeHint = "6 cijfers";
var setupDemo = "Demo-relay (code 246810)";
var setupPair = "Koppelen";
var setupHelp = "Open op je computer de relay-pagina, vraag daar een koppelcode aan en typ die hier. De relay moet op hetzelfde wifi-netwerk staan.";
var setupHealthOk = "Relay gevonden. Koppelen…";
var setupPairing = "Bezig met koppelen…";
var setupHealthFailed = "Dit adres lijkt geen Symmagister-relay. Controleer het adres.";

// ---- today and schedule
var now = "Nu";
var next = "Straks";
var nextLesson = "Volgende les";
var noCurrentLesson = "Geen les nu";
var freeDay = "Vrije dag";
var noLessons = "Geen lessen";
var noMoreToday = "Geen lessen meer vandaag";
var nextSchoolDay = "Volgende lesdag →";
var unknownDay = "Deze dag kon niet worden opgehaald.";
var breakWord = "Pauze";
var allDay = "hele dag";
var lesson = "Les";
var testWord = "Toets";
var homework = "Huiswerk";
var changed = "Gewijzigd";
var cancelled = "Vervallen";
var done = "Afgerond";
var latestGrades = "Laatste cijfers";
var allGrades = "Alle cijfers";
var noGrades = "Nog geen cijfers";
var todaySchedule = "Vandaag";
var scheduleSubtitle = "Kies een dag";

function unreadCount(n) {
    if (!n || n < 1) return "Geen ongelezen berichten";
    return n === 1 ? "1 ongelezen bericht" : n + " ongelezen berichten";
}

// ---- grades
var gradesTitle = "Cijfers";
var noSubjects = "Nog geen vakken";
var noGradesForSubject = "Nog geen cijfers voor dit vak";
var weightedAverage = "Gewogen gemiddelde";
var unweightedAverage = "Ongewogen gemiddelde";
var magisterAverage = "Magister-gemiddelde";
var averageUnknown = "nog niet bekend";
var weightsPending = "Gewichten worden nog opgehaald…";
var weightsNeeded = "Gewichten laden nog; rekenen kan zodra ze er zijn.";
var calcTitle = "Wat heb ik nodig?";
var calcTarget = "Doelgemiddelde";
var calcWeight = "Weging volgende cijfer";
var calcNeeded = "Nodig";
var calcImpossibleHigh = "Niet mogelijk met één cijfer";
var calcImpossibleLow = "Al gehaald";
var whatIfTitle = "Wat als ik een cijfer haal?";
var whatIfGrade = "Cijfer";
var projected = "Nieuw gemiddelde";
var badInput = "Vul geldige getallen in (1–10 en weging > 0).";
var weightUnknown = "weging ?";
var weightLabel = "weegt ";
var countsNot = "telt niet mee";
var catchUp = "Inhalen";
var exempt = "Vrijstelling";
var retake = "Herkansing";
var periodPrefix = "Periode ";

// ---- messages
var messagesTitle = "Berichten";
var noMessages = "Geen berichten";
var noMessagesInFolder = "Geen berichten in deze map.";
var searchPlaceholder = "Zoek in berichten";
var searchTooShort = "Typ minimaal 2 tekens.";
var foldersLabel = "Mappen";
var attachments = "Bijlagen";
var links = "Links";
var readFailed = "Markeren als gelezen mislukt.";
var truncatedBody = "Dit bericht is ingekort.";
var downloadedAt = "Opgeslagen: ";
var downloadFailed = "Opslaan mislukt: ";
var noDownloader = "Opslaan van bijlagen kan alleen op de telefoon.";
var savingAttachment = "Opslaan…";
var fromLabel = "Van";
var toLabel = "Aan";

// ---- more / settings
var moreTitle = "Meer";
var accountTitle = "Account";
var accountName = "Naam";
var accountSchool = "School";
var accountState = "Status";
var accountOk = "Ingelogd";
var accountNeedsLogin = "Opnieuw inloggen nodig";
var childLabel = "Kind";
var relayTitle = "Relay";
var relayAddress = "Adres";
var relayDemo = "Demo-relay";
var yes = "ja";
var no = "nee";
var settingsTitle = "Instellingen";
var liteMode = "Lite modus";
var liteHint = "Minder animaties (aanbevolen op de N8)";
var aboutTitle = "Over";
var aboutBody = "Symmagister voor Nokia N8. Niet verbonden aan Iddink of Sanoma.";
var aboutVersion = "Versie ";
var unpairTitle = "Dit apparaat ontkoppelen?";
var unpairBody = "De telefoon vergeet het apparaat-token en alle bewaarde gegevens. Je kunt daarna opnieuw koppelen.";
var unpairButton = "Ontkoppel";
var attachmentsFolder = "Bijlagen worden opgeslagen in E:\\Symmagister.";

// ---- school lists (studiewijzers, opdrachten, activiteiten, verzuim)
var schoolTitle = "School";
var assignmentsTitle = "Opdrachten";
var studiesTitle = "Studiewijzers";
var activitiesTitle = "Activiteiten";
var absencesTitle = "Verzuim";
var noAssignments = "Geen opdrachten in deze weken.";
var noStudies = "Geen studiewijzers.";
var noSections = "Geen onderdelen.";
var noActivities = "Geen activiteiten.";
var noAbsences = "Geen verzuim in de laatste twee weken.";
var dueLabel = "Inleveren: ";
var submittedLabel = "Ingeleverd: ";
var gradedLabel = "Beoordeeld: ";
var teacherLabel = "Docent: ";
var feedbackTitle = "Beoordeling";
var handInElsewhere = "Inleveren kan in de browser, niet in deze app.";
var signUp = "Inschrijven";
var signOff = "Uitschrijven";
var signedUp = "Ingeschreven";
var signUpRequired = "Verplicht ingeschreven";
var signUpClosed = "Inschrijven kan nu niet";
var signUpQuestion = "Inschrijven voor dit onderdeel?";
var signOffQuestion = "Uitschrijven voor dit onderdeel?";
var signedUpDone = "Je bent ingeschreven.";
var signedOffDone = "Je bent uitgeschreven.";
function places(n) { return n === 1 ? "nog 1 plaats" : "nog " + n + " plaatsen"; }

// ---- week view and writing messages
var weekView = "Week";
var dayView = "Per dag";
var newMessage = "Nieuw bericht";
var reply = "Beantwoorden";
var recipientSearch = "Naam van ontvanger";
var noContacts = "Niemand gevonden.";
var subjectHint = "Onderwerp";
var replySubjectHint = "Onderwerp (leeg: RE: …)";
var bodyHint = "Je bericht";
var send = "Versturen";
var sendQuestion = "Dit bericht versturen?";
var sent = "Bericht verstuurd.";
var sendAgain = "Toch opnieuw sturen";
var needRecipient = "Kies minstens één ontvanger.";
var needSubject = "Vul een onderwerp in.";
var needBody = "Schrijf eerst een bericht.";

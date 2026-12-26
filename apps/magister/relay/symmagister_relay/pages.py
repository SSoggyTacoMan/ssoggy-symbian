"""The operator's page in a computer's browser: sign in to Magister, pair and remove phones.

Plain HTML forms, no JavaScript, nothing from another site. Every value is escaped by `_e`.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from .normalize import AMSTERDAM

HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                               "frame-ancestors 'none'; base-uri 'none'",
}

STYLE = """body{font:16px/1.5 sans-serif;max-width:40em;margin:1.5em auto;padding:0 1em;color:#1c2733;background:#f4f7fa}
section{background:#fff;border:1px solid #d5dee7;border-radius:6px;padding:.5em 1.2em 1.2em;margin:1em 0}
h1{font-size:1.4em}h2{font-size:1.1em}label{display:block;margin:.6em 0}
input[type=text],input[type=password],textarea{width:100%;box-sizing:border-box;font:inherit;padding:.4em}
button,.button{font:inherit;padding:.45em 1em;border:0;border-radius:4px;background:#1d5b9b;color:#fff;cursor:pointer;
text-decoration:none;display:inline-block}button.quiet{background:#64748b}form.row{display:inline}
.code{font-size:2.4em;letter-spacing:.2em;font-family:monospace}.error{border-color:#b42318;color:#b42318}
.note{border-color:#2e7d4f;color:#2e7d4f}li{margin:.4em 0}small{color:#5b6b7b}
input[name=code]{text-transform:uppercase;letter-spacing:.1em}::placeholder{color:#5b6b7b}
:focus-visible{outline:3px solid #f0a020;outline-offset:2px}"""


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _page(body: str) -> str:
    return (f'<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><title>Symmagister-relay</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}</style></head>'
            f"<body><main><h1>Symmagister-relay</h1>{body}</main></body></html>")


def _box(css: str, text: str) -> str:
    role = "alert" if css == "error" else "status"      # a screen reader says it without being asked
    return f'<section class="{css}" role="{role}"><p>{_e(text)}</p></section>' if text else ""


def unlock(error: str = "") -> str:
    return _page(_box("error", error) + """<section><h2>Relaysleutel</h2>
<p>Vul de relaysleutel in. Die staat in <code>SYMMAGISTER_RELAY_KEY</code>, of in het venster waarin de relay is gestart.</p>
<form method="post" action="/unlock"><label>Sleutel <input type="password" name="key" autocomplete="off" required autofocus></label>
<button>Openen</button></form></section>""")


def _form(csrf: str, action: str, inner: str, css: str = "") -> str:
    return (f'<form method="post" action="{action}" class="{css}">'
            f'<input type="hidden" name="csrf" value="{_e(csrf)}">{inner}</form>')


def _login(csrf: str, account: dict | None, pending: dict | None, own: bool = True) -> str:
    if account is None:
        status = "Er is nog niemand ingelogd."
    elif account["state"] == "needs_login":
        status = f"De login van {account['person_name']} is verlopen. Log opnieuw in."
    else:
        status = f"Ingelogd als {account['person_name']} ({account['tenant']})."
    html = f"<section><h2>Magister</h2><p>{_e(status)}</p>"
    if pending:
        html += f"""<p>Doe dit in Chrome, Edge of Firefox op een computer.</p>
<ol><li><a class="button" href="{_e(pending['url'])}" target="_blank" rel="noopener noreferrer">Open de inlogpagina van
Magister</a> Log nog niet in.</li>
<li>Druk in dat tabblad op <b>F12</b> (op een Mac: <b>⌥ ⌘ I</b>) en kies <b>Console</b>. Typ of plak daar niets.</li>
<li>Log in. De relay ziet je wachtwoord niet. De pagina lijkt daarna vast te zitten. <b>Dat hoort zo:</b> Magister wil zijn
eigen app openen, en die is er niet.</li>
<li>In de Console staat nu een regel met <code>m6loapp://oauth2redirect/</code>. Kopieer die hele regel (rechtsklik,
Kopiëren) en plak hem hier:""" + _form(
            csrf, "/login/complete", f'<input type="hidden" name="login_id" value="{_e(pending["login_id"])}">'
            '<label>Regel of adres <textarea name="redirect" rows="4" autocomplete="off" autocapitalize="off" spellcheck="false" required></textarea></label>'
            "<button>Inloggen afronden</button>") + """</li></ol>
<details><summary>Ik zie die regel niet</summary><ul>
<li>Chrome en Edge schrijven: <code>Failed to launch 'm6loapp://…' because the scheme does not have a registered handler.</code>
Firefox schrijft: <code>Prevented navigation to “m6loapp://…”</code>, en zet het adres soms ook in de adresbalk.</li>
<li>Vraagt je browser om een app te openen? Kies Annuleren.</li>
<li>Nog niets? Kies naast Console <b>Network</b> (Netwerk), zet <b>Preserve log</b> aan, en log opnieuw in via stap 1. Klik op
het laatste verzoek en kopieer het adres achter <code>Location</code>.</li>
<li>Kom je op een foutpagina van Magister zelf, dan klopt de school misschien niet.</li>
<li>Gebruik geen Safari, telefoon of tablet: die laten de regel niet zien.</li></ul>
<p>Dit formulier werkt een kwartier.</p></details><h2>Lukt het niet, of was het de verkeerde school?</h2>"""
    html += _form(csrf, "/login/start", """<label>School <small>(het deel vóór .magister.net)</small>
<input type="text" name="school" autocomplete="off" placeholder="mijnschool"></label>
<label>Gebruikersnaam <small>(mag leeg blijven)</small> <input type="text" name="username" autocomplete="off"></label>
<button""" + (' class="quiet">Opnieuw beginnen' if pending else ">Inloggen bij Magister") + "</button>")
    if account and own:
        html += "<p><small>Verwijderen wist de login en alle bewaarde gegevens van deze relay.</small></p>" + _form(
            csrf, "/account/forget", '<button class="quiet">Account verwijderen</button>')
    return html + "</section>"


def join(idle_days: int, done: str = "", error: str = "") -> str:
    """The public relay's front page: type the code your phone shows."""
    return _page(_box("note", done) + _box("error", error) + f"""<section><h2>Inloggen voor je telefoon</h2>
<p>Open Symmagister op je telefoon. Daar staat een code van acht letters. Typ die hier.</p>
<form method="post" action="/code"><label>Code <input type="text" name="code" autocomplete="off" autocapitalize="characters"
spellcheck="false" maxlength="12" placeholder="BCDF-GHJK" required autofocus></label><button>Verder</button></form>
<p><small>Typ alleen een code van je <b>eigen</b> telefoon. Wie jou een code stuurt, kan daarna bij jouw cijfers en
berichten.</small></p></section>
<section><h2>Wat deze relay doet</h2><p>Symmagister is een app voor oude Nokia's. Die kunnen de inlogpagina van Magister niet
openen, dus deze relay vraagt je rooster, cijfers en berichten op en geeft ze door aan je telefoon.</p>
<ul><li>Je wachtwoord ziet de relay niet: je logt in bij Magister zelf.</li>
<li>Je gegevens staan versleuteld op de server. De sleutel staat op je telefoon; de relay heeft hem alleen als je de app
gebruikt, en tot twintig minuten daarna.</li>
<li>Ontkoppel je de telefoon in de app, dan wordt alles gewist. Na {idle_days} dagen niet gebruiken ook.</li>
<li>Symmagister is een hobbyproject en hoort niet bij Magister of je school.</li></ul></section>""")


def connect(session: dict, account: dict | None, phone: str) -> str:
    """The public relay, for a browser that typed a phone's code."""
    return _page(_box("error", session.pop("error", "")) + _box("note", f"Je logt in voor de telefoon “{phone}”.")
                 + _login(session["csrf"], account, session.get("login"), own=False))


def _phones(csrf: str, code: dict | None, devices: list[dict]) -> str:
    html = "<section><h2>Telefoons</h2>"
    if code:
        html += (f'<p>Typ deze code op de telefoon:</p><p class="code">{_e(code["code"])}</p>'
                 f"<p><small>Werkt één keer, {code['expires_in'] // 60} minuten lang.</small></p>")
    if devices:
        html += "<ul>"
        for d in devices:
            seen = datetime.fromtimestamp(d["last_seen_at"], AMSTERDAM).strftime("%d-%m-%Y %H:%M")
            html += f"<li>{_e(d['name'])} <small>laatst gezien {seen}</small> " + _form(
                csrf, "/devices/revoke", f'<input type="hidden" name="id" value="{d["id"]}">'
                '<button class="quiet">Ontkoppelen</button>', "row") + "</li>"
        html += "</ul>"
    else:
        html += "<p>Er is nog geen telefoon gekoppeld.</p>"
    return html + _form(csrf, "/pair/new", "<button>Nieuwe koppelcode</button>") + "</section>"


def home(session: dict, account: dict | None, devices: list[dict], demo: bool) -> str:
    """`error` and `notice` are shown once; a login in progress and a fresh code stay until used."""
    csrf = session["csrf"]
    return _page(
        _box("error", session.pop("error", "")) + _box("note", session.pop("notice", ""))
        + (_box("note", "Demo: een verzonnen school. Er is geen Magister-account nodig.")
           + _form(csrf, "/demo/news", '<button class="quiet">Nieuws maken</button>') if demo
           else _login(csrf, account, session.get("login")))
        + _phones(csrf, session.pop("code", None), devices)
        + _form(csrf, "/lock", '<button class="quiet">Pagina vergrendelen</button>'))

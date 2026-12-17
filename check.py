"""Schnell-Checker: prüft Kleinanzeigen alle 15 Min. auf neue Wohnungen in Oldenburg
und schickt neue Treffer sofort per Telegram. Merkt sich gesehene Anzeigen in seen.json."""
import json, os, re, html, sys, urllib.request, urllib.parse

TOKEN = os.environ.get("TELEGRAM_TOKEN"); CHAT = os.environ.get("TELEGRAM_CHAT")
if not TOKEN or not CHAT:
    print("Secrets TELEGRAM_TOKEN / TELEGRAM_CHAT fehlen noch (Settings -> Secrets and variables -> Actions)."); sys.exit(0)
UEBERSICHT = "https://claude.ai/artifact/1RvhCG7NsbDrgjBMzz3HXt"
# Oldenburg, ab 3 Zimmer, ab 65 m², bis 1.200 €, neueste zuerst
SUCHE = ("https://www.kleinanzeigen.de/s-wohnung-mieten/oldenburg/sortierung:neuste/preis::1200/"
         "c203l2647+wohnung_mieten.zimmer_d:3,+wohnung_mieten.qm_d:65,")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
RAUS = re.compile(r"gesucht|\bsuche|\bsuchen|gesuch|wg[- ]?zimmer|möbliert|monteur|tausch", re.I)
MAX_KM = 5

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")

def anzeigen(seite):
    for m in re.finditer(r'<article[^>]*data-adid="(\d+)" data-href="([^"]+)"(.*?)</article>', seite, re.S):
        aid, href, block = m.groups()
        ld = re.search(r'<script type="application/ld\+json">(.*?)</script>', block, re.S)
        titel = bild = ""
        if ld:
            try:
                d = json.loads(ld.group(1)); titel = d.get("title", ""); bild = d.get("contentUrl", "")
            except Exception: pass
        text = re.sub(r"<script.*?</script>", " ", block, flags=re.S)
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()
        if not titel:
            t = re.search(r'href="' + re.escape(href) + r'"[^>]*>([^<]{5,})</a>', block)
            titel = html.unescape(t.group(1)) if t else text[:80]
        km = re.search(r"\((\d+) km\)", text)
        ort = re.search(r"(\d{5} [^(·]+?)(?: \(|\s{2}| [A-ZÄÖÜ])", text)
        qm = re.search(r"([\d.,]+) m²", text); zi = re.search(r"([\d.,]+) Zi\.", text)
        preis = re.search(r"([\d.]+) € ?(VB)?", text)
        yield dict(id=aid, url="https://www.kleinanzeigen.de" + href, titel=titel.strip(), bild=bild.replace("$_59", "$_57"),
                   km=int(km.group(1)) if km else 0, ort=ort.group(1).strip() if ort else "Oldenburg",
                   qm=qm.group(1) if qm else "?", zi=zi.group(1) if zi else "?",
                   preis=preis.group(1) if preis else "?", gesuch=" Gesuch " in f" {text} ")

PASST_NICHT = re.compile(r"einzelperson|für (eine|1) person|nur (für )?(studenten|senioren|wochenend)|wg-zimmer|möbliert auf zeit", re.I)

def angebot(url):
    """Faktencheck auf der Inseratsseite: echtes Angebot und für ein Paar möglich?"""
    try:
        seite = get(url)
    except Exception:
        return True  # im Zweifel melden
    if '"ad_type":"WANTED"' in seite:
        return False
    text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>", " ", seite, flags=re.S)))
    return not PASST_NICHT.search(text)

def telegram(a):
    preis = "Preis auf Anfrage" if a["preis"] in ("?", "1") else f'{a["preis"]} € (laut Inserat)'
    text = (f'⚡ <b>Gerade neu auf Kleinanzeigen</b>\n<b>{html.escape(a["titel"])}</b>\n'
            f'{html.escape(a["ort"])}{" · " + str(a["km"]) + " km" if a["km"] else ""}\n'
            f'{preis} · {a["zi"]} Zimmer · {a["qm"]} m²\n\n'
            f'<a href="{a["url"]}">Jetzt ansehen &amp; anschreiben</a> · <a href="{UEBERSICHT}">Übersicht</a>')
    methode, daten = ("sendPhoto", {"photo": a["bild"], "caption": text}) if a["bild"] else ("sendMessage", {"text": text})
    daten.update(chat_id=CHAT, parse_mode="HTML")
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{methode}", data=urllib.parse.urlencode(daten).encode())
    try:
        urllib.request.urlopen(req, timeout=30)
    except Exception:
        if methode == "sendPhoto":  # Foto ging nicht -> ohne Foto
            daten.pop("photo"); daten["text"] = daten.pop("caption")
            urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                                   data=urllib.parse.urlencode(daten).encode()), timeout=30)

def main():
    try: seen = set(json.load(open("seen.json")))
    except Exception: seen = None  # erster Lauf: nur merken, nichts schicken
    try: seite = get(SUCHE)
    except Exception as e:
        print("Kleinanzeigen nicht erreichbar:", e); return
    liste = list(anzeigen(seite))
    print(len(liste), "Anzeigen gefunden")
    neu = 0
    for a in liste:
        if seen is not None and a["id"] not in seen and not a["gesuch"] and not RAUS.search(a["titel"]) and a["km"] <= MAX_KM:
            if not angebot(a["url"]):
                print("übersprungen (kein Angebot / nicht für Paare):", a["titel"]); continue
            telegram(a); neu += 1; print("Telegram:", a["titel"])
    alle = (seen or set()) | {a["id"] for a in liste}
    json.dump(sorted(alle)[-2000:], open("seen.json", "w"))
    print(neu, "neue Treffer gemeldet")

if __name__ == "__main__":
    main()

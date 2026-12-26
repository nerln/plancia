"""Prove per L1-FONT: i font di sistema e la scala tipografica.

Statiche, si guarda solo il sorgente (niente browser, niente server). La funzione
pubblica è `esegui(prova, radice)`, la stessa forma usata da tools/prova-front.py
(vedi tools/prove-front/README.md).

Ne' la dashboard (web/style.css) ne' il sito (site/style.css) hanno font propri:
come l'app Mac usano quelli di sistema. I woff2 restano solo in web/, per l'export
(plancia/esporta.py).
"""

import re

FOGLI = ("site/style.css",)


def _senza_commenti(testo):
    return re.sub(r"/\*.*?\*/", "", testo, flags=re.S)


def _prova_nessun_font_proprio(prova, radice):
    for foglio in FOGLI:
        testo = _senza_commenti((radice / foglio).read_text(encoding="utf-8"))
        prova(f"{foglio}: nessun @font-face (il sito usa i font di sistema)",
              "@font-face" not in testo, "")
        prova(f"{foglio}: niente Fraunces ne' IBM Plex, e nessun url() verso un font",
              not re.search(r"Fraunces|IBM Plex|\.woff2?|\.[ot]tf", testo), "")


def _prova_font_size_solo_variabili(prova, radice):
    # La regola vale su web/style.css: è la dashboard, non il sito (il sito
    # tiene le sue taglie di apertura libere, vedi il commento in cima al
    # file e LOTTO-L1-FONT.md). Con la scala in rem, un font-size in px o
    # scritto a mano fuori dalle sei variabili romperebbe la dimensione scelta.
    testo = (radice / "web" / "style.css").read_text(encoding="utf-8")
    fuori_scala = re.findall(r"font-size:\s*[0-9][^;]*", testo)
    # calc(var(--t-display) + 4px) contiene una cifra ma non è un valore
    # puntuale fuori scala: è l'unico calc() dichiarato, sopra --t-display.
    fuori_scala = [f for f in fuori_scala if "var(--t-" not in f]
    prova("web/style.css: nessun font-size in px fuori dalle sei variabili",
          not fuori_scala, str(fuori_scala))


def _prova_dashboard_font_di_sistema(prova, radice):
    testo = (radice / "web" / "style.css").read_text(encoding="utf-8")
    prova("web/style.css: nessun @font-face (la dashboard usa i font di sistema)",
          "@font-face" not in testo, "")
    prova("web/style.css: niente Fraunces ne' IBM Plex",
          not re.search(r"Fraunces|IBM Plex", testo), "")
    m = re.search(r"--sans:\s*([^;]+);", testo)
    prova("web/style.css: --sans comincia da -apple-system",
          bool(m) and m.group(1).strip().startswith("-apple-system"), m.group(1) if m else "")
    m = re.search(r"--mono:\s*([^;]+);", testo)
    prova("web/style.css: --mono comincia da ui-monospace",
          bool(m) and m.group(1).strip().startswith("ui-monospace"), m.group(1) if m else "")
    prova("web/style.css: non c'e' piu' un --serif", "--serif" not in testo, "")
    prova("web/style.css: la grandezza del testo parte da una scala sola (html { font-size: calc(14px * var(--scala, 1)) })",
          bool(re.search(r"html\s*\{[^}]*font-size:\s*calc\(14px \* var\(--scala", testo)), "")
    # la scala si ridichiara per la pagina del giorno e sul telefono: ogni dichiarazione
    # deve restare in rem (o un clamp con i due estremi in rem)
    base = re.findall(r"--t-(xs|sm|md|lg|xl|display):\s*([^;]+);", testo)
    in_rem = re.compile(r"(?:[\d.]+rem|clamp\([\d.]+rem,[^,]+,\s*[\d.]+rem\))")
    prova("web/style.css: le sei taglie del testo sono in rem (scalano con la dimensione scelta)",
          {n for n, _ in base} == {"xs", "sm", "md", "lg", "xl", "display"}
          and all(in_rem.fullmatch(v.strip()) for _, v in base), str(base))
    index = (radice / "web" / "index.html").read_text(encoding="utf-8")
    prova("web/index.html: le Impostazioni hanno la dimensione del testo",
          'id="seg-scala"' in index, "")


def _prova_stack_di_sistema_davanti(prova, radice):
    for foglio in FOGLI:
        testo = (radice / foglio).read_text(encoding="utf-8")
        for nome, primo in (("--sans", "-apple-system"), ("--mono", "ui-monospace")):
            m = re.search(re.escape(nome) + r":\s*([^;]+);", testo)
            prova(f"{foglio}: {nome} comincia da {primo}",
                  bool(m) and m.group(1).strip().startswith(primo),
                  m.group(1) if m else "variabile non trovata")


def _prova_nessuna_richiesta_di_font(prova, radice):
    # quello che prima garantivano i woff2 in casa: nessun font chiesto a terzi
    pagina = (radice / "site" / "index.html").read_text(encoding="utf-8")
    prova("site/index.html: nessun font chiesto fuori (Google Fonts, Typekit, preload di font)",
          not re.search(r"fonts\.(?:googleapis|gstatic)|use\.typekit|as=\"font\"", pagina), "")
    prova("site/: nessun file di font distribuito con il sito",
          not [p for p in (radice / "site").rglob("*") if p.suffix in (".woff", ".woff2", ".ttf", ".otf")], "")


def _prova_licenza(prova, radice):
    # i woff2 restano solo in web/ (li legge l'export): la loro licenza resta li'
    percorso = radice / "web" / "LICENSE-fonts.txt"
    prova("web/LICENSE-fonts.txt esiste", percorso.is_file(), "")
    prova("web/LICENSE-fonts.txt cita la SIL Open Font License",
          percorso.is_file() and "SIL Open Font License" in percorso.read_text(encoding="utf-8"), "")


def esegui(prova, radice) -> None:
    _prova_dashboard_font_di_sistema(prova, radice)
    _prova_nessun_font_proprio(prova, radice)
    _prova_font_size_solo_variabili(prova, radice)
    _prova_stack_di_sistema_davanti(prova, radice)
    _prova_nessuna_richiesta_di_font(prova, radice)
    _prova_licenza(prova, radice)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    RADICE = Path(__file__).resolve().parent.parent.parent
    sys.path.insert(0, str(RADICE))

    falliti = []
    passati = 0

    def prova(nome, condizione, dettaglio=""):
        global passati
        if condizione:
            passati += 1
            print(f"  ok   {nome}")
        else:
            falliti.append(nome)
            print(f"  NO   {nome} {dettaglio}")

    esegui(prova, RADICE)
    print(f"\n{passati} passate, {len(falliti)} fallite")
    if falliti:
        for f in falliti:
            print(f"  - {f}")
        sys.exit(1)

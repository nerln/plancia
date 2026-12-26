"""Prove per LOTTO-L2-VISTA, lato front: statiche, si guarda solo il
sorgente (niente browser: quello lo fa tools/prova-video.sh, che apre
davvero la pagina e conta le righe di Prossimi, l'albero, il cassetto Dopo).
Qui si verifica solo quello che tools/prova-front.py non guarda già da solo:

- le chiavi T() nuove del lotto esistono in italiano (IT_TESTI o come frase
  italiana che è già, essa stessa, la chiave) e in inglese (EN);
- ogni data-act nuovo (prossimi-altri, albero-toggle, cassetto-dopo) ha un
  ramo `name === '...'` nel listener (tools/prova-front.py lo controlla già
  per TUTTI i data-act del file, ma un controllo mirato qui distingue subito
  "manca il gestore di un mio bottone" da "è un bottone di un altro lotto");
- "Task aperti" non è più il titolo del pannello di Oggi (prova rossa del
  lotto: prima della correzione lo è, con taskRows(d.task.slice(0,8)));
- le classi CSS concordate con L2-GLASS compaiono nel JS.

Funzione pubblica `esegui(prova, radice)`, stessa forma di
tools/prove-front/font.py (vedi tools/prove-front/README.md).
"""

import re


def _leggi(radice):
    return (radice / "web" / "app.js").read_text(encoding="utf-8")


def _dizionario(sorgente, nome):
    """Il corpo del dizionario `const NOME = { ... };`, così come
    tools/prova-front.py legge EN: da 'const NOME = {' al primo '\\n};'.

    '' (non un'eccezione) quando il blocco non c'è: senza, una singola
    chiamata che fallisce ferma con un ValueError l'intero modulo prima che
    una sola `prova()` sia stata registrata, e prova-front.py la conta come
    un solo fallimento col nome del file invece delle prove singole (una
    per una) che invocano questa funzione."""
    marcatore = f"const {nome} = {{"
    if marcatore not in sorgente:
        return ""
    inizio = sorgente.index(marcatore)
    fine = sorgente.index("\n};", inizio)
    return sorgente[inizio:fine]


def _chiavi(blocco):
    chiavi = set(re.findall(r"'((?:[^'\\]|\\.)*)'\s*:", blocco))
    chiavi |= set(re.findall(r'"((?:[^"\\]|\\.)*)"\s*:', blocco))
    return chiavi


CHIAVI_NUOVE = ("prossimi", "prossimi_altri", "prossimi_vuoto", "area_senza",
                "cartelle_viste", "tutti_i_task", "tutti_i_task_nota",
                "dopo", "dopo_conta")


def _prova_chiavi_t(prova, sorgente):
    en = _chiavi(_dizionario(sorgente, "EN"))
    it_testi = _chiavi(_dizionario(sorgente, "IT_TESTI"))

    mancano_it = [c for c in CHIAVI_NUOVE if c not in it_testi]
    prova("le chiavi nuove di Prossimi/albero/Dopo hanno un testo italiano (IT_TESTI)",
          not mancano_it, str(mancano_it))

    mancano_en = [c for c in CHIAVI_NUOVE if c not in en]
    prova("le stesse chiavi hanno un testo inglese (EN)",
          not mancano_en, str(mancano_en))

    # 'Lavagna' non è una chiave nuova (punto 5 del lotto: il nome della
    # chiave non cambia), ma il suo testo sì: deve valere qualcosa di
    # diverso da 'Lavagna'/'Board' in entrambe le lingue, altrimenti il
    # menu mostrerebbe ancora "Lavagna".
    prova("la chiave 'Lavagna' ha un nuovo testo italiano (IT_TESTI)",
          it_testi and "Lavagna" in it_testi, "")
    prova("la chiave 'Lavagna' non traduce più in inglese con 'Board'",
          "Board" not in _dizionario(sorgente, "EN"), "")

    # I due template con {n} portano davvero il segnaposto in entrambe le
    # lingue: senza, conN() sostituirebbe un '{n}' che non c'è, silenzioso.
    for chiave in ("prossimi_altri", "dopo_conta"):
        pattern = r"['\"]" + re.escape(chiave) + r"['\"]\s*:\s*'([^']*)'"
        m_it = re.search(pattern, _dizionario(sorgente, "IT_TESTI"))
        m_en = re.search(pattern, _dizionario(sorgente, "EN"))
        prova(f"IT_TESTI.{chiave} contiene il segnaposto {{n}}",
              bool(m_it) and "{n}" in m_it.group(1), m_it.group(1) if m_it else "non trovata")
        prova(f"EN.{chiave} contiene il segnaposto {{n}}",
              bool(m_en) and "{n}" in m_en.group(1), m_en.group(1) if m_en else "non trovata")


def _prova_data_act(prova, sorgente):
    azioni = set(re.findall(r"data-act=\"(\w[\w-]*)\"", sorgente))
    ascoltate = set(re.findall(r"name === '([\w-]+)'", sorgente))
    for nome in ("prossimi-altri", "albero-toggle", "cassetto-dopo"):
        prova(f"data-act=\"{nome}\" compare nel markup", nome in azioni, str(sorted(azioni)))
        prova(f"data-act=\"{nome}\" ha un ramo nel listener dei click",
              nome in ascoltate, str(sorted(ascoltate)))


def _prova_task_aperti_non_piu_titolo(prova, sorgente, pagina):
    # La prova rossa del lotto: prima della correzione, il pannello di Oggi
    # ha <h3>${T('Task aperti')}</h3> come titolo (il resto del file può
    # ancora citare "Task aperti" come chiave di traduzione per altri usi,
    # es. il tag sulla card di un progetto: quello non è la vista Oggi).
    prova("il pannello di Oggi non ha più \"Task aperti\" come titolo",
          "T('Task aperti')" not in sorgente and 'T("Task aperti")' not in sorgente
          and "Task aperti" not in pagina,
          "")
    # il titolo adesso lo da' la pagina (web/pagina.js), nelle due lingue
    prova("il blocco di Oggi ha invece un titolo suo, 'da_riprendere', in italiano e in inglese",
          "P('da_riprendere')" in pagina and "panelloProssimi(b.dati)" in pagina and pagina.count("da_riprendere: '") == 2, "")


def _prova_albero_chiuso_solo_cartelle_viste(prova, sorgente):
    # Prova rossa della correzione [L2-VISTA-2]: prima, ogni padre nasceva
    # chiuso incondizionatamente ('albero-padre card chiusa' e
    # 'albero-figli" hidden' fissi nel template, mai dietro una condizione),
    # quindi anche un padre qualunque (Lumen, Apiary, non solo
    # 'cartelle-viste') nasceva con i figli nascosti dietro un pulsante
    # etichettato con la chiave T('cartelle_viste'), pensata per il nome di
    # quell'area sola. Qui si cerca il confronto esplicito su padre.key
    # vicino alla variabile 'chiusa', e si esclude che le vecchie stringhe
    # fisse siano ancora nel markup del padre.
    # Seconda passata (WEB): il padre non e' piu' una card ma una riga con la
    # sua disclosure (views.progetti); lo stato aperto/chiuso sta in un Set.
    prova("solo 'cartelle-viste' nasce chiusa: chiusiAlbero = new Set(['cartelle-viste'])",
          "const chiusiAlbero = new Set(['cartelle-viste'])" in sorgente, "")
    inizio = sorgente.index("views.progetti = async")
    corpo = sorgente[inizio:sorgente.index("DETTAGLI.progetti = async")]
    prova("il blocco del padre usa chiusiAlbero.has(p.key), non una chiusura per tutti",
          "chiusiAlbero.has(p.key)" in corpo, corpo[:300])
    prova("il markup dei figli non forza 'hidden' per tutti",
          'class="albero-figli" hidden>' not in corpo, corpo[:400])
    prova("il pulsante del padre usa il numero dei figli tradotto (progettiN) oppure la sola disclosure",
          "albero-toggle" in corpo, "")


CLASSI_CONCORDATE = (
    "prossimi", "prossimi-area", "prossimi-area-nome",
    "prossimi-riga", "prossimi-progetto", "prossimi-cosa", "prossimi-scadenza",
    "prossimi-vuoto",
    "albero-padre", "albero-figli", "chiusa",
    "cassetto-dopo", "cassetto-dopo-lista",
)


def _prova_classi(prova, sorgente):
    mancanti = [c for c in CLASSI_CONCORDATE if c not in sorgente]
    prova("le classi di Prossimi, dell'albero e del cassetto compaiono ancora nel JS",
          not mancanti, str(mancanti))


def _prova_oggi_aspetta_prossimi_prima_di_tornare(prova, sorgente, pagina):
    # Punto 7 del lotto: mai un segnaposto "carico..." per il solo pannello.
    # Statico: views.oggi passa da vistaPagina (web/pagina.js), che aspetta la
    # pagina PRIMA di disegnare; i prossimi passi arrivano dentro la stessa
    # risposta (plancia/api.py), quindi non possono mancare da soli.
    inizio = pagina.index("async function vistaPagina(")
    corpo = pagina[inizio:pagina.index("\n}", inizio)]
    pos_await = corpo.find("await api(indirizzoPagina(chiave))")
    pos_fetch = pagina.find("panelloProssimi(b.dati)")
    pos_return = corpo.find("return disegnaPagina()")
    prova("views.oggi aspetta la pagina, coi prossimi passi dentro, prima del return (niente 'carico...' di pannello)",
          "views.oggi = (param) => vistaPagina(" in sorgente
          and -1 < pos_await < pos_return and pos_fetch > -1,
          f"await={pos_await} fetch={pos_fetch} return={pos_return}")


def esegui(prova, radice) -> None:
    sorgente = _leggi(radice)
    pagina = (radice / "web" / "pagina.js").read_text(encoding="utf-8")
    _prova_chiavi_t(prova, sorgente)
    _prova_data_act(prova, sorgente)
    _prova_task_aperti_non_piu_titolo(prova, sorgente, pagina)
    _prova_classi(prova, sorgente)
    _prova_oggi_aspetta_prossimi_prima_di_tornare(prova, sorgente, pagina)
    _prova_albero_chiuso_solo_cartelle_viste(prova, sorgente)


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

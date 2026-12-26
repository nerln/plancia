"""Gli avvisi della macchina (plancia/avvisi_macchina.py): swap alto e orfani, una
notifica per episodio, decisa dal server gia' acceso."""


def esegui(prova):
    from plancia import avvisi_macchina as a

    GB = a.GB
    prova("swap: si legge da sysctl vm.swapusage",
          a.leggi_swap("total = 6144.00M  used = 5412.75M  free = 731.25M  (encrypted)")
          == int(5412.75 * 1024 * 1024)
          and a.leggi_swap("total = 0.00M  used = 0.00M  free = 0.00M") == 0
          and a.leggi_swap("") is None)

    e = a.Episodi(2)
    serie = [1.0, 2.5, 3.0, 2.2, 1.6, 1.4, 2.4, 2.6]
    avvisi = [e.swap(int(x * GB)) for x in serie]
    prova("swap: una notifica all'inizio dell'episodio, non a ogni lettura sopra la soglia",
          [bool(x) for x in avvisi] == [False, True, False, False, False, False, True, False],
          str([bool(x) for x in avvisi]))
    prova("swap: l'episodio finisce sotto i tre quarti della soglia (1,6 GB non basta, 1,4 si')",
          e.swap_alto is True)
    prova("swap: la notifica dice quanti GB",
          "2.5 GB" in (avvisi[1] or ("", ""))[1], str(avvisi[1]))
    prova("swap: una lettura fallita (None) non cambia niente",
          a.Episodi(2).swap(None) is None)

    e = a.Episodi(2)
    o1 = [{"strato": "orfani", "rss": 2 * 1024 ** 2}, {"strato": "orfani", "rss": 1024 ** 2}]
    sequenza = [[], o1, o1, o1[:1], [], o1]
    avvisi = [e.orfani(x) for x in sequenza]
    prova("orfani: una notifica quando compaiono, nessuna finche' restano, di nuovo dopo che "
          "sono spariti",
          [bool(x) for x in avvisi] == [False, True, False, False, False, True],
          str([bool(x) for x in avvisi]))
    prova("orfani: la notifica dice quanti e quanta memoria, e dove chiuderli",
          "2 processi orfani" in avvisi[1][1] and "3.0 MB" in avvisi[1][1]
          and "Macchina" in avvisi[1][1], avvisi[1][1])
    prova("orfani: faro assente o muto (None) non apre ne' chiude un episodio",
          a.Episodi().orfani(None) is None)

    mandate, sonde = [], []
    letture = iter([1 * GB, 3 * GB, 3 * GB, 3 * GB])

    def orfani_finti():
        sonde.append(1)
        return []

    a.ciclo(lambda t, x: mandate.append(t), a.Episodi(2), swap_fn=lambda: next(letture),
            orfani_fn=orfani_finti, giri=4, dormi=lambda s: None)
    prova("ciclo: su quattro giri, una notifica di swap e gli orfani letti un giro su tre",
          mandate == ["Plancia: la macchina usa lo swap"] and len(sonde) == 2,
          f"{mandate} sonde={len(sonde)}")

    def esplode():
        raise RuntimeError("sysctl rotto")

    a.ciclo(lambda *x: None, a.Episodi(2), swap_fn=esplode, orfani_fn=lambda: None,
            giri=2, dormi=lambda s: None)
    prova("ciclo: un'eccezione in una lettura non ferma il thread del server", True)
    prova("avvio: spento con avvisi_macchina false in config.json",
          a.avvia({"avvisi_macchina": False}) is False)

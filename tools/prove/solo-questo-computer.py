"""Il server risponde solo a chi lo chiama per nome da questo computer (26/12/2026).

Ascoltare su 127.0.0.1 ferma le altre macchine, non un sito aperto nel browser di questa:
se il suo nome comincia a puntare a 127.0.0.1, per il browser quella pagina e Plancia sono la
stessa cosa. Quel nome pero' resta scritto in `Host`. Qui, con un server vero:

1. con un `Host` di fuori ogni metodo e ogni rotta danno 403, senza token e senza dati;
2. con 127.0.0.1, localhost e [::1] alla porta giusta tutto funziona come prima;
3. una richiesta con l'`Origin` di un'altra pagina non scrive, neanche col token giusto;
4. senza `Host`, con due `Host` o con la porta di un altro programma: 403;
5. nessuna risposta si puo' mettere in un riquadro invisibile dentro un'altra pagina.
"""

import json
import socket
import threading


def esegui(prova):
    from plancia import api, config, store

    conn = store.connect()
    store.init_db(conn)
    store.migrate(conn)
    conn.close()
    token = config.get_token()
    srv = api._Server(("127.0.0.1", 0), api.Handler)
    porta = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    teste = []    # le intestazioni di ogni risposta

    def chiedi(metodo, percorso, host=(), corpo=None, **intestazioni):
        """Una richiesta scritta a mano: le librerie mettono da se' un `Host` giusto."""
        dati = json.dumps(corpo).encode() if corpo is not None else b""
        righe = [f"{metodo} {percorso} HTTP/1.1"] + [f"Host: {h}" for h in host]
        righe += [f"{k.replace('_', '-')}: {v}" for k, v in intestazioni.items()]
        righe += [f"Content-Length: {len(dati)}", "Connection: close", "", ""]
        with socket.create_connection(("127.0.0.1", porta), timeout=30) as s:
            s.sendall("\r\n".join(righe).encode() + dati)
            pezzi = []
            while True:
                p = s.recv(65536)
                if not p:
                    break
                pezzi.append(p)
        tutto = b"".join(pezzi).decode("utf-8", "replace")
        testa, _, sotto = tutto.partition("\r\n\r\n")
        teste.append(testa.lower())
        return int(testa.split(" ", 2)[1]), sotto

    def titoli():
        c = store.connect()
        try:
            return [r["title"] for r in c.execute("SELECT title FROM tasks")]
        finally:
            c.close()

    casa = f"127.0.0.1:{porta}"
    fuori = [f"sito.example:{porta}", "sito.example", f"127.0.0.1.sito.example:{porta}",
             f"localhost.sito.example:{porta}", f"sito.example@127.0.0.1:{porta}",
             f"0.0.0.0:{porta}", f"192.168.1.20:{porta}"]
    try:
        # ---- 1. un nome di fuori
        esiti = {(h, p): chiedi("GET", p, [h]) for h in fuori
                 for p in ("/", "/index.html", "/api/pagina", "/api/overview", "/app.js", "/sw.js")}
        prova("un Host di fuori riceve 403 su pagina, api e file",
              all(c == 403 for c, _ in esiti.values()),
              str({k: c for k, (c, _) in esiti.items() if c != 403})[:300])
        prova("...e non riceve ne' il token ne' altro che l'errore",
              all(token not in t and set(json.loads(t)) == {"errore"} for _, t in esiti.values()
                  if t.startswith("{")) and all(t.startswith("{") for _, t in esiti.values()))
        codici = {}
        for m, p in (("POST", "/api/tasks"), ("PATCH", "/api/pagina"), ("DELETE", "/api/tasks/1"),
                     ("POST", "/api/cantiere"), ("POST", "/api/pagina/voce")):
            codici[m, p] = chiedi(m, p, [fuori[0]], {"title": "scritta da fuori"},
                                  X_Plancia_Token=token, Content_Type="application/json")[0]
        prova("...e non scrive ne' lancia niente, neanche col token giusto",
              set(codici.values()) == {403} and "scritta da fuori" not in titoli(), str(codici))
        altri = {m: chiedi(m, "/", [fuori[0]])[0] for m in ("HEAD", "OPTIONS", "PUT", "TRACE")}
        prova("...con qualunque metodo", set(altri.values()) == {403}, str(altri))

        # ---- 2. i nomi di casa
        nomi = [casa, f"localhost:{porta}", f"[::1]:{porta}", f"LocalHost:{porta}"]
        buoni = {h: chiedi("GET", "/", [h]) for h in nomi}
        prova("127.0.0.1, localhost e [::1] alla porta giusta ricevono la pagina col token",
              all(c == 200 and token in t for c, t in buoni.values()),
              str({h: c for h, (c, _) in buoni.items()}))
        c, _ = chiedi("POST", "/api/tasks", [casa], {"title": "scritta da casa"},
                      X_Plancia_Token=token, Content_Type="application/json",
                      Origin=f"http://{casa}")
        prova("...e la dashboard scrive come prima", c == 200 and "scritta da casa" in titoli(), str(c))
        c, _ = chiedi("POST", "/api/tasks", [casa], {"title": "scritta dall'app"},
                      X_Plancia_Token=token, Content_Type="application/json")
        prova("...e anche l'app del Mac, che non manda Origin",
              c == 200 and "scritta dall'app" in titoli(), str(c))
        prova("...ma senza token no",
              chiedi("POST", "/api/tasks", [casa], {"title": "x"})[0] == 403)

        # ---- 3. la pagina di un altro
        estranee = ["http://sito.example", f"http://sito.example:{porta}", "null",
                    f"http://127.0.0.1:{porta + 1}", f"https://{casa}", f"http://localhost:{porta}"]
        codici = {o: chiedi("POST", "/api/tasks", [casa], {"title": "scritta da un'altra pagina"},
                            X_Plancia_Token=token, Content_Type="application/json", Origin=o)[0]
                  for o in estranee}
        prova("un Origin presente e diverso non scrive, neanche col token giusto",
              set(codici.values()) == {403} and "scritta da un'altra pagina" not in titoli(),
              str(codici))

        # ---- 4. quello che un browser non manda
        codici = [chiedi("GET", "/", h)[0] for h in
                  ([], [casa, fuori[0]], [f"127.0.0.1:{porta + 1}"], ["127.0.0.1"], [""])]
        prova("senza Host, con due Host o con un'altra porta: 403", set(codici) == {403}, str(codici))

        # ---- 5. dentro la pagina di un altro
        for p in ("/", "/app.js", "/sw.js", "/api/overview", "/non-esiste"):
            chiedi("GET", p, [casa])
        senza = [t.split("\r\n")[0] for t in teste if "\r\nx-frame-options: deny" not in t
                 or "\r\ncontent-security-policy: frame-ancestors 'none'" not in t]
        prova("nessuna risposta si lascia mettere in un riquadro da un altro sito",
              len(teste) > 60 and not senza, str(senza)[:300])
    finally:
        srv.shutdown()
        srv.server_close()

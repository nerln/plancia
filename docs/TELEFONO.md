# Plancia dal telefono: la strada proposta

Plancia ascolta solo su `127.0.0.1`: dal telefono oggi non si apre. Questa è la strada più
sicura fra quelle guardate. Non è attiva: si accende solo se lo decide chi usa il computer.

## Tailscale Serve

```bash
tailscale serve --bg 7773
```

Il computer pubblica la pagina **dentro la propria rete Tailscale e basta**, con HTTPS e un nome
come `https://<computer>.<rete>.ts.net`. Dal telefono, con Tailscale acceso, si apre quell'indirizzo.

- Niente porte aperte sul router e niente su internet. `tailscale funnel`, che invece pubblica a
  tutti, non va mai usato qui.
- Plancia continua ad ascoltare solo su `127.0.0.1`: è Tailscale, sullo stesso computer, a passarle
  le richieste. Spento Tailscale, non resta niente di aperto.
- Si spegne con `tailscale serve --https=443 off`.

## Che cosa serve in Plancia prima di accenderla

Plancia risponde solo a chi la chiama `127.0.0.1` o `localhost` da questo computer: una
richiesta con il nome Tailscale riceve 403. E chi carica la pagina riceve il token delle
scritture, quindi dietro Tailscale ogni dispositivo della rete potrebbe scrivere. Prima di
accendere servono tre cose piccole, con le loro prove:

1. una chiave in config.json con il nome Tailscale di questo computer, vuota di serie, che si
   aggiunge ai nomi ammessi;
2. una chiave `accessi` con gli indirizzi mail ammessi: Tailscale li mette nell'intestazione
   `Tailscale-User-Login` di ogni richiesta, e una richiesta passata da lì senza un nome
   ammesso riceve 403;
3. dal telefono solo la pagina: leggere, rispondere, aggiungere un'idea. Lanciare agenti e
   cambiare le impostazioni resta al computer.

## Le strade scartate

- **Ascoltare su `0.0.0.0`:** chiunque sulla stessa rete Wi-Fi vedrebbe tutto, senza cifratura.
- **Una copia online della pagina:** il lavoro di chi usa Plancia uscirebbe dal suo computer, e
  invecchierebbe fra un aggiornamento e l'altro.
- **Tailscale Funnel o un tunnel pubblico:** mette la pagina su internet.

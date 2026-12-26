/* La pagina del giorno, della settimana e di un progetto (plancia/pagina.py).
 *
 * Si carica prima di app.js e ne usa le funzioni (api, esc, T, toast...) quando la
 * vista si disegna. Il server manda i blocchi in ordine; qui ognuno diventa una
 * sezione. Niente di quello che c'e' qui chiama un modello: lo fanno solo «Scrivilo
 * adesso» e «Falla ripartire adesso», che lo dicono. */

const PAROLE = {
  it: {
    oggi: 'Oggi', settimana: 'Settimana', modifica: 'Modifica la pagina', leggi: 'Leggi',
    una_oggi: 'La cosa di oggi', una_cosa: 'La cosa di adesso', apri: 'Apri',
    niente_una: 'Niente di urgente', niente_una_p: 'Nessuna scadenza vicina e nessuna domanda che ti aspetta.',
    decisioni: 'Decisioni', dec_1: 'Una decisione', dec_n: '{n} decisioni',
    dec_0: 'Niente da decidere', dec_0p: 'Le domande dei tuoi agenti arrivano qui, una alla volta.',
    dec_fatte: 'Hai deciso tutto', di: '{i} di {n}', prima: 'Precedente', dopo: 'Successiva',
    chiede: 'chiede {a}', se_si: 'Se dici sì:', conferma: 'Prima di farlo te lo richiede in chat.',
    con_frase: 'Nel messaggio c’è anche: «{f}»',
    si: 'Sì', no: 'No', cambia: 'Cambia', cosa_cambio: 'Che cosa cambio?', manda: 'Manda', lascia: 'Lascia stare',
    a_subito: 'La risposta arriva subito in «{chat}».', a_subito_: 'La risposta arriva subito nella chat che ha chiesto.',
    a_prossimo: '«{chat}» la legge al prossimo messaggio.', a_prossimo_: 'La chat che ha chiesto la legge al prossimo messaggio.',
    a_riapre: '«{chat}» è chiusa: la trova quando la riapri.', a_riapre_: 'La chat che ha chiesto è chiusa: la trova quando la riapri.',
    a_casella: 'La risposta arriva nella casella «{chat}».', a_codex: 'Codex la legge la prossima volta che apre Plancia.',
    a_copia: 'Non so quale chat ha chiesto: dopo copi la frase e la incolli tu.',
    r_si: 'Sì a «{t}»', r_no: 'No a «{t}»', r_cambia: '«{t}» da cambiare', annulla: 'Annulla',
    parte: 'parte fra {s} s', in_partenza: 'sta partendo', consegnata: 'consegnata', in_attesa: 'la trova appena torna',
    da_copiare: 'da incollare', copia: 'Copia la frase', copiata: 'Copiata', riparti: 'Falla ripartire adesso',
    riparti_t: 'Riapre quella chat in background e usa crediti', ripartita: 'La chat è ripartita con la tua risposta',
    altre: 'Mostra le altre {n}',
    da_provare: 'Da provare', fatto: 'Fatto', scadenze: 'Scadenze', scad_0: 'Niente nei prossimi {n} giorni.',
    vecchie_1: 'Un task è scaduto da più di due settimane: rivedilo', vecchie_n: '{n} task scaduti da più di due settimane: rivedili',
    mosse: 'Si è mosso', mosse_24: 'Si è mosso nelle ultime 24 ore', mosse_g: 'Si è mosso in {n} giorni',
    mosse_0: 'Ancora niente.', consumi: 'Consumi', cons_token: '{n} di token scritti in sette giorni, {o} oggi',
    cons_0: 'Nessun token contato negli ultimi sette giorni.', spesi: 'spesi', restano: 'ancora da usare', riserva: 'di riserva',
    limite: 'limite di oggi', fino: 'Fino a {f}.', per_chat: 'Quanto può spendere ogni chat', chat_senza: 'Chat senza titolo',
    idee: 'Idee', idea_ph: "Un'idea, anche a metà", aggiungi: 'Aggiungi', adesso: 'Vale adesso', poi: 'Buona, ma dopo',
    lascia_andare: 'Lasciala andare', togli: 'Togli', da_riprendere: 'Da riprendere', proposte: 'Suggerimenti',
    chiedi: 'Chiedi', chiedi_ph: 'Chiedi qualcosa sul tuo lavoro', chiedi_p: 'Risponde Claude, usa crediti.',
    riassunto: 'Riassunto', scritto_da: 'Scritto da {a} alle {o}', scrivilo: 'Scrivilo adesso', scrivo: 'Scrivo…',
    piede_spento: 'Questa pagina viene tutta dai tuoi dati: nessun modello, nessun credito.',
    piede_acceso: 'I riepiloghi sono accesi: tre frasi le scrive {m}.',
    rie_t: 'Riepiloghi', spento: 'Spento', acceso: 'Acceso',
    rie_p: 'Scadenze, decisioni, consumi e che cosa si è mosso vengono dai tuoi dati: non costano niente e restano anche da spento. Acceso, un modello scrive tre frasi: la cosa di oggi, il perché e il riassunto.',
    rie_modello: 'Chi scrive', rie_quando: 'Quando', q_mano: 'Solo quando lo chiedo', q_giorno: 'Una volta al giorno',
    q_cambiamento: 'Quando cambia qualcosa', rie_mai: 'Non ne ha ancora scritto nessuno.',
    rie_ultimo: 'L’ultimo: {t} token, {d} a listino, {q}.', rie_male: 'L’ultimo non è riuscito: {e}',
    rie_sett: 'In sette giorni: {v}, {d} a listino.', volta: 'una volta', volte: '{n} volte',
    rie_login: 'Claude non è collegato. Apri il terminale e scrivi: claude auth login',
    ed_t: 'I blocchi della pagina', ed_p: 'Accendi quelli che ti servono e mettili in ordine. Vale per questa pagina.',
    ed_su: 'Su', ed_giu: 'Giù', ed_salva: 'Salva', ed_serie: 'Torna ai blocchi di partenza', ed_esporta: 'Esporta',
    ed_importa: 'Importa', ed_fatto: 'Pagina aggiornata', b_testo: 'Riassunto e note', b_prossimi: 'Da riprendere',
    b_proposte: 'Suggerimenti', b_una_cosa: 'La cosa di oggi', torna: 'Torna al progetto', pagina_progetto: 'Pagina del progetto',
    commit_1: '1 commit', scritto_a_mano: 'scritto da {a}', ieri: 'ieri',
  },
  en: {
    oggi: 'Today', settimana: 'Week', modifica: 'Edit the page', leggi: 'Read aloud',
    una_oggi: "Today's one thing", una_cosa: 'The one thing now', apri: 'Open',
    niente_una: 'Nothing urgent', niente_una_p: 'No deadline nearby and no question waiting for you.',
    decisioni: 'Decisions', dec_1: 'One decision', dec_n: '{n} decisions',
    dec_0: 'Nothing to decide', dec_0p: 'Questions from your agents show up here, one at a time.',
    dec_fatte: 'All decided', di: '{i} of {n}', prima: 'Previous', dopo: 'Next',
    chiede: 'asked by {a}', se_si: 'If you say yes:', conferma: 'It will ask you again in chat before doing it.',
    con_frase: 'The message also says: “{f}”',
    si: 'Yes', no: 'No', cambia: 'Change it', cosa_cambio: 'What should change?', manda: 'Send', lascia: 'Never mind',
    a_subito: 'The answer reaches “{chat}” right away.', a_subito_: 'The answer reaches the chat that asked right away.',
    a_prossimo: '“{chat}” reads it at its next message.', a_prossimo_: 'The chat that asked reads it at its next message.',
    a_riapre: '“{chat}” is closed: it finds the answer when you reopen it.', a_riapre_: 'The chat that asked is closed: it finds the answer when you reopen it.',
    a_casella: 'The answer goes to the “{chat}” mailbox.', a_codex: 'Codex reads it the next time it opens Plancia.',
    a_copia: 'I do not know which chat asked: you copy the sentence and paste it yourself.',
    r_si: 'Yes to “{t}”', r_no: 'No to “{t}”', r_cambia: '“{t}” needs a change', annulla: 'Undo',
    parte: 'leaves in {s} s', in_partenza: 'leaving', consegnata: 'delivered', in_attesa: 'waiting for the chat to come back',
    da_copiare: 'to paste', copia: 'Copy the sentence', copiata: 'Copied', riparti: 'Restart it now',
    riparti_t: 'Reopens that chat in the background and uses credits', ripartita: 'The chat restarted with your answer',
    altre: 'Show the other {n}',
    da_provare: 'To try', fatto: 'Done', scadenze: 'Deadlines', scad_0: 'Nothing in the next {n} days.',
    vecchie_1: 'One task is more than two weeks overdue: review it', vecchie_n: '{n} tasks are more than two weeks overdue: review them',
    mosse: 'What moved', mosse_24: 'What moved in the last 24 hours', mosse_g: 'What moved in {n} days',
    mosse_0: 'Nothing yet.', consumi: 'Usage', cons_token: '{n} tokens written in seven days, {o} today',
    cons_0: 'No tokens counted in the last seven days.', spesi: 'spent', restano: 'left to use', riserva: 'in reserve',
    limite: "today's limit", fino: 'Until {f}.', per_chat: 'What each chat can spend', chat_senza: 'Untitled chat',
    idee: 'Ideas', idea_ph: 'An idea, even half of one', aggiungi: 'Add', adesso: 'Worth it now', poi: 'Good, but later',
    lascia_andare: 'Let it go', togli: 'Remove', da_riprendere: 'Pick up again', proposte: 'Suggestions',
    chiedi: 'Ask', chiedi_ph: 'Ask something about your work', chiedi_p: 'Claude answers, it uses credits.',
    riassunto: 'Summary', scritto_da: 'Written by {a} at {o}', scrivilo: 'Write it now', scrivo: 'Writing…',
    piede_spento: 'This whole page comes from your data: no model, no credits.',
    piede_acceso: 'Summaries are on: {m} writes three sentences.',
    rie_t: 'Summaries', spento: 'Off', acceso: 'On',
    rie_p: 'Deadlines, decisions, usage and what moved come from your data: they cost nothing and stay when this is off. When on, a model writes three sentences: the one thing, why, and the summary.',
    rie_modello: 'Who writes', rie_quando: 'When', q_mano: 'Only when I ask', q_giorno: 'Once a day',
    q_cambiamento: 'When something changes', rie_mai: 'None written yet.',
    rie_ultimo: 'Last one: {t} tokens, {d} at list price, {q}.', rie_male: 'The last one failed: {e}',
    rie_sett: 'In seven days: {v}, {d} at list price.', volta: 'once', volte: '{n} times',
    rie_login: 'Claude is not signed in. Open a terminal and type: claude auth login',
    ed_t: 'Blocks on this page', ed_p: 'Turn on the ones you need and put them in order. This applies to this page.',
    ed_su: 'Up', ed_giu: 'Down', ed_salva: 'Save', ed_serie: 'Back to the starting blocks', ed_esporta: 'Export',
    ed_importa: 'Import', ed_fatto: 'Page updated', b_testo: 'Summary and notes', b_prossimi: 'Pick up again',
    b_proposte: 'Suggestions', b_una_cosa: 'The one thing', torna: 'Back to the project', pagina_progetto: 'Project page',
    commit_1: '1 commit', scritto_a_mano: 'written by {a}', ieri: 'yesterday',
  },
};
const P = (k, vals) => {
  const s = (PAROLE[UILANG] || PAROLE.it)[k] ?? k;
  return vals ? s.replace(/\{(\w+)\}/g, (_, n) => vals[n] ?? '') : s;
};

const PAG = { dati: null, chiave: 'oggi', indice: 0, nota: false, timer: null, chiusura: {} };

/* ---------------------------------------------------------------- numeri e ore */
const dollari = (n) => (n == null ? '–' : (n < 0.1 ? n.toFixed(4) : n.toFixed(2)).replace('.', UILANG === 'en' ? '.' : ',') + ' $');
const punti = (n) => (Math.round((+n || 0) * 10) / 10).toLocaleString(LOC());
const token = (n) => (n >= 1e6 ? (n / 1e6).toLocaleString(LOC(), { maximumFractionDigits: 1 }) + (UILANG === 'en' ? 'M' : ' milioni')
  : n >= 1000 ? Math.round(n / 1000).toLocaleString(LOC()) + (UILANG === 'en' ? 'k' : ' mila') : String(n || 0));

/* Una fine scritta come data tecnica si legge come la direbbe una persona. */
function quandoFine(s) {
  const d = /^\d{4}-\d\d-\d\d/.test(s) ? new Date(s.length === 10 ? s + 'T12:00' : s) : null;
  if (!d || isNaN(d)) return s;
  return d.toLocaleDateString(LOC(), { weekday: 'long', day: 'numeric', month: 'long' }) + (s.length > 10 ? ', ' + oraCorta(d) : '');
}

/* L'ora se e' di oggi, "ieri", o il giorno: una colonna sola che si legge in fretta. */
function quandoMossa(ts) {
  const d = new Date(ts), ora = new Date();
  if (d.toDateString() === ora.toDateString()) return oraCorta(ts);
  const ieri = new Date(ora); ieri.setDate(ora.getDate() - 1);
  if (d.toDateString() === ieri.toDateString()) return P('ieri');
  return d.toLocaleDateString(LOC(), { weekday: 'short', day: 'numeric' });
}

/* ---------------------------------------------------------------- i blocchi */
const sezione = (tipo, titolo, corpo, extra = '') => `
  <section class="p-sez" data-blocco="${tipo}"><header class="p-testa"><h2>${titolo}</h2>${extra}</header>${corpo}</section>`;

const DISEGNA = {
  una_cosa(b, d) {
    const v = b.voci[0];
    const testo = d.blocchi.find((x) => x.tipo === 'testo');
    const scritto = testo && testo.fonte === 'modello' ? testo.voci[testo.voci.length - 1] : null;
    const vai = v && (indirizzo(v.url) ? `<a class="btn" href="${esc(v.url)}" target="_blank" rel="noopener">${P('apri')}</a>`
      : v.task ? `<a class="btn" href="#/lavagna/${v.task}">${P('apri')}</a>`
      : v.progetto ? `<a class="btn" href="#/progetti/${encodeURIComponent(v.progetto)}">${P('apri')}</a>` : '');
    const acceso = d.riepiloghi.acceso;
    return `
    <section class="p-una" data-blocco="una_cosa">
      <h2>${P(d.pagina === 'oggi' ? 'una_oggi' : 'una_cosa')}</h2>
      <p class="p-una-cosa">${esc(v ? v.titolo : P('niente_una'))}</p>
      <p class="p-perche">${esc(v ? v.perche || v.testo || '' : P('niente_una_p'))}</p>
      ${scritto ? `<p class="p-riassunto">${esc(scritto.testo)}</p>
        <p class="p-nota">${P('scritto_da', { a: esc(scritto.autore), o: oraCorta(scritto.scritta) })}</p>` : ''}
      <div class="p-azioni">${vai || ''}
        <button class="ghost" data-pag="leggi"><span id="speak-icona">▶</span><span id="speak-testo">${P('leggi')}</span></button>
        ${acceso && d.pagina === 'oggi' ? `<button class="ghost" data-pag="scrivi-adesso">${P('scrivilo')}</button>` : ''}
      </div>
    </section>`;
  },

  testo(b) {
    // il riassunto del modello sta gia' sotto la cosa di oggi: qui le note scritte
    const note = b.voci.filter((v) => v.chiave !== 'riepilogo');
    if (!note.length) return '';
    return sezione('testo', b.titolo ? esc(b.titolo) : P('riassunto'), `<div class="gruppo">${note.map((v) => `
      <div class="riga p-testo"><div class="txt">${v.titolo ? `<div class="t"><b>${esc(v.titolo)}</b></div>` : ''}
        <div class="p-prosa">${esc(v.testo)}</div>
        <div class="s">${P('scritto_a_mano', { a: esc(v.autore) })}, ${quandoMossa(v.scritta)}</div></div></div>`).join('')}</div>`);
  },

  decisioni(b) {
    const n = b.voci.length;
    PAG.indice = Math.max(0, Math.min(PAG.indice, n - 1));
    const titolo = n === 1 ? P('dec_1') : n ? P('dec_n', { n }) : b.risposte.length ? P('dec_fatte') : P('dec_0');
    const passi = n > 1 ? `<div class="p-passi">
      <button class="icona-btn" data-pag="passo" data-n="-1" aria-label="${P('prima')}"${PAG.indice ? '' : ' disabled'}><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M14.5 6L8.5 12l6 6"/></svg></button>
      <span class="num">${P('di', { i: PAG.indice + 1, n })}</span>
      <button class="icona-btn" data-pag="passo" data-n="1" aria-label="${P('dopo')}"${PAG.indice < n - 1 ? '' : ' disabled'}><svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 6l6 6-6 6"/></svg></button></div>` : '';
    const corpo = n ? carta(b.voci[PAG.indice])
      : b.risposte.length ? '' : `<div class="gruppo"><p class="p-vuoto">${P('dec_0p')}</p></div>`;
    return sezione('decisioni', titolo, corpo + esiti(b.risposte), passi);
  },

  da_provare(b) {
    if (!b.voci.length) return '';
    return sezione('da_provare', b.titolo ? esc(b.titolo) : P('da_provare'), `<div class="gruppo">${b.voci.map((v) => `
      <div class="riga p-prova">
        ${v.immagine ? `<a class="p-mini" href="${v.immagine}"><img src="${v.immagine}" alt="${esc(v.alt || '')}" loading="lazy"></a>` : ''}
        <div class="txt"><div class="t">${esc(v.titolo)}</div>${v.perche || v.testo ? `<div class="s">${esc(v.perche || v.testo)}</div>` : ''}</div>
        <div class="side">${indirizzo(v.url) ? `<a class="btn" href="${esc(v.url)}" target="_blank" rel="noopener">${P('apri')}</a>` : ''}
          <button class="cerchio" data-pag="fatta" data-id="${v.id}" aria-label="${P('fatto')}: ${esc(v.titolo)}" title="${P('fatto')}"></button></div>
      </div>`).join('')}</div>`);
  },

  scadenze(b) {
    const righe = b.voci.map((v) => `
      <${v.task ? `a href="#/lavagna/${v.task}"` : indirizzo(v.url) ? `a href="${esc(v.url)}" target="_blank" rel="noopener"` : 'div'} class="riga p-scad${v.ritardo ? ' ritardo' : ''}">
        <span class="p-data"><b>${+v.quando.slice(8, 10)}</b>${esc(new Date(v.quando + 'T12:00').toLocaleDateString(LOC(), { month: 'short' }).replace('.', ''))}</span>
        <div class="txt"><div class="t">${esc(v.titolo)}</div>
          <div class="s">${esc(cap(v.detta))}${v.progetto_nome ? ' · ' + esc(v.progetto_nome) : ''}</div></div>
      </${v.task || indirizzo(v.url) ? 'a' : 'div'}>`).join('');
    return sezione('scadenze', b.titolo ? esc(b.titolo) : P('scadenze'), `<div class="gruppo">${
      righe || `<p class="p-vuoto">${P('scad_0', { n: b.giorni })}</p>`}</div>`);
  },

  mosse(b, d) {
    const TETTO = d.modello === 'settimana' ? 16 : 12, giorni = Math.round(b.ore / 24);
    const righe = b.voci.map((v, i) => {
      const dove = v.task ? `#/lavagna/${v.task}` : v.progetto ? `#/progetti/${encodeURIComponent(v.progetto)}` : indirizzo(v.url);
      const sotto = [v.progetto_nome && v.progetto_nome !== v.titolo ? v.progetto_nome : '', v.dettaglio,
        v.tipo === 'scritta' ? v.autore : ''].filter(Boolean).map(esc).join(' · ');
      return `<${dove ? `a href="${esc(dove)}"` : 'div'} class="riga p-mossa"${i >= TETTO ? ' hidden data-extra' : ''}>
        <time class="num" datetime="${esc(v.ts)}">${quandoMossa(v.ts)}</time>
        <div class="txt"><div class="t">${esc(v.titolo)}</div>${sotto ? `<div class="s">${sotto}</div>` : ''}</div></${dove ? 'a' : 'div'}>`;
    }).join('');
    return sezione('mosse', b.titolo ? esc(b.titolo) : b.ore === 24 ? P('mosse_24') : P('mosse_g', { n: giorni }),
      `<div class="gruppo">${righe || `<p class="p-vuoto">${P('mosse_0')}</p>`}${altreRighe(b.voci.length - TETTO)}</div>`);
  },

  consumi(b) {
    const s = b.voci[0], max = Math.max(1, ...b.giorni.map((g) => g.token));
    const settimana = b.totale ? `
      <div class="p-cons"><p class="p-conto">${P('cons_token', { n: token(b.totale), o: token(b.oggi) })}</p>
        <div class="p-giorni" role="img" aria-label="${esc(P('cons_token', { n: token(b.totale), o: token(b.oggi) }))}">${b.giorni.map((g) => `
          <span title="${esc(dataBreve(g.giorno))}: ${esc(token(g.token))}"><i style="height:${Math.max(3, g.token / max * 100)}%"></i>
            <em>${esc(new Date(g.giorno + 'T12:00').toLocaleDateString(LOC(), { weekday: 'narrow' }))}</em></span>`).join('')}</div>
        ${b.chat.slice(0, 5).map((c) => `<div class="p-quota"><span class="truncate">${esc(c.titolo || P('chat_senza'))}</span>
          <span class="p-barra"><i style="width:${Math.max(2, c.token / b.chat[0].token * 100)}%"></i></span><em class="num">${token(c.token)}</em></div>`).join('')}
      </div>` : s ? '' : `<p class="p-vuoto">${P('cons_0')}</p>`;
    return sezione('consumi', b.titolo ? esc(b.titolo) : P('consumi'), `<div class="gruppo">${s ? quota(s) : ''}${settimana}</div>`);
  },

  idee(b) {
    const V = { adesso: 'adesso', dopo: 'poi', lascia: 'lascia_andare' };
    return sezione('idee', b.titolo ? esc(b.titolo) : P('idee'), `<div class="gruppo">
      <form class="p-aggiungi" data-pagform="idea"><input type="text" name="titolo" maxlength="140" placeholder="${P('idea_ph')}" aria-label="${P('idea_ph')}" autocomplete="off">
        <button class="btn" type="submit">${P('aggiungi')}</button></form>
      ${b.voci.map((v) => `<div class="riga p-idea"><div class="txt"><div class="t">${esc(v.titolo)}</div>
        ${v.verdetto ? `<div class="s"><b>${V[v.verdetto] ? P(V[v.verdetto]) : esc(v.verdetto)}</b>${v.perche ? ' · ' + esc(v.perche) : ''}</div>` : ''}
        ${Object.entries(v.pesi || {}).map(([k, n]) => `<div class="p-quota"><span>${esc(k)}</span>
          <span class="p-barra"><i style="width:${Math.max(3, n / 3 * 100)}%"></i></span></div>`).join('')}</div>
        <div class="side"><button class="mini" data-pag="togli" data-id="${v.id}">${P('togli')}</button></div></div>`).join('')}</div>`);
  },

  // Quello che e' rimasto indietro sta chiuso in fondo: c'e', ma non pesa sulla giornata.
  prossimi(b, d) {
    const s = d.blocchi.find((x) => x.tipo === 'scadenze'), n = s ? s.vecchie : 0;
    const righe = b.dati && (b.dati.aree.length || b.dati.senza_area.length) ? panelloProssimi(b.dati) : '';
    return righe || n ? chiusa('prossimi', b.titolo ? esc(b.titolo) : P('da_riprendere'), `${n ? `<div class="gruppo p-vecchie">
      <a class="altri" href="#/lavagna">${n === 1 ? P('vecchie_1') : P('vecchie_n', { n })}</a></div>` : ''}${righe}`) : '';
  },

  proposte(b) {
    return b.voci.length ? chiusa('proposte', b.titolo ? esc(b.titolo) : P('proposte'),
      `<div class="gruppo">${b.voci.map(rigaProposta).join('')}</div>`) : '';
  },
};

const chiusa = (tipo, titolo, corpo) => `
  <section class="p-sez" data-blocco="${tipo}"><details class="p-chiusa"><summary><h2>${titolo}</h2></summary>${corpo}</details></section>`;

const altreRighe = (n) => (n > 0 ? `<button class="altri" type="button" data-pag="altre">${P('altre', { n })}</button>` : '');

function dove(v) {
  const x = v.destino || { come: 'copia' };
  if (x.come === 'copia' || x.come === 'codex') return P('a_' + x.come);
  return x.chat ? P('a_' + x.come, { chat: esc(x.chat) }) : P('a_' + x.come + '_');
}

function carta(v) {
  return `
  <article class="p-carta${v.immagine ? ' con-foto' : ''}" data-voce="${v.id}">
    ${v.immagine ? `<a class="p-foto" href="${v.immagine}"><img src="${v.immagine}" alt="${esc(v.alt || '')}"></a>` : ''}
    <div class="p-carta-testo">
      <p class="p-dove">${[v.titolo !== v.domanda && esc(v.titolo), v.autore && P('chiede', { a: esc(v.autore) })].filter(Boolean).join(' · ')}</p>
      <h3>${esc(v.domanda)}</h3>
      ${v.perche ? `<p>${esc(v.perche)}</p>` : ''}
      <p><b>${P('se_si')}</b> ${esc(v.se_si)}${v.conferma ? ' ' + P('conferma') : ''}</p>
      ${v.frase && v.frase !== v.se_si ? `<p>${P('con_frase', { f: esc(v.frase) })}</p>` : ''}
      <p class="p-dove">${dove(v)}${v.progetto_nome ? ' · ' + esc(v.progetto_nome) : ''}</p>
      ${PAG.nota ? `<form class="p-cambia" data-pagform="cambia" data-id="${v.id}">
        <label for="p-nota">${P('cosa_cambio')}</label><textarea id="p-nota" name="nota" maxlength="1000" rows="3"></textarea>
        <div class="p-tasti due"><button class="primary" type="submit">${P('manda')}</button>
          <button class="btn" type="button" data-pag="lascia">${P('lascia')}</button></div></form>`
      : `<div class="p-tasti"><button class="primary" data-pag="rispondi" data-r="si" data-id="${v.id}">${P('si')}</button>
        <button class="btn" data-pag="rispondi" data-r="no" data-id="${v.id}">${P('no')}</button>
        <button class="btn" data-pag="cambia">${P('cambia')}</button></div>`}
    </div>
  </article>`;
}

/* Le risposte di oggi: dov'e' arrivata ognuna, e come tornare indietro. */
function esiti(risposte) {
  if (!risposte.length) return '';
  return `<div class="gruppo p-esiti" aria-live="polite">${risposte.map((v, i) => {
    const resta = Math.ceil(((PAG.chiusura[v.id] || 0) - Date.now()) / 1000);
    const stato = v.recapito === 'in partenza' || v.recapito === 'parte'
      ? (resta > 0 ? P('parte', { s: resta }) : P('in_partenza'))
      : { consegnata: P('consegnata'), 'in attesa': P('in_attesa'), 'da copiare': P('da_copiare') }[v.recapito] || '';
    return `<div class="riga"${i >= 3 ? ' hidden data-extra' : ''}><div class="txt"><div class="t">${P('r_' + v.stato, { t: esc(v.titolo) })}</div>
      <div class="s">${[stato, v.nota && esc(v.nota)].filter(Boolean).join(' · ')}</div></div>
      <div class="side">${v.recapito === 'da copiare' && v.stato === 'si' ? `<button class="mini" data-pag="copia" data-testo="${esc(v.frase || v.domanda + ' ' + P('si'))}">${P('copia')}</button>` : ''}
        ${v.recapito === 'in attesa' ? `<button class="mini" data-pag="riparti" data-id="${v.id}" title="${P('riparti_t')}">${P('riparti')}</button>` : ''}
        <button class="mini" data-pag="annulla" data-id="${v.id}">${P('annulla')}</button></div></div>`;
  }).join('')}${altreRighe(risposte.length - 3)}</div>`;
}

/* La ripartizione scritta: spesi, da usare, riserva e il limite di oggi, su una barra. */
function quota(s) {
  const tot = s.totale || 100, pc = (n) => Math.max(0, Math.min(100, (n || 0) / tot * 100));
  const resto = Math.max(0, tot - (s.spesi || 0) - (s.riserva || 0));
  const voce = (classe, n, testo) => (n == null ? '' : `<span class="${classe}"><b class="num">${punti(n)}</b> ${testo}</span>`);
  return `<div class="p-cons">
    <div class="p-credito" role="img" aria-label="${P('spesi')} ${punti(s.spesi)}, ${P('restano')} ${punti(resto)}">
      <i class="speso" style="width:${pc(s.spesi)}%"></i><i class="riserva" style="width:${pc(s.riserva)}%"></i>
      ${s.limite != null ? `<i class="limite" style="left:${pc(s.limite)}%"></i>` : ''}</div>
    <div class="p-legenda">${voce('speso', s.spesi, P('spesi'))}${voce('resto', resto, P('restano'))}${voce('riserva', s.riserva, P('riserva'))}${voce('limite', s.limite, P('limite'))}</div>
    ${s.fine || s.testo || s.nota ? `<p class="s">${[s.fine && P('fino', { f: esc(quandoFine(s.fine)) }), esc(s.testo || s.nota || '')].filter(Boolean).join(' ')}</p>` : ''}
    ${s.parti && s.parti.length ? `<details><summary>${P('per_chat')}</summary>${s.parti.map((x) => `
      <div class="p-quota"><span class="truncate">${esc(x.nome)}</span><span class="p-barra"><i class="${x.tetto && x.spesi >= x.tetto ? 'pieno' : ''}" style="width:${x.tetto ? Math.min(100, x.spesi / x.tetto * 100) : 0}%"></i></span>
        <em class="num">${punti(x.spesi)}/${punti(x.tetto)}</em></div>`).join('')}</details>` : ''}
  </div>`;
}

/* ---------------------------------------------------------------- la vista */
/* Su uno schermo largo le cose da fare stanno nella colonna grande e quelle da sapere
   in quella accanto; su uno stretto tornano nell'ordine della pagina (`order`). Nella
   settimana quello che si e' mosso e' il contenuto, non il contorno. */
const DI_LATO = { giornata: ['scadenze', 'mosse'], progetto: ['scadenze', 'mosse'], settimana: ['scadenze', 'consumi'] };

const indirizzoPagina = (chiave) => '/api/pagina?p=' + encodeURIComponent(chiave) + '&lang=' + UILANG;

async function vistaPagina(chiave) {
  const d = await api(indirizzoPagina(chiave));
  if (PAG.chiave !== chiave) { PAG.indice = 0; PAG.nota = false; }
  Object.assign(PAG, { dati: d, chiave });
  return disegnaPagina();
}

/* L'ultima pagina composta oggi, che il server tiene pronta: si vede subito mentre
   quella nuova si prepara. "" se non c'e'. */
async function ultimaPagina(chiave) {
  try {
    const d = await api(indirizzoPagina(chiave) + '&subito=1');
    if (!d) return '';
    Object.assign(PAG, { dati: d, chiave });
    return disegnaPagina();
  } catch (e) { return ''; }
}

function disegnaPagina() {
  const d = PAG.dati, prima = [], grande = [], lato = [], diLato = DI_LATO[d.modello] || DI_LATO.giornata;
  d.blocchi.forEach((b, i) => {
    if (b.tipo === 'una_cosa') { prima.push(DISEGNA.una_cosa(b, d)); return; }
    const html = DISEGNA[b.tipo](b, d);
    if (html) (diLato.includes(b.tipo) ? lato : grande).push(html.replace('<section ', `<section style="order:${i * 2}" `));
  });
  if (d.pagina === 'oggi') grande.push(chiediQui(d.blocchi.findIndex((b) => b.tipo === 'prossimi')));
  const progetto = d.progetto;
  return `
  <div class="view-tools p-barra-vista">
    ${progetto ? `<a class="ghost" href="#/progetti/${encodeURIComponent(progetto)}">${P('torna')}</a>` : `
    <div class="seg" role="group" aria-label="${P('oggi')}">${['oggi', 'settimana'].map((k) =>
      `<button class="${d.pagina === k ? 'on' : ''}" data-goto="${k === 'oggi' ? 'oggi' : 'oggi/settimana'}">${P(k)}</button>`).join('')}</div>`}
    <span class="spacer"></span>
    <button class="ghost" data-pag="modifica">${P('modifica')}</button>
  </div>
  <div class="pagina">
    ${prima.join('')}
    <div class="p-griglia${grande.length && lato.length ? '' : ' sola'}"><div class="p-col">${grande.join('')}</div><div class="p-col">${lato.join('')}</div></div>
    <p class="p-piede">${d.riepiloghi.acceso ? P('piede_acceso', { m: cap(d.riepiloghi.modello) }) : P('piede_spento')}</p>
  </div>`;
}

/* Prima di quello che sta chiuso in fondo, se c'e'. */
const chiediQui = (prima) => `
  <section class="p-sez" style="order:${prima < 0 ? 99 : prima * 2 - 1}"><header class="p-testa"><h2>${P('chiedi')}</h2><span class="s">${P('chiedi_p')}</span></header>
    <form data-form="chiedi" class="chiedi-form"><input type="text" name="domanda" placeholder="${P('chiedi_ph')}" aria-label="${P('chiedi_ph')}" autocomplete="off">
      <button class="btn" type="submit">${P('chiedi')}</button></form>
    <div id="qa-bolle">${((state.recap || {}).qa || []).map((b) => `<div class="bolla ${b.mia ? 'mia' : 'sua'}">${esc(b.testo)}</div>`).join('')}</div></section>`;

/* Ridisegna un blocco solo: rispondere a una carta non deve spostare il resto. */
function ridisegna(tipo) {
  const el = $(`.pagina [data-blocco="${tipo}"]`), b = PAG.dati.blocchi.find((x) => x.tipo === tipo);
  if (!el || !b) return;
  const ordine = el.style.order;
  el.outerHTML = DISEGNA[tipo](b, PAG.dati);
  const nuovo = $(`.pagina [data-blocco="${tipo}"]`);
  if (nuovo) nuovo.style.order = ordine;
}

const bloccoDi = (tipo) => PAG.dati.blocchi.find((b) => b.tipo === tipo);

/* La carta reagisce al tocco, non alla risposta del server: se il server poi dice di
   no, torna com'era e si dice perche'. */
async function rispondiCarta(id, risposta, nota) {
  const b = bloccoDi('decisioni'), prima = b.voci.find((x) => x.id === id);
  if (!prima) return;
  const metti = (v) => {
    b.voci = b.voci.filter((x) => x.id !== id);
    b.risposte = [v, ...b.risposte.filter((x) => x.id !== id)];
    ridisegna('decisioni');
    segnaDecisioni(b.voci.length);
  };
  PAG.nota = false;
  metti({ ...prima, stato: risposta, nota, recapito: 'in partenza' });
  const prossima = $('.p-carta .p-tasti button');
  if (prossima) prossima.focus({ preventScroll: true });
  try {
    const v = await api(`/api/pagina/voce/${id}/risposta`, { method: 'POST', body: { risposta, nota, impronta: prima.impronta } });
    PAG.chiusura[id] = Date.now() + v.finestra * 1000;
    metti(v);
    contoAllaRovescia();
  } catch (e) {
    b.risposte = b.risposte.filter((x) => x.id !== id);
    rimetti(b, prima);
    // la domanda puo' essere cambiata sotto gli occhi: si rilegge, cosi' si vede quella vera
    await rileggi().catch(() => {});
    throw e;
  }
}

async function rileggi() {
  PAG.dati = await api(indirizzoPagina(PAG.chiave));
  ridisegna('decisioni');
  segnaDecisioni(bloccoDi('decisioni').voci.length);
}

/* Rimette una carta al suo posto e la mostra. */
function rimetti(b, v) {
  b.voci = [...b.voci.filter((x) => x.id !== v.id), v].sort((x, y) => x.ordine - y.ordine || x.id - y.id);
  PAG.indice = b.voci.findIndex((x) => x.id === v.id);
  ridisegna('decisioni');
  segnaDecisioni(b.voci.length);
}

/* Un secondo alla volta finche' una risposta puo' ancora tornare indietro; poi si
   richiede la pagina, che dice dov'e' arrivata. */
function contoAllaRovescia() {
  clearTimeout(PAG.timer);
  const inCorso = Object.entries(PAG.chiusura).filter(([, t]) => t > Date.now());
  if (state.view !== 'oggi' && state.view !== 'pagina') return;
  if (!inCorso.length) {
    PAG.timer = setTimeout(async () => {
      PAG.chiusura = {};
      try { PAG.dati = await api(indirizzoPagina(PAG.chiave)); } catch (e) { return; }
      if (!staScrivendo()) ridisegna('decisioni');
    }, 1800);
    return;
  }
  PAG.timer = setTimeout(() => { if (!staScrivendo()) ridisegna('decisioni'); contoAllaRovescia(); }, 1000);
}

/* Si sta scrivendo qualcosa nella vista? Un aggiornamento di fondo non deve cancellarlo. */
function staScrivendo() {
  const el = document.activeElement;
  return !!(el && el.closest && el.closest('#view') && /^(INPUT|TEXTAREA)$/.test(el.tagName) && el.value);
}

const segnaDecisioni = (n) => { const e = $('#badge-oggi'); if (e) e.textContent = n || ''; };

/* ---------------------------------------------------------------- azioni */
const AZIONI_PAG = {
  passo(el) { PAG.indice += +el.dataset.n; PAG.nota = false; ridisegna('decisioni'); },
  cambia() { PAG.nota = true; ridisegna('decisioni'); $('#p-nota').focus(); },
  lascia() { PAG.nota = false; ridisegna('decisioni'); },
  rispondi: (el) => rispondiCarta(+el.dataset.id, el.dataset.r, ''),
  async annulla(el) {
    const v = await api(`/api/pagina/voce/${el.dataset.id}/annulla`, { method: 'POST', body: {} });
    const b = bloccoDi('decisioni');
    b.risposte = b.risposte.filter((x) => x.id !== v.id);
    delete PAG.chiusura[v.id];
    rimetti(b, v);
  },
  async riparti(el) {
    el.disabled = true;
    const r = await api(`/api/pagina/voce/${el.dataset.id}/riparti`, { method: 'POST', body: { lang: UILANG } })
      .catch(async (e) => { await rileggi().catch(() => {}); throw e; });
    toast(r.lanciato ? P('ripartita') : (r.motivo || (r.piano || {}).avviso || ''), !r.lanciato, 5000);
    await route();
  },
  async copia(el) { await navigator.clipboard.writeText(el.dataset.testo); el.textContent = P('copiata'); },
  async fatta(el) {
    await api('/api/pagina/voce/' + el.dataset.id, { method: 'PATCH', body: { stato: 'fatta' } });
    bloccoDi('da_provare').voci = bloccoDi('da_provare').voci.filter((v) => v.id !== +el.dataset.id);
    ridisegna('da_provare');
  },
  async togli(el) {
    await api('/api/pagina/voce/' + el.dataset.id, { method: 'PATCH', body: { stato: 'tolta' } });
    bloccoDi('idee').voci = bloccoDi('idee').voci.filter((v) => v.id !== +el.dataset.id);
    ridisegna('idee');
  },
  altre(el) { $$('[data-extra]', el.parentElement).forEach((r) => { r.hidden = false; }); el.remove(); },
  async leggi(el) {
    const p = $('#player');
    if (!p.paused) { p.pause(); aggiornaBottoneVoce(false); return; }
    el.disabled = true;
    try {
      const r = await api('/api/recap', { method: 'POST', body: { lang: UILANG, voce: true } });
      suona(r.url, r.nota_voce);
    } finally { el.disabled = false; }
  },
  async 'scrivi-adesso'(el) {
    el.disabled = true; el.textContent = P('scrivo');
    const s = await api('/api/riepiloghi/scrivi', { method: 'POST', body: { lang: UILANG } }).catch((e) => { toast(e.message, true); return null; });
    if (s && s.ultimo && s.ultimo.esito !== 'ok') toast(perche(s.ultimo.esito), true, 9000);
    if (state.view === 'oggi') await route();
    if (s) disegnaRiepiloghi(s);
  },
  modifica: () => apriModifica(),
  'ed-sposta'(el) {
    const riga = el.closest('.riga'), altra = el.dataset.n === '-1' ? riga.previousElementSibling : riga.nextElementSibling;
    if (altra) { if (el.dataset.n === '-1') altra.before(riga); else altra.after(riga); el.focus(); }
  },
  async 'ed-salva'() {
    const vecchi = Object.fromEntries(PAG.dati.blocchi.map((b) => [b.tipo, b]));
    const blocchi = $$('#ed-blocchi .riga').filter((r) => $('input', r).checked).map((r) => {
      const v = vecchi[r.dataset.tipo] || {};
      return { tipo: r.dataset.tipo, titolo: v.titolo || undefined, giorni: v.giorni, ore: v.ore };
    });
    await api('/api/pagina', { method: 'PATCH', body: { p: PAG.chiave, blocchi } });
    $('#drawer').hidden = true; toast(P('ed_fatto')); await route();
  },
  async 'ed-serie'() {
    await api('/api/pagina', { method: 'PATCH', body: { p: PAG.chiave } });
    $('#drawer').hidden = true; toast(P('ed_fatto')); await route();
  },
  async 'ed-esporta'() {
    const d = await api('/api/pagina/esporta?p=' + encodeURIComponent(PAG.chiave));
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' }));
    a.download = 'plancia-' + PAG.chiave.replace(':', '-') + '.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  },
  'ed-importa': () => $('#ed-file').click(),
};

document.addEventListener('click', (ev) => {
  const el = ev.target.closest('[data-pag]');
  if (!el) return;
  ev.preventDefault();
  Promise.resolve().then(() => AZIONI_PAG[el.dataset.pag](el)).catch((e) => toast(e.message, true));
});

document.addEventListener('submit', (ev) => {
  const f = ev.target.closest('[data-pagform]');
  if (!f) return;
  ev.preventDefault();
  const dati = Object.fromEntries(new FormData(f).entries());
  (async () => {
    if (f.dataset.pagform === 'cambia') {
      if (dati.nota.trim()) await rispondiCarta(+f.dataset.id, 'cambia', dati.nota.trim());
    } else if (dati.titolo.trim()) {
      const progetto = PAG.dati.progetto || undefined;
      const v = await api('/api/pagina/voce', { method: 'POST', body: { tipo: 'idee', titolo: dati.titolo.trim(), progetto } });
      bloccoDi('idee').voci.push(v);
      ridisegna('idee'); $('[data-pagform="idea"] input').focus();
    }
  })().catch((e) => toast(e.message, true));
});

/* ---------------------------------------------------------------- modificare i blocchi */
const TUTTI_I_BLOCCHI = ['una_cosa', 'testo', 'decisioni', 'da_provare', 'scadenze', 'mosse', 'consumi', 'idee', 'prossimi', 'proposte'];

function apriModifica() {
  const ci = PAG.dati.blocchi.map((b) => b.tipo);
  const nome = (t) => (PAROLE.it['b_' + t] ? P('b_' + t) : P(t));
  $('#drawer-body').innerHTML = `<h2>${P('ed_t')}</h2><p class="sub">${P('ed_p')}</p>
    <div class="gruppo" id="ed-blocchi">${[...ci, ...TUTTI_I_BLOCCHI.filter((t) => !ci.includes(t)
      && (PAG.chiave === 'oggi' || !['prossimi', 'proposte'].includes(t)))].map((t) => `
      <div class="riga" data-tipo="${t}"><label class="txt"><input type="checkbox"${ci.includes(t) ? ' checked' : ''}> ${nome(t)}</label>
        <div class="side"><button class="mini" data-pag="ed-sposta" data-n="-1" aria-label="${P('ed_su')}: ${nome(t)}">↑</button>
          <button class="mini" data-pag="ed-sposta" data-n="1" aria-label="${P('ed_giu')}: ${nome(t)}">↓</button></div></div>`).join('')}</div>
    <div class="azioni"><button class="primary" data-pag="ed-salva">${P('ed_salva')}</button>
      <button class="ghost" data-pag="ed-serie">${P('ed_serie')}</button><span class="spacer"></span>
      <button class="ghost" data-pag="ed-esporta">${P('ed_esporta')}</button>
      <button class="ghost" data-pag="ed-importa">${P('ed_importa')}</button>
      <input type="file" id="ed-file" accept="application/json,.json" hidden></div>`;
  $('#ed-file').addEventListener('change', async (ev) => {
    try {
      const dati = JSON.parse(await ev.target.files[0].text());
      await api('/api/pagina/importa', { method: 'POST', body: { p: PAG.chiave, dati } });
      $('#drawer').hidden = true; toast(P('ed_fatto')); await route();
    } catch (e) { toast(e.message, true); }
  });
  $('#drawer').hidden = false;
}

/* ---------------------------------------------------------------- l'interruttore */
/* Nelle Impostazioni: acceso o spento, chi scrive, quando, e quanto e' costato davvero
   (il conto torna dal comando `claude`, vedi plancia/riepiloghi.py). */
const perche = (esito) => (/auth|login|oauth|401/i.test(esito || '') ? P('rie_login') : P('rie_male', { e: esito }));

function disegnaRiepiloghi(s) {
  const box = $('#imp-riepiloghi');
  if (!box) return;
  const u = s.ultimo, scelta = (nome, voci) => `<select data-rie="${nome}" aria-label="${P('rie_' + nome)}">${
    voci.map(([v, t]) => `<option value="${v}"${s[nome] === v ? ' selected' : ''}>${t}</option>`).join('')}</select>`;
  box.innerHTML = `
    <div class="voce"><span>${P('rie_t')}</span><div class="seg">
      <button class="${s.acceso ? '' : 'on'}" data-rie-acceso="0">${P('spento')}</button>
      <button class="${s.acceso ? 'on' : ''}" data-rie-acceso="1">${P('acceso')}</button></div></div>
    <p class="imp-nota">${P('rie_p')}</p>
    ${s.acceso ? `<div class="voce"><span>${P('rie_modello')}</span>${scelta('modello', [['haiku', 'Haiku'], ['sonnet', 'Sonnet'], ['opus', 'Opus']])}</div>
      <div class="voce"><span>${P('rie_quando')}</span>${scelta('quando', ['mano', 'giorno', 'cambiamento'].map((q) => [q, P('q_' + q)]))}</div>` : ''}
    ${s.acceso || u ? `<p class="imp-nota">${!u ? P('rie_mai') : u.esito !== 'ok' ? esc(perche(u.esito))
      : P('rie_ultimo', { t: num(u.token_in + u.token_out), d: dollari(u.dollari), q: esc(ago(u.quando)) })}
      ${s.settimana.volte ? P('rie_sett', { v: s.settimana.volte === 1 ? P('volta') : P('volte', { n: s.settimana.volte }), d: dollari(s.settimana.dollari) }) : ''}</p>` : ''}
    ${s.acceso ? `<div class="voce"><span></span><button class="btn" data-pag="scrivi-adesso">${P('scrivilo')}</button></div>` : ''}`;
}

async function caricaRiepiloghi() {
  if (PAG.dati) disegnaRiepiloghi(PAG.dati.riepiloghi);
  try { disegnaRiepiloghi(await api('/api/riepiloghi')); } catch (e) { /* il menu resta senza la voce */ }
}
async function impostaRiepiloghi(cosa) {
  try {
    disegnaRiepiloghi(await api('/api/riepiloghi', { method: 'POST', body: cosa }));
    if (state.view === 'oggi') await route();
  } catch (e) { toast(e.message, true); }
}
document.addEventListener('click', (ev) => {
  const b = ev.target.closest('[data-rie-acceso]');
  if (b) impostaRiepiloghi({ acceso: b.dataset.rieAcceso === '1' });
});
document.addEventListener('change', (ev) => {
  const s = ev.target.closest('[data-rie]');
  if (s) impostaRiepiloghi({ [s.dataset.rie]: s.value });
});

#!/usr/bin/env python3
"""Crea un archivio Plancia finto, per gli screenshot e per provarlo a vuoto.

    PLANCIA_HOME=/tmp/plancia-demo python3 tools/demo-data.py
    PLANCIA_HOME=/tmp/plancia-demo ./bin/plancia serve --port 7844 --no-sync

La porta è indifferente (qui usiamo la stessa di tools/scatti.sh solo per
coerenza con l'esempio); quello che conta è isolare PLANCIA_HOME.

I dati non hanno niente a che vedere con nessuno: servono solo a far vedere
com'è fatta l'interfaccia quando c'è dentro qualcosa.
"""

import json
import os
import random
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Sicura (29/09/2026): questo script CANCELLA le tabelle dell'archivio che trova e
# riscrive config.json. Senza PLANCIA_HOME, o con PLANCIA_HOME sulla cartella dati
# vera, lavorerebbe sull'archivio di chi lo lancia: e' successo una volta con un
# `--help`. Si ferma prima di importare Plancia.
if __name__ == "__main__":
    _casa = os.environ.get("PLANCIA_HOME", "")
    _vera = os.path.realpath(os.path.expanduser("~/.plancia"))
    if (len(sys.argv) > 1 or not _casa
            or os.path.realpath(os.path.expanduser(_casa)) == _vera):
        sys.stderr.write(
            "uso: PLANCIA_HOME=<cartella di prova> python3 tools/demo-data.py\n"
            "Cancella e riscrive l'archivio in PLANCIA_HOME: senza PLANCIA_HOME, o con\n"
            "PLANCIA_HOME su ~/.plancia, non parte. Non accetta opzioni.\n")
        sys.exit(2)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plancia import pagina, richiamo, slot, store  # noqa: E402

random.seed(11)
ORA = datetime.now(timezone.utc)


def quando(giorni, ore=9):
    return (ORA - timedelta(days=giorni)).replace(hour=ore, minute=random.randint(0, 59),
                                                  second=0, microsecond=0
                                                  ).strftime("%Y-%m-%dT%H:%M:%SZ")


def scadenza(giorni):
    """Una data (YYYY-MM-DD) a `giorni` da oggi: negativo per una scadenza già
    passata. Serve solo a scaglionare le scadenze dei task finti (LOTTO-L2-DEMO
    punto 1), non ha nulla a che fare con `quando()`, che scrive timestamp
    passati per attività già avvenuta."""
    return (ORA + timedelta(days=giorni)).strftime("%Y-%m-%d")


PROGETTI = [
    ("lumen", "Lumen", "progetto", 1, 1,
     "CLI that turns a folder of markdown into a searchable static site. Rust, no runtime deps."),
    ("apiary", "Apiary", "infra", 1, 1,
     "Self-hosted gateway in front of three model providers, with per-project budgets."),
    ("field-notes", "Field notes", "ricerca", 1, 0,
     "Reading notes and replications for the thesis chapter on retrieval failure modes."),
    ("harbour", "Harbour", "progetto", 2, 0,
     "Deploy tool for small teams: one config file, no YAML pyramid."),
    ("site", "Personal site", "progetto", 3, 0,
     "Static site and writing. Rebuilt in April, still missing the archive page."),
    ("inbox-zero", "Inbox triage", "infra", 3, 0,
     "Scripts that file mail into projects. Works, ugly, nobody else should see it."),
    ("atlas", "Atlas", "ricerca", 2, 0,
     "Comparing three embedding models on a corpus of support tickets."),
]

# Le tre aree (LOTTO-L2-DEMO punto 1): padri manuali con tre figli l'uno,
# collegati sotto con slot.set_parent invece che con un parent_id scritto a
# mano, per passare dalla stessa strada di un uso vero. I figli sono progetti
# già in PROGETTI sopra: nessuna area nasce senza almeno tre, come chiede il
# lotto. `postcard` e `kiln` esistono solo per completare i tre figli di
# `backlot` (gli altri due li aveva già l'elenco di sopra).
AREE = [
    ("signalworks", "Signalworks", "infra", 1, 0,
     "The handful of tools that turn raw sensor logs into an alert someone can act on."),
    ("fieldcraft", "Fieldcraft", "progetto", 1, 0,
     "Setting up and tearing down instruments in the field, so a trip needs one packing list."),
    ("backlot", "Backlot", "progetto", 2, 0,
     "The small stuff that keeps the other two areas running: hosting, exports, the odd rewrite."),
]

PROGETTI_AREA = [
    ("postcard", "Postcard", "progetto", 2, 0,
     "One-page status pages generated from a template, for clients who just want a link."),
    ("kiln", "Kiln", "infra", 3, 0,
     "Build cache for the site generators upstream, so a full rebuild is the exception."),
]

# Progetti senza area (punto 1: "qualche progetto senza area"): restano radici
# senza figli e senza padre, per la riga "senza_area" del pannello Prossimi.
SENZA_AREA = [
    ("gutter", "Gutter", "progetto", 2, 0,
     "Log rotation and cleanup for machines nobody watches until they fill up."),
    ("almanac", "Almanac", "ricerca", 3, 0,
     "A running log of which release broke which downstream project."),
    ("spindle", "Spindle", "progetto", 2, 0,
     "Turns a folder of audio recordings into timestamped transcripts overnight."),
]

# Il legame figlio -> area, usato subito dopo la creazione dei progetti.
FIGLI_AREA = {
    "signalworks": ["lumen", "apiary", "atlas"],
    "fieldcraft": ["field-notes", "harbour", "inbox-zero"],
    "backlot": ["site", "postcard", "kiln"],
}

# (progetto, titolo, messaggi, tool, token, giorni fa, agente, scambi)
SESSIONI = [
    ("lumen", "Incremental build for the search index", 34, 210, 41000, 0),
    ("lumen", "Fix the anchor links in generated headings", 9, 44, 8200, 1),
    ("apiary", "Per-project budget ceilings and a hard stop", 51, 380, 96000, 0),
    ("apiary", "Rate limit backoff was retrying on 400s", 12, 61, 11500, 2),
    ("field-notes", "Replicate the retrieval ablation on the small set", 28, 190, 54000, 1),
    ("field-notes", "Write up why the second baseline collapsed", 17, 33, 30000, 3),
    ("harbour", "One config file, three environments", 22, 140, 26000, 2),
    ("harbour", "Rollback needs to be one command", 14, 96, 19000, 5),
    ("atlas", "Ticket corpus cleaning, drop the duplicates", 19, 155, 23000, 4),
    ("atlas", "Three models on the same 2000 tickets", 31, 240, 61000, 6),
    ("site", "Archive page that does not need a build step", 8, 40, 7400, 8),
    ("lumen", "Ship 0.4 and write the changelog", 26, 170, 38000, 7),
    ("apiary", "Move the budget store to SQLite", 20, 130, 27000, 9),
    ("field-notes", "Read the two papers from Tuesday and take notes", 11, 22, 14000, 11),
    ("harbour", "Health checks before the switch", 16, 105, 21000, 13),
    ("atlas", "First numbers, and they are not great", 24, 160, 35000, 15),
    ("lumen", "Search was quadratic on large folders", 29, 200, 44000, 18),
    ("apiary", "Streaming responses through the proxy", 35, 260, 58000, 21),
    ("inbox-zero", "Filing rules keep drifting, rewrite them", 13, 70, 15000, 24),
    ("site", "Move the writing over from the old repo", 10, 55, 9800, 27),
]

COMMIT = [
    ("lumen", "Build the index incrementally instead of from scratch", 0),
    ("lumen", "Stop generating duplicate heading anchors", 1),
    ("apiary", "Hard stop when a project passes its ceiling", 0),
    ("apiary", "Do not retry requests the server already refused", 2),
    ("harbour", "Roll back with one command", 5),
    ("harbour", "Read three environments from one file", 2),
    ("atlas", "Drop duplicate tickets before scoring", 4),
    ("atlas", "Score all three models on the same split", 6),
    ("lumen", "Release 0.4", 7),
    ("apiary", "Keep budgets in SQLite, not in memory", 9),
    ("lumen", "Search no longer walks the tree twice", 18),
    ("apiary", "Pass streamed responses straight through", 21),
    ("site", "Archive page, no build step", 8),
    ("harbour", "Wait for health checks before switching", 13),
]

# (titolo, progetto, priorità, stato, giorni fa se chiuso, scadenza)
# La scadenza è un'offerta di giorni da oggi (scadenza(), negativo = già
# passata): scaglionata apposta (LOTTO-L2-DEMO punto 1) così il pannello
# Prossimi mostra un ordine visibile invece di righe tutte uguali.
TASK = [
    ("Write the migration note for Apiary 2.0", "apiary", 1, "aperto", None, scadenza(2)),
    ("Decide whether Lumen keeps the plugin API", "lumen", 1, "in corso", None, scadenza(1)),
    ("Rerun the ablation with the larger split", "field-notes", 2, "aperto", None, scadenza(5)),
    ("Harbour: rollback still leaves the old release dir", "harbour", 2, "bloccato", None,
     scadenza(-1)),
    ("Archive page for the site", "site", 3, "aperto", None, None),
    ("Ship Lumen 0.4", "lumen", 1, "fatto", 7, None),
    ("Move budgets off the in-memory store", "apiary", 2, "fatto", 9, None),
    ("Cut the first Kiln cache eviction policy", "kiln", 1, "aperto", None, scadenza(3)),
    ("Swap Postcard's template loader for something that caches", "postcard", 2, "in corso",
     None, scadenza(-2)),
]

# Le tre carte di stato di "Riprendi" (LOTTO-L2-DEMO punto 1, verdetto
# 16/09/2026 §B): un task per "chiusa" e uno per "persa" (host diverso).
# "persa" (mai registrata) non serve una riga a parte: ogni task di TASK qui
# sopra nasce già senza session_id, quindi è già quello stato di default.
# "viva" non si simula: non c'è modo scriptabile di dire "questa sessione è
# davvero aperta adesso" senza un processo vero dietro (lo dice anche
# riprendi._claude_vivo quando non riesce a interrogare nient'altro).
#
# (titolo, progetto, session_id, agent, cwd, host)
# host vuoto = "questa macchina", per riprendi.stato (`if host_task and
# host_task != host_ora`, falso su stringa vuota): non c'è bisogno del vero
# hostname per dire "stessa macchina", e scriverlo nel db dimostrativo
# esporrebbe un nome vero (punto 2 del lotto) per niente.
TASK_RIPRESA = [
    ("Wire the retry budget into the nightly job", "apiary", "demo-closed-01",
     "claude", "~/dev/apiary", ""),
    ("Rotate the backup keys before they expire", "harbour", "demo-otherhost-01",
     "claude", "~/dev/harbour", "altra-scrivania"),
]

POST = [
    ("Lumen 0.4 builds the search index incrementally. On a 4000 file folder that "
     "took the rebuild from 19 seconds to under one.", "pubblicato", "lumen", "commit 4f1a2c9"),
    ("Spent two hours on a bug where the proxy retried requests the server had "
     "already refused. The fix is one line. The lesson is not.", "approvato", "apiary",
     "commit 8c3e11d"),
    ("Three embedding models, the same 2000 support tickets. The cheapest one wins "
     "on this corpus and I did not expect that.", "bozza", "atlas", "session"),
    ("Harbour now rolls back with one command instead of four.", "idea", "harbour",
     "commit a91f004"),
]

# I turni finti, per la vista Cerca. Vengono scritti come veri transcript JSONL e
# indicizzati dal codice vero: uno screenshot della ricerca fatto su righe infilate
# a mano nell'indice mostrerebbe una cosa che il programma non sa fare.
# (sessione, ruolo, testo)
TURNI = [
    ("demo-000", "user",
     "The search index rebuilds the whole corpus on every save and it takes 19 "
     "seconds. Make it incremental, but do not break the case where a file is "
     "renamed rather than edited."),
    ("demo-000", "assistant",
     "Found it. The rebuild was keyed on the file path, so a rename looked like a "
     "new document and the old entry stayed behind as a ghost. Keying on the "
     "content hash instead makes renames free and drops the rebuild to 0.8 s."),
    ("demo-000", "assistant",
     "One thing worth knowing: the incremental path now trusts mtime, so a restore "
     "from backup that preserves timestamps will not be picked up. There is a "
     "--full flag for that, and it is in the readme."),
    ("demo-001", "user",
     "Two headings with the same text generate the same anchor, so the second link "
     "always jumps to the first one."),
    ("demo-001", "assistant",
     "Appending a counter is what most generators do, but it makes every link "
     "fragile: insert a heading above and all the numbers shift. I disambiguated "
     "with the parent heading instead, which is stable under insertion."),
    ("demo-002", "user",
     "Budgets have to be enforced at the gateway, not in each client. A client that "
     "forgets to check is not a client that gets to spend more."),
    ("demo-002", "assistant",
     "The ceiling is per project and per window, and the counter is written before "
     "the request goes out rather than after it comes back, so a crash mid-request "
     "cannot lose the spend. It costs one extra write per call."),
    ("demo-003", "assistant",
     "The retry loop was firing on 400s. A 400 means the server understood and "
     "refused, so retrying it is guaranteed to fail three more times and delay the "
     "error the caller needed to see two seconds ago. Retries now only cover 429 "
     "and 5xx."),
    ("demo-004", "user",
     "Rerun the ablation on the small split before we say anything about the "
     "second baseline collapsing."),
    ("demo-004", "assistant",
     "It reproduces. The second baseline loses 31 points on the small split and "
     "stays flat on the large one, which rules out the sampling explanation and "
     "points at the tokeniser. The full grid is in results/ablation-small.csv."),
    ("demo-006", "assistant",
     "One config file, three environments, and the difference between them is nine "
     "lines. The previous setup had the same nine lines spread over three files of "
     "two hundred, which is why nobody could tell what staging actually did."),
    ("demo-007", "user",
     "Rollback is four commands and I always get the order wrong under pressure. "
     "It has to be one."),
    ("demo-008", "assistant",
     "The ticket corpus had 2,000 documents and 214 of them were duplicates, mostly "
     "autoresponders. Dropping them moved every model's score, so the earlier "
     "comparison was measuring the duplicate rate as much as the embeddings."),
]

# La memoria dimostrativa: 74 schede in inglese, dei quattro tipi di sempre, divise fra
# sette progetti demo, una cartella di appunti di casa e le due memorie globali (chi
# sei, preferenze). Ogni scheda ha un titolo umano (quello che l'indice MEMORY.md della
# sua cartella dichiara; qualcuna ne e' senza, e il titolo si ricava dalla descrizione),
# legami fitti dentro un progetto e qualche ponte fra progetti, alcuni orfani. Tutto
# inventato: e' quello che la Mappa e il grafo mostrano negli screenshot.
#
# Per sezione: (nome, tipo, titolo | None, descrizione, dettaglio). Senza dettaglio la
# scheda resta corta, e il richiamo la scarta (pallino vuoto nel grafo).
_SEZIONI = {
    "lumen": [
        ("lumen-architecture", "project", "How Lumen is put together",
         "Pages are parsed in parallel and rendered from one template; the search index is written last.",
         "Nothing outside the output folder is ever touched. A failed page is reported at the end "
         "instead of stopping the build, so one bad file never hides the other four hundred."),
        ("lumen-index-format", "project", "Why the search index is a single file",
         "The index is one file, written atomically and rebuilt only for the pages that changed.",
         "Terms are sorted and prefix-compressed, postings are delta-encoded. The file is written next "
         "to its final path and renamed, so a reader never sees half an index."),
        ("lumen-release-checklist", "project", "The release ritual, in order",
         "Tag, build the three targets, checksum, then write the changelog.",
         "The changelog comes last because it quotes the checksums. The tag is created from the commit "
         "that CI built, never from the working tree."),
        ("lumen-markdown-quirks", "project", "Markdown edge cases that bit us",
         "Front matter is optional, but tables need a header row or they render as plain text.",
         "Nested lists use four spaces. A fenced block inside a list item must be indented to the item's "
         "text, otherwise the renderer closes the list and the code escapes."),
        ("lumen-anchor-collisions", "project", "Repeated headings and anchor ids",
         "Two headings with the same text used to get the same anchor, and links jumped to the first one.",
         "The fix numbers the later ones, but a link written against the old output still lands on the "
         "first heading. A redirect table would solve it and has not been worth building."),
        ("lumen-incremental-build", "project", None,
         "Rebuild only the pages whose inputs changed, and say how many were skipped.",
         "The key is a hash of the page source, the template and the tool version. A template change "
         "invalidates everything, which is the correct behaviour and surprises people exactly once."),
        ("lumen-theming", "project", "Themes are folders, not plugins",
         "A theme is a folder with a template, a stylesheet and optional partials.",
         "There is no plugin API on purpose. Anything a theme cannot express is a feature request for "
         "the core, not a hook."),
        ("lumen-no-runtime-deps", "project", "No runtime dependencies, and why",
         "The binary has to run on a machine with nothing installed.", ""),
        ("lumen-bench-numbers", "reference", "Build times on the reference corpus",
         "Four thousand pages build in 2.1 seconds cold and 0.3 seconds when one page changed.",
         "Measured on the small always-on box, release build, warm disk cache. The corpus is the "
         "documentation of three other projects, concatenated, so it has realistic link density."),
        ("style-guide-docs", "reference", "Docs style: headings, samples, prompts",
         "Headings are sentence case, and every code sample can be pasted and run.",
         "A sample that cannot run is marked as a sketch. Commands are shown without a prompt character "
         "so they copy cleanly, and output is a separate block."),
    ],
    "apiary": [
        ("apiary-budgets", "project", "Budgets are enforced at the proxy",
         "A request over budget gets a 429 with the remaining amount in a header.",
         "Budgets reset at midnight UTC. The counters live in memory and are written to disk every "
         "minute, so a crash can lose at most a minute of spend."),
        ("apiary-providers", "project", "Three providers behind one route table",
         "Every route names an ordered list of providers; the first healthy one answers.",
         "Latency is recorded but never used for routing, because routing on it made the choice flap "
         "between two providers every few seconds."),
        ("apiary-failover", "project", "Failover happens by error class",
         "Timeouts and 5xx move to the next provider; a 4xx never does.",
         "A 4xx means the request was understood and refused, so sending it elsewhere only repeats the "
         "refusal and doubles the bill."),
        ("apiary-key-rotation", "project", "Provider keys rotate on the first",
         "Keys are replaced on the first of the month and read at start.",
         "A rotation needs a restart, which takes two seconds. The old key stays valid for a day so "
         "requests already in flight finish normally."),
        ("apiary-logging", "project", "What the request log keeps",
         "Logs keep the route and the token counts, never the prompt body.",
         "Files rotate daily and are kept for two weeks. Anything that could identify a person is "
         "dropped before the line is written, not after."),
        ("apiary-rate-limits", "project", "Rate limits are per project",
         "Each project has its own requests-per-minute ceiling, separate from its budget.",
         "The two limits answer different questions: budget is about money, the rate limit is about "
         "not starving the other projects that share a provider key."),
        ("apiary-streaming", "project", None,
         "Streamed responses pass through the proxy chunk by chunk and are counted at the end.",
         "Counting at the end means a connection dropped halfway is billed for what was delivered. "
         "The counter is written before the last chunk, not after it."),
        ("apiary-incident-0412", "project", "The counter that reset twice",
         "A restart during the midnight reset gave every project a second full budget.",
         "The reset now writes the new window start before it clears the counters, and a restart reads "
         "that marker. The incident cost eleven dollars and one evening."),
        ("apiary-vault-layout", "reference", "Where the secrets live",
         "Secrets sit under one prefix per project, and read access is per project.",
         "The proxy can read its own prefix and nothing else. Adding a project means adding a prefix "
         "and a policy, in that order."),
        ("apiary-price-table", "reference", "Price per token, by provider",
         "The table the budget counter multiplies by; it is edited by hand when a provider changes it.", ""),
    ],
    "field-notes": [
        ("thesis-scope", "project", "What chapter three covers",
         "Chapter three is about retrieval failure, not generation.",
         "The claim is that most failures are decided before the model sees a token: in the query, the "
         "chunking and the index. Generation quality is a separate chapter with its own evidence."),
        ("thesis-replication-plan", "project", "Replicate two results before proposing anything",
         "The first replication is done and matches within noise.",
         "The second needs a dataset that has to be requested, and the request goes out this week. "
         "Nothing new is proposed until both match."),
        ("thesis-reading-list", "project", "Forty papers, twelve read in full",
         "Each paper gets a note with the setup, the metric and one sentence on what would break it.",
         "Notes live next to the PDF. The rest of the list is skimmed for the method section only, "
         "and promoted to a full read when a note keeps being cited."),
        ("thesis-committee", "project", "Committee dates and what they expect",
         "The next committee meeting is the first week of December.",
         "They want a one-page status and the plan for chapter four, not a draft of chapter three. "
         "Chapters one and two are already with the supervisor."),
        ("thesis-ablation-small", "project", "The small-split ablation",
         "On the small split the second baseline loses 31 points; on the large split it stays flat.",
         "That rules out sampling noise and points at the tokeniser. The full grid is in the results "
         "folder next to the notebook that produced it."),
        ("thesis-chunking-notes", "project", "Chunking is where recall is lost",
         "Most missed documents were split in the middle of the sentence that answered the question.",
         "Overlapping chunks recover about a third of them; splitting on headings recovers more, where "
         "headings exist."),
        ("thesis-writing-schedule", "project", "Writing schedule through December",
         "One section a week, figures last, and no new experiments after the fifteenth.", ""),
        ("thesis-dataset-request", "project", "Dataset request is pending",
         "The form went in on a Tuesday; the answer takes up to three weeks.", ""),
        ("glossary-retrieval", "reference", "Recall at k, MRR and nDCG, exactly",
         "The three metrics as used in chapter three, with the cutoff written out for each.",
         "Each metric is defined once, so a number quoted in the text can be recomputed from the "
         "tables. Ties are broken by document id, which is stable across runs."),
    ],
    "harbour": [
        ("harbour-config-format", "project", "One TOML file per environment",
         "Environments differ by nine lines, and those nine lines are all that staging overrides.",
         "A config that contains a literal secret fails validation. The previous setup spread the same "
         "nine lines over three files of two hundred, which is why nobody could say what staging did."),
        ("harbour-rollback", "project", "Rollback is a redeploy of the last manifest",
         "A rollback deploys the manifest before the current one; the git history is left alone.",
         "Every deploy stores its manifest, so the log shows both events and the history stays honest. "
         "Reverting commits would hide the fact that the bad version ever ran."),
        ("harbour-secrets", "project", "Secrets are references, never values",
         "A reference looks like vault:project/name and is resolved at deploy time.",
         "The resolver runs on the release machine, which is the only machine that can read the vault. "
         "Developers never see a resolved value, including in logs."),
        ("harbour-health-checks", "project", "Health checks before traffic moves",
         "Traffic shifts only after three consecutive passing checks, five seconds apart.",
         "A check that passes once and fails the next time is the common failure, which is why one "
         "pass is not enough."),
        ("harbour-manifest-store", "project", None,
         "Deploy manifests are stored by hash, with the deploy time and the person who ran it.",
         "The store is append-only. Garbage collection keeps the last fifty per environment and "
         "anything referenced by a rollback in the last month."),
        ("harbour-staging-diff", "project", "What staging really differs in",
         "Staging uses a smaller instance, a different hostname and the same database schema.", ""),
        ("harbour-drain-timeouts", "project", "Connection drain timeouts",
         "Thirty seconds is enough for everything except the export job.", ""),
        ("harbour-ci-machines", "reference", "Two self-hosted build machines",
         "The second machine is only for releases and has the signing key and almost no network.",
         "The first machine runs everything else and can be wiped freely. A job that needs the second "
         "one has to say so in its manifest."),
    ],
    "atlas": [
        ("atlas-corpus", "project", "Support tickets, anonymised",
         "About forty thousand tickets from 2023 to 2025, with names and order numbers replaced.",
         "Anonymisation runs before anything is embedded. The raw export is deleted after the "
         "anonymised copy has been verified by hand on a sample of two hundred."),
        ("atlas-embedding-models", "project", "Three embedding models compared",
         "Recall at 10 is within two points across the three, and the smallest is four times faster.",
         "The decision waits for the evaluation on long tickets, where the gap may be larger."),
        ("atlas-eval-protocol", "project", "The fixed 300-query evaluation",
         "The query set never changes between runs, so numbers stay comparable.",
         "Judgements are made in two passes, and disagreements go to a third. Each judgement is stored "
         "with the model name and the date."),
        ("atlas-duplicates", "project", "Duplicate tickets skew every score",
         "Two hundred and fourteen of two thousand documents were duplicates, mostly autoresponders.",
         "Dropping them moved every model's score, so the first comparison measured the duplicate rate "
         "as much as the embeddings."),
        ("atlas-tokeniser-bug", "project", "The tokeniser explains the collapse",
         "The second model lost accuracy because the tokeniser split ticket ids into single digits.",
         "Normalising ids before tokenising brought it back within two points of the others."),
        ("atlas-long-tickets", "project", "Long tickets need their own evaluation",
         "Past 512 tokens every model truncates, and truncation hides the part with the answer.",
         "A separate query set of long tickets is planned; until then the main numbers say nothing "
         "about them."),
        ("atlas-judging-rubric", "reference", "The rubric for two-pass judging",
         "A result is relevant if it answers the question without needing another ticket.",
         "Partial answers count as not relevant in the first pass and are re-judged in the second, "
         "which is where most of the disagreements end up."),
        ("atlas-dimension-sweep", "project", "Embedding dimension sweep",
         "Halving the dimension costs one point of recall.", ""),
    ],
    "site": [
        ("site-archive-page", "project", "The archive page is the missing piece",
         "Everything else is rebuilt; the archive page needs tags before it can exist.",
         "The design is a single list grouped by year, with tags as small labels. It is built from the "
         "same data file as the landing page."),
        ("site-tags", "project", "Tags come before the archive",
         "Posts have no tags yet; adding them means touching every front matter block.",
         "A script can propose tags from the headings, but they have to be reviewed by hand or the "
         "archive fills with near-duplicates."),
        ("site-feed-format", "project", "The feed and the one reader that breaks it",
         "The feed validates, but one popular reader shows the full text twice.",
         "The cause is a summary and a content element with identical text. Dropping the summary "
         "fixes that reader and loses nothing in the others."),
        ("site-writing-queue", "project", "Posts waiting to be finished",
         "Four drafts: the retrieval post, the rollback post and two short notes.", ""),
        ("site-image-pipeline", "project", "Images are resized at build time",
         "Originals live outside the repository and are resized into three widths during the build.",
         "The build fails if an original is missing, which is deliberate: a broken image is worse than "
         "a failed deploy."),
        ("site-hosting", "reference", "One small host behind a CDN",
         "Static files only; the host serves nothing dynamic and exports go to object storage.",
         "DNS changes are made by hand and written in the log, with the old value, before they are made."),
    ],
    "casa": [
        ("machine-setup", "reference", "Where the models live",
         "Models sit on the external drive, with a cache of the two in use on the internal one.",
         "They are large and rarely change. The paths are set in one shell file, so moving them is a "
         "one-line edit."),
        ("backup-routine", "reference", "Nightly snapshot, weekly copy",
         "The projects folder is snapshotted every night and copied to the external drive every week.",
         "Snapshots are kept for thirty days. A restore is tested on the first of the month, on a "
         "scratch folder, and the result goes in the log."),
        ("editor-setup", "reference", None,
         "Editor settings live in the dotfiles repository; formatters run on save.", ""),
        ("release-calendar", "reference", "When things ship",
         "Lumen ships on the first Tuesday of the month and Apiary whenever a provider changes.",
         "Everything else ships when it is ready. Nothing goes out on a Friday or the day before a trip."),
        ("network-notes", "reference", "The always-on box and how to reach it",
         "It has no display and is reached over ssh; builds and the proxy run there.",
         "Anything that needs a GPU runs on the laptop. Long jobs are started with a log file and a "
         "name, so they can be found again."),
        ("shell-aliases", "reference", "Shell shortcuts worth remembering",
         "Eleven aliases, of which three are used daily: status, branch cleanup and the log tail.", ""),
    ],
    "chi-sei": [
        ("user-role", "user", "Who I am and what I maintain",
         "A solo maintainer of a handful of small tools, writing Rust and Python every day.",
         "Mostly works alone and reviews their own diffs before merging. An explanation that starts "
         "from the code that exists lands better than one that starts from theory."),
        ("user-schedule", "user", "Mornings for deep work",
         "Deep work in the morning; meetings and mail after two.",
         "Anything that needs a decision is queued for the morning summary instead of interrupting the "
         "afternoon. Weekends are for the thesis, not for the tools."),
        ("user-thesis-status", "user", "Where the thesis stands",
         "Third year of a part-time PhD on retrieval failure modes.",
         "Chapter three is the current focus. The next committee meeting is in December, and chapters "
         "one and two are with the supervisor."),
        ("user-hardware", "user", "A laptop and a small always-on box",
         "Laptop for daily work, a small always-on box for builds and the proxy.",
         "The box has no display. Anything that needs a GPU runs on the laptop."),
        ("user-reading-diffs", "user", "How a diff gets read",
         "Reads the diff top to bottom, tests first; a diff without tests is read twice.",
         "Prefers one commit per idea so that each can be read on its own and reverted on its own."),
        ("user-languages", "user", None,
         "Fluent in English and Italian; writes documentation in English.", ""),
    ],
    "preferenze": [
        ("writing-style", "feedback", "Short sentences, no em dash",
         "Short sentences, concrete nouns, and no em dash anywhere.",
         "Applies to docs, commit messages and replies alike. If a sentence needs a semicolon it is "
         "probably two sentences. Numbers go in as digits, with the unit."),
        ("commit-messages", "feedback", "Commit message conventions",
         "Imperative mood, a subject under sixty characters, and a body only when the why is not obvious.",
         "The subject says what the change does and the body says why it was needed. No ticket numbers "
         "in the subject, no trailing period."),
        ("no-surprise-refactors", "feedback", "Do not touch what was not asked",
         "A diff contains the requested change and nothing else.",
         "If a nearby cleanup looks worth doing, mention it at the end instead of doing it. Renames and "
         "reformatting are the usual offenders."),
        ("test-first-on-bugs", "feedback", "Bugs start with a failing test",
         "For a bug, write the failing test first and show it failing.",
         "Then fix it and show the same test passing. A fix without a test that failed before the "
         "change is treated as a guess."),
        ("ask-before-deleting", "feedback", "Ask before deleting anything",
         "Never delete data or branches without asking, even in scratch folders.",
         "Moving to a trash folder is fine. Force pushes, dropped tables and removed directories always "
         "need a yes first, in the same conversation."),
        ("small-prs", "feedback", "Keep pull requests small",
         "Under three hundred changed lines; split anything larger.",
         "A large change goes in as a series where each step builds and passes on its own. The first "
         "step is usually the refactor that makes the real change small."),
        ("plain-status-updates", "feedback", "Status updates in two sentences",
         "Say what changed and what is next, in two sentences.",
         "No adjectives about how it went and no apologies for how long it took. If something is "
         "blocked, the blocker goes first."),
        ("dependency-policy", "feedback", "A new dependency needs a sentence",
         "Prefer the standard library; a new dependency needs one sentence of justification.",
         "The sentence names what it does that is not worth writing, who maintains it, and how many "
         "transitive packages it pulls in."),
        ("explain-tradeoffs", "feedback", "Name both options and the cost of each",
         "When two options are reasonable, name both and the cost of each, then pick one.",
         "The pick comes with the condition under which the other option would win, so the decision can "
         "be revisited without redoing the analysis."),
        ("dates-absolute", "feedback", None,
         "Write absolute dates in notes and tasks, never 'next Friday'.", ""),
        ("no-emoji", "feedback", None,
         "No emoji in code, commit messages or docs.", ""),
    ],
}

# Chi rimanda a chi: i `[[nome]]` che una scheda scrive. Ogni legame e' scritto una volta
# sola (dal lato piu' vecchio): il grafo li tratta come archi non orientati. Le schede che
# non compaiono in nessuna lista sono gli orfani della demo (user-languages, no-emoji,
# dates-absolute, harbour-drain-timeouts).
_DENTRO = {
    # dentro un progetto: legami fitti, con una scheda perno
    "lumen-architecture": ["lumen-index-format", "lumen-markdown-quirks", "lumen-incremental-build",
                           "lumen-theming", "lumen-no-runtime-deps"],
    "lumen-index-format": ["lumen-incremental-build", "lumen-bench-numbers"],
    "lumen-release-checklist": ["lumen-bench-numbers", "lumen-architecture"],
    "lumen-markdown-quirks": ["lumen-anchor-collisions", "style-guide-docs"],
    "lumen-anchor-collisions": ["lumen-incremental-build"],
    "lumen-theming": ["style-guide-docs"],
    "apiary-budgets": ["apiary-providers", "apiary-logging", "apiary-rate-limits", "apiary-incident-0412"],
    "apiary-providers": ["apiary-failover", "apiary-key-rotation", "apiary-price-table"],
    "apiary-failover": ["apiary-streaming"],
    "apiary-key-rotation": ["apiary-vault-layout", "apiary-incident-0412"],
    "apiary-logging": ["apiary-streaming", "apiary-rate-limits"],
    "apiary-price-table": ["apiary-budgets"],
    "thesis-scope": ["thesis-replication-plan", "thesis-chunking-notes", "thesis-ablation-small",
                     "thesis-reading-list", "thesis-committee"],
    "thesis-replication-plan": ["thesis-dataset-request", "thesis-writing-schedule"],
    "thesis-reading-list": ["glossary-retrieval"],
    "thesis-committee": ["thesis-writing-schedule"],
    "thesis-ablation-small": ["thesis-chunking-notes", "glossary-retrieval"],
    "harbour-config-format": ["harbour-rollback", "harbour-secrets", "harbour-staging-diff",
                              "harbour-manifest-store"],
    "harbour-rollback": ["harbour-manifest-store", "harbour-health-checks"],
    "harbour-secrets": ["harbour-ci-machines"],
    "harbour-health-checks": ["harbour-staging-diff"],
    "harbour-ci-machines": ["harbour-manifest-store"],
    "atlas-corpus": ["atlas-embedding-models", "atlas-eval-protocol", "atlas-duplicates"],
    "atlas-embedding-models": ["atlas-tokeniser-bug", "atlas-long-tickets", "atlas-dimension-sweep"],
    "atlas-eval-protocol": ["atlas-judging-rubric", "atlas-long-tickets"],
    "atlas-duplicates": ["atlas-embedding-models"],
    "atlas-tokeniser-bug": ["atlas-dimension-sweep"],
    "site-archive-page": ["site-tags", "site-image-pipeline", "site-writing-queue"],
    "site-tags": ["site-writing-queue", "site-feed-format"],
    "site-feed-format": ["site-hosting"],
    "site-image-pipeline": ["site-hosting"],
    "machine-setup": ["backup-routine", "network-notes", "shell-aliases"],
    "backup-routine": ["network-notes"],
    "editor-setup": ["shell-aliases"],
    "release-calendar": ["machine-setup"],
    "user-role": ["user-schedule", "user-hardware", "user-reading-diffs", "user-thesis-status"],
    "user-schedule": ["user-thesis-status"],
    "user-hardware": ["user-reading-diffs"],
    "writing-style": ["commit-messages", "plain-status-updates", "explain-tradeoffs"],
    "commit-messages": ["small-prs", "no-surprise-refactors", "test-first-on-bugs"],
    "no-surprise-refactors": ["small-prs", "dependency-policy"],
    "test-first-on-bugs": ["ask-before-deleting"],
    "plain-status-updates": ["explain-tradeoffs"],
}

# i ponti fra gruppi
_PONTI = {
    "user-role": ["user-schedule", "user-hardware", "user-reading-diffs", "user-thesis-status",
                  "writing-style", "explain-tradeoffs", "lumen-architecture"],
    "user-schedule": ["user-thesis-status", "plain-status-updates", "release-calendar"],
    "user-thesis-status": ["thesis-scope", "thesis-committee"],
    "user-hardware": ["user-reading-diffs", "machine-setup", "network-notes", "harbour-ci-machines"],
    "small-prs": ["lumen-release-checklist"],
    "dependency-policy": ["lumen-no-runtime-deps", "harbour-config-format"],
    "test-first-on-bugs": ["ask-before-deleting", "lumen-markdown-quirks", "apiary-incident-0412"],
    "ask-before-deleting": ["backup-routine", "harbour-rollback"],
    "explain-tradeoffs": ["plain-status-updates", "atlas-embedding-models", "apiary-failover"],
    "apiary-vault-layout": ["harbour-secrets"],
    "atlas-eval-protocol": ["atlas-judging-rubric", "atlas-long-tickets", "glossary-retrieval"],
    "thesis-ablation-small": ["thesis-chunking-notes", "glossary-retrieval", "atlas-tokeniser-bug"],
    "site-hosting": ["backup-routine"],
    "site-image-pipeline": ["site-hosting", "lumen-theming"],
    "lumen-bench-numbers": ["machine-setup"],
}

LEGAMI_MEMORIA = {}
for _parte in (_DENTRO, _PONTI):
    for _da, _verso in _parte.items():
        _lista = LEGAMI_MEMORIA.setdefault(_da, [])
        _lista.extend(v for v in _verso if v not in _lista)

# Dove sta ogni sezione: (progetto Plancia o None, cartella di memoria alla Claude Code).
# Le due globali e gli appunti di casa non hanno un progetto: i gruppi vengono dal tipo
# (chi sei, preferenze) e dalla cartella (gli appunti di casa).
CARTELLE_MEMORIA = {
    "lumen": ("lumen", "-opt-dev-lumen"),
    "apiary": ("apiary", "-opt-dev-apiary"),
    "field-notes": ("field-notes", "-opt-dev-field-notes"),
    "harbour": ("harbour", "-opt-dev-harbour"),
    "atlas": ("atlas", "-opt-dev-atlas"),
    "site": ("site", "-opt-dev-site"),
    "casa": (None, "-opt-dev-workshop"),
    "chi-sei": (None, "-opt-me"),
    "preferenze": (None, "-opt-me"),
}

# L'elenco piatto: (nome, tipo, progetto, titolo, descrizione, dettaglio, cartella).
MEMORIA = [(nome, tipo, CARTELLE_MEMORIA[sezione][0], titolo, descrizione, dettaglio,
            CARTELLE_MEMORIA[sezione][1])
           for sezione, schede in _SEZIONI.items()
           for nome, tipo, titolo, descrizione, dettaglio in schede]



# La lavagna: quello che i tre agenti hanno aperto in questo momento.
# (fonte, chiave, titolo, stato, stato d'origine, progetto, giorni fa)
AGENDA = [
    ("claude", "s-a1/0", "Make the index build incrementally", "in corso", "in_progress",
     "lumen", 0),
    ("claude", "s-a1/1", "Anchor links collide on repeated headings", "aperto", "pending",
     "lumen", 0),
    ("claude", "s-b2/0", "Hard stop when a project passes its ceiling", "aperto", "pending",
     "apiary", 1),
    ("claude", "s-c3/0", "Write up why the second baseline collapsed", "aperto", "pending",
     "field-notes", 1),
    ("codex", "g-71", "Port the rollback path to the new release layout", "in corso", "active",
     "harbour", 2),
    ("codex", "g-72", "Score the third model on the cleaned split", "bloccato", "usage_limited",
     "atlas", 2),
    ("codex", "g-70", "Streaming responses through the proxy", "fatto", "complete", "apiary", 4),
]

# I lanci: due andati bene, uno male. Quello fallito diventa una proposta.
# (agente, modo, prompt, progetto, stato, esito, token, costo, ore fa)
LANCI = [
    ("claude", "proposta", "Harbour: rollback still leaves the old release dir", "harbour",
     "riuscito", "The old dir is left because the switch happens before the cleanup step. "
     "I would move the unlink after the health check passes, and add a test that asserts "
     "the release dir count stays at two.", 14200, 0.21, 3),
    ("codex", "esegui", "Drop duplicate tickets before scoring", "atlas", "riuscito",
     "Deduplicated on (subject, first 200 chars of body). 2143 tickets became 1987. "
     "Scores moved by less than a point, so the duplicates were not the problem.",
     22800, 0.34, 20),
    ("claude", "proposta", "Rerun the ablation with the larger split", "field-notes", "fallito",
     "the model process exited before returning a result", 800, 0.02, 6),
]


def scrivi_turni(conn):
    """Transcript finti su disco, poi indicizzati dal codice vero.

    Passare dal file invece che infilare righe nell'indice a mano serve a una
    cosa sola: quello che si vede nella vista Cerca deve essere quello che il
    programma sa fare, compreso il percorso e la riga sotto ogni risultato.
    """
    import json
    from pathlib import Path

    from plancia import turni

    radice = Path(store.config.DB_PATH).parent / "demo-transcripts"
    if radice.exists():
        shutil.rmtree(radice)
    cartella = radice / "esempio"
    cartella.mkdir(parents=True)

    per_sessione = {}
    for sessione, ruolo, testo in TURNI:
        per_sessione.setdefault(sessione, []).append((ruolo, testo))
    for sessione, righe in per_sessione.items():
        with (cartella / f"{sessione}.jsonl").open("w", encoding="utf-8") as fh:
            for i, (ruolo, testo) in enumerate(righe):
                fh.write(json.dumps({
                    "type": ruolo,
                    "timestamp": quando(i % 4, 10 + i),
                    "message": {"role": ruolo,
                                "content": [{"type": "text", "text": testo}]},
                }) + "\n")
    esito = turni.indicizza(conn, completo=True, radice=radice)
    print(f"turni indicizzati: {esito['turni']}")


# La pagina del giorno: (tipo, progetto, campi). Chi chiede e' il titolo di una sessione
# finta di SESSIONI, cosi' la carta dice in quale chat torna la risposta.
PAGINA = [
    ("una_cosa", "apiary", dict(
        titolo="Send the Apiary 2.0 migration note",
        perche="Two teams switch on Monday and the note is the only thing still missing. "
               "The draft is ready, it needs twenty minutes of your eyes.")),
    ("decisioni", "lumen", dict(
        titolo="Lumen 0.5", domanda="Publish Lumen 0.5 today?",
        perche="All 214 tests pass and the index builds six times faster. "
               "The plugin API stays as it is until you decide on it.",
        se_si="I tag the release and push it. The site updates by itself in a few minutes.",
        frase="Yes, publish Lumen 0.5.", conferma=True,
        chat="Incremental build for the search index")),
    ("decisioni", "harbour", dict(
        titolo="One config file", domanda="Move Harbour to the single config file?",
        perche="One file instead of three. Nothing changes for whoever deploys.",
        se_si="I convert the three environments and run the health checks.",
        chat="Rollback needs to be one command")),
    ("decisioni", "atlas", dict(
        titolo="The third model", domanda="Drop the third model from Atlas?",
        perche="It costs twice as much and it is never the best of the three.",
        se_si="I rerun the comparison with two models and rewrite the table.",
        chat="Three models on the same 2000 tickets")),
    ("da_provare", "harbour", dict(
        titolo="Harbour on your phone", url="https://example.com/harbour",
        perche="The status page now fits a small screen. Try a rollback with one thumb.")),
    ("da_provare", "site", dict(
        titolo="The archive page", url="https://example.com/archive",
        perche="Every post since the first one, searchable, no build step.")),
    ("mosse", "apiary", dict(titolo="The budget ceiling stopped a runaway job for the first time", ora="07:40")),
    ("consumi", None, dict(
        titolo="Weekly plan", totale=100, spesi=38, limite=52, riserva=10, fine="Friday at 20:00",
        parti=[{"nome": "Apiary", "spesi": 14, "tetto": 20}, {"nome": "Lumen", "spesi": 11, "tetto": 15},
               {"nome": "Field notes", "spesi": 8, "tetto": 25}, {"nome": "Atlas", "spesi": 5, "tetto": 5}])),
    ("idee", None, dict(titolo="A map of which release broke which project", verdetto="dopo",
                        perche="Almanac already has the data. Worth an afternoon once Apiary ships.",
                        pesi={"money": 1, "thesis": 2, "people": 1})),
]


def scrivi_pagina(conn, ids):
    """Le voci di PAGINA e i token degli ultimi sette giorni."""
    sessioni = {r["title"]: r["session_id"] for r in conn.execute(
        "SELECT title, session_id FROM sessions")}
    for i, (tipo, progetto, campi) in enumerate(PAGINA):
        campi = dict(campi)
        chat = campi.pop("chat", "")
        pagina.scrivi(conn, tipo, project_id=ids.get(progetto), autore=chat, ordine=i,
                      sessione=sessioni.get(chat, ""), agente="claude" if chat else "",
                      scade="mai" if tipo != "consumi" else None, **campi)
    for r in conn.execute("SELECT session_id, started_at, out_tokens FROM sessions "
                          "WHERE started_at > ?", (quando(8),)).fetchall():
        for g, quota in ((0, .6), (1, .4)):
            giorno = (datetime.strptime(r["started_at"], "%Y-%m-%dT%H:%M:%SZ")
                      + timedelta(days=g)).strftime("%Y-%m-%d")
            if giorno <= ORA.strftime("%Y-%m-%d"):
                conn.execute("INSERT OR IGNORE INTO consumo(giorno, session_id, token_out) "
                             "VALUES(?,?,?)", (giorno, r["session_id"], int(r["out_tokens"] * quota)))


def cartella_demo(cwd):
    """Una cartella VERA, sotto `PLANCIA_HOME/lavoro`, al posto di `~/dev/<nome>`:
    una sessione chiusa la cui cartella non esiste piu' e' "persa" (la
    trascrizione si cerca per cartella), e lo stato "chiusa" del task Riprendi
    va mostrato con una che c'e'. Nessun percorso della macchina di chi la crea
    finisce nel repo: sta nell'archivio dimostrativo, che si butta."""
    cartella = store.config.DATA_DIR / "lavoro" / Path(cwd).name
    cartella.mkdir(parents=True, exist_ok=True)
    return str(cartella)


def cartella_claude_config():
    """`PLANCIA_HOME/claude-config`: il CLAUDE_CONFIG_DIR finto sotto cui
    scrivere la trascrizione di `scrivi_trascrizione_chiusa`, mai il vero
    `~/.claude` dell'utente (regola della sessione)."""
    return store.config.DATA_DIR / "claude-config"


def scrivi_trascrizione_chiusa(cwd, session_id):
    """La trascrizione finta per lo stato "chiusa" di riprendi.stato
    (LOTTO-L2-DEMO punto 1): il codice vero la cerca in
    `CLAUDE_CONFIG_DIR/projects/<cartella>/<session_id>.jsonl`, dove
    `<cartella>` è `richiamo.cartella_sessione(cwd)` (lo stesso calcolo che fa
    `riprendi._trascrizione_claude`). Si scrive sotto `PLANCIA_HOME/claude-config`
    invece che nel `~/.claude` vero: per vederla nel server bisogna esportare
    CLAUDE_CONFIG_DIR su questa cartella (il valore lo stampa `main()`), non
    toccare l'archivio vero dell'utente.
    """
    cartella = cartella_claude_config() / "projects" / richiamo.cartella_sessione(cwd)
    cartella.mkdir(parents=True, exist_ok=True)
    riga = {
        "type": "assistant",
        "timestamp": quando(1),
        "message": {"role": "assistant", "content": [
            {"type": "text",
             "text": "The retry budget is wired into the nightly job now: it stops "
                     "after three attempts instead of hammering the queue until morning."}]},
    }
    (cartella / f"{session_id}.jsonl").write_text(json.dumps(riga) + "\n", encoding="utf-8")


def scrivi_config_server():
    """`config.json` nella PLANCIA_HOME finta (correzione del critico 18/09,
    LOTTO-L2-DEMO): il ticker di `plancia.api.serve` gira comunque anche con
    `--no-sync` (quel flag salta solo il sync d'avvio, non il thread che
    rilancia `start_sync` ogni `sync_caldo_minuti`), e un giro caldo durante
    gli scatti rilegge Codex/Claude veri della macchina e ingerisce nomi reali
    nel db dimostrativo. Un `sync_caldo_minuti` alto tiene il ticker fermo
    per ore, quindi non conta più quanto lo script che fa gli scatti resta
    acceso. `motore_riepilogo: template` evita che il primo caricamento di
    Oggi, se la cache del riepilogo per qualche motivo non fa match, lanci un
    `claude -p` vero (plancia/recap.py, default 'claude') dentro l'ambiente
    finto."""
    store.config.save_config({
        "sync_caldo_minuti": 1440,
        "sync_freddo_minuti": 1440,
        "motore_riepilogo": "template",
    })


def main():
    scrivi_config_server()
    conn = store.connect()
    store.init_db(conn)
    store.migrate(conn)
    for tabella in ("events", "sessions", "commits", "tasks", "posts", "knowledge",
                    "repos", "project_links", "projects", "capabilities", "agenda", "runs",
                    "voci", "pagine", "consumo", "spese"):
        conn.execute(f"DELETE FROM {tabella}")

    ids = {}
    for key, nome, kind, prio, pin, riassunto in PROGETTI + AREE + PROGETTI_AREA + SENZA_AREA:
        pid = store.upsert_project(conn, key, nome, kind=kind, priority=prio, pinned=pin,
                                   summary=riassunto, auto=0, _force=True)
        ids[key] = pid
        store.link_project(conn, pid, "repo", key)
        conn.execute("INSERT INTO repos(name, description, visibility, url, pushed_at, "
                     "project_id, updated_at) VALUES(?,?,?,?,?,?,?)",
                     (key, riassunto[:70], "public", f"https://github.com/example/{key}",
                      quando(1), pid, store.now()))

    # Le tre aree (LOTTO-L2-DEMO punto 1): stesso set_parent che usa un uso
    # vero, non un parent_id scritto a mano, così un errore lì lo si vede qui.
    for padre, figli in FIGLI_AREA.items():
        for figlio in figli:
            esito = slot.set_parent(conn, figlio, padre, "l2-demo-aree")
            if not esito["ok"]:
                raise RuntimeError(f"set_parent({figlio}, {padre}): {esito['motivo']}")

    conn.execute("UPDATE projects SET next_action=? WHERE key='atlas'",
                 ("score the fourth model before writing anything up",))
    conn.execute("UPDATE projects SET next_action=? WHERE key='signalworks'",
                 ("decide which two tools get the shared config format",))
    conn.execute("UPDATE projects SET next_action=? WHERE key='fieldcraft'",
                 ("write the packing list once, stop rebuilding it per trip",))
    conn.execute("UPDATE projects SET next_action=? WHERE key='backlot'",
                 ("move the last export script off the machine under the desk",))
    conn.execute("UPDATE projects SET next_action=? WHERE key='gutter'",
                 ("add the disk-full alert before it happens again",))
    conn.execute("UPDATE projects SET next_action=? WHERE key='almanac'",
                 ("log last week's breakage before it is forgotten",))
    conn.execute("UPDATE projects SET next_action=? WHERE key='spindle'",
                 ("fix the timestamp drift on recordings over an hour",))
    conn.execute("UPDATE projects SET status='in pausa' WHERE key='inbox-zero'")
    conn.execute("UPDATE projects SET status='concluso' WHERE key='site'")

    # Ultime attività scaglionate per gli 8 progetti nuovi (LOTTO-L2-DEMO
    # punto 1, correzione del critico 18/09): senza questo, postcard e kiln
    # non hanno nessuna riga in SESSIONI e restano "never" nel pannello
    # Prossimi e nelle card di Progetti. Le tre aree sono padri senza sessioni
    # proprie: si toccano con la data del figlio più recente (min(giorni fa)
    # in SESSIONI), così l'area non sembra più vecchia del lavoro che contiene.
    # I tre progetti senza area (gutter, almanac, spindle) e i due figli nuovi
    # di backlot (postcard, kiln) prendono una data scaglionata a mano, diversa
    # l'una dall'altra: il numero non deve avere senso, deve solo essere distinto.
    store.touch_project(conn, ids["postcard"], quando(3))
    store.touch_project(conn, ids["kiln"], quando(6))
    store.touch_project(conn, ids["gutter"], quando(2))
    store.touch_project(conn, ids["almanac"], quando(10))
    store.touch_project(conn, ids["spindle"], quando(5))
    # signalworks: min(lumen 0, apiary 0, atlas 4) = 0
    store.touch_project(conn, ids["signalworks"], quando(0))
    # fieldcraft: min(field-notes 1, harbour 2, inbox-zero 24) = 1
    store.touch_project(conn, ids["fieldcraft"], quando(1))
    # backlot: min(site 8, postcard 3, kiln 6) = 3
    store.touch_project(conn, ids["backlot"], quando(3))

    for i, (key, titolo, n_user, n_tools, out, giorni) in enumerate(SESSIONI):
        inizio = quando(giorni, 9 + (i % 8))
        # due agenti sullo stesso archivio: uno ogni tre è Codex
        agente = "codex" if i % 3 == 1 else "claude"
        scambi = 4 if (agente == "codex" and i % 6 == 1) else 0
        # una sessione dura: con inizio e fine uguali la colonna Durata dell'app resta vuota
        fine = (datetime.strptime(inizio, "%Y-%m-%dT%H:%M:%SZ")
                + timedelta(seconds=90 * n_user)).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute(
            "INSERT INTO sessions(session_id, project_id, file, cwd, title, first_prompt, "
            "started_at, ended_at, n_user, n_assistant, n_tools, models, tools, "
            "in_tokens, out_tokens, agent, scambi, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (f"demo-{i:03d}", ids[key], "", f"~/dev/{key}", titolo,
             titolo + ". Start from what is already there and do not rewrite the module.",
             inizio, fine, n_user, n_user * 6, n_tools,
             '["claude-opus-5"]' if agente == "claude" else '["gpt-5.4"]',
             '{"Read": 40, "Edit": 12, "Bash": 9}',
             out * 12, out, agente, scambi, store.now()))
        if scambi:
            store.add_event(conn, inizio, "scambio",
                            f"Codex and Claude talked in {titolo}",
                            f"{scambi} messages between agents", ids[key], f"demo-{i:03d}",
                            "codex", dedup=f"x{i}")
        store.add_event(conn, inizio, "sessione", titolo, f"{n_user} messaggi · {n_tools} tool",
                        ids[key], f"demo-{i:03d}", "claude", dedup=f"s{i}")
        store.touch_project(conn, ids[key], inizio)

    for i, (repo, messaggio, giorni) in enumerate(COMMIT):
        data = quando(giorni, 11)
        conn.execute("INSERT INTO commits(repo, sha, message, date, url) VALUES(?,?,?,?,?)",
                     (repo, f"{i:040x}", messaggio, data, ""))
        store.add_event(conn, data, "commit", messaggio, repo, ids[repo], f"c{i}", "github",
                        dedup=f"c{i}")

    for titolo, key, prio, stato, chiuso, due in TASK:
        ts = quando(random.randint(1, 6))
        conn.execute(
            "INSERT INTO tasks(title, body, status, priority, project_id, source, due, "
            "created_at, updated_at, done_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (titolo, "", stato, prio, ids[key], "claude", due, ts, ts,
             quando(chiuso) if chiuso is not None else None))

    # Le tre carte di stato di "Riprendi" (vedi il commento su TASK_RIPRESA):
    # session_id/agent/cwd/host, le colonne che riprendi.stato legge per
    # decidere. Nessun `due`: qui il punto è lo stato di ripresa, non le
    # scadenze scaglionate (quelle sono in TASK, sopra).
    for titolo, key, sid, agent, cwd, host in TASK_RIPRESA:
        ts = quando(1)
        if not host:
            # una sessione "chiusa" si riprende solo se la sua cartella c'e' ancora
            # (riprendi._stato_da): ne serve una vera, dentro l'archivio dimostrativo
            cwd = cartella_demo(cwd)
        conn.execute(
            "INSERT INTO tasks(title, body, status, priority, project_id, source, "
            "session_id, agent, cwd, host, created_at, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (titolo, "", "aperto", 1, ids[key], "claude", sid, agent, cwd,
             host, ts, ts))

    # La trascrizione finta per lo stato "chiusa": vedi scrivi_trascrizione_chiusa.
    chiusa = next(t for t in TASK_RIPRESA if t[2] == "demo-closed-01")
    scrivi_trascrizione_chiusa(cartella_demo(chiusa[4]), chiusa[2])

    for testo, stato, key, fonte in POST:
        ts = quando(random.randint(0, 8))
        conn.execute(
            "INSERT INTO posts(platform, status, text, url, project_id, source_ref, "
            "published_at, created_at, updated_at) VALUES('x',?,?,?,?,?,?,?,?)",
            (stato, testo, "https://x.com/example/status/1" if stato == "pubblicato" else None,
             ids[key], fonte, ts if stato == "pubblicato" else None, ts, ts))

    # Un generatore a parte: aggiungere o togliere schede non deve spostare i numeri
    # casuali di tutto quello che viene dopo nell'archivio.
    caso_memoria = random.Random(41)
    nomi_memoria = {m[0] for m in MEMORIA}
    # I file veri, come li scrive Claude Code: una cartella per progetto con le sue
    # schede e il suo indice MEMORY.md. Stanno nella casa dell'archivio finto (mai in
    # quella del server vero) e il titolo delle schede si legge da li', come si fa
    # con le memorie vere.
    radice_memoria = store.config.DATA_DIR / "memoria-demo"
    shutil.rmtree(radice_memoria, ignore_errors=True)
    indici = {}
    for nome, tipo, key, titolo, descrizione, dettaglio, cartella in MEMORIA:
        vicini = [v for v in LEGAMI_MEMORIA.get(nome, []) if v in nomi_memoria and v != nome]
        corpo = f"# {titolo or nome}\n\n{descrizione}\n"
        if dettaglio:
            corpo += f"\n{dettaglio}\n"
        if vicini:
            corpo += "\nSee also " + ", ".join(f"[[{v}]]" for v in vicini) + ".\n"
        cartella_file = radice_memoria / cartella / "memory"
        cartella_file.mkdir(parents=True, exist_ok=True)
        file = cartella_file / f"{nome}.md"
        file.write_text(f"---\nname: {nome}\ndescription: {descrizione}\nmetadata:\n  type: {tipo}\n---\n\n"
                        + corpo, encoding="utf-8")
        if titolo:
            indici.setdefault(cartella_file, []).append(f"- [{titolo}]({nome}.md) - {descrizione}")
        conn.execute(
            "INSERT INTO knowledge(name, path, scope, description, type, body, links, "
            "project_id, updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (nome, str(file), cartella, descrizione, tipo, corpo,
             json.dumps(vicini), ids.get(key), quando(caso_memoria.randint(1, 20))))
    for cartella_file, righe in indici.items():
        (cartella_file / "MEMORY.md").write_text("\n".join(righe) + "\n", encoding="utf-8")

    for nome, kind, descrizione in [
            ("plancia", "skill", "Read and update Plancia from any session"),
            ("riepilogo", "skill", "The spoken daily recap"),
            ("release", "skill", "Cut a release: changelog, tag, notes"),
            ("morning", "routine", "Daily briefing at 08:45")]:
        conn.execute("INSERT INTO capabilities(name, kind, description, path, meta, updated_at) "
                     "VALUES(?,?,?,?,'{}',?)",
                     (nome, kind, descrizione, f"/demo/{nome}", quando(3)))

    for fonte, chiave, titolo, stato, origine, key, giorni in AGENDA:
        ts = quando(giorni, 10)
        conn.execute(
            "INSERT INTO agenda(fonte, chiave, titolo, dettaglio, stato, stato_origine, "
            "agente, sessione, project_id, creato_at, aggiornato_at, visto_at) "
            "VALUES(?,?,?,'',?,?,?,'',?,?,?,?)",
            (fonte, chiave, titolo, stato, origine, fonte, ids[key], ts, ts, store.now()))

    # i task di Plancia stanno sulla lavagna come gli altri: la lavagna esiste
    # proprio per non dover guardare in tre posti diversi
    for r in conn.execute("SELECT id, title, status, project_id, updated_at FROM tasks"):
        if r["status"] == "fatto":
            continue
        conn.execute(
            "INSERT INTO agenda(fonte, chiave, titolo, dettaglio, stato, stato_origine, "
            "agente, sessione, project_id, task_id, creato_at, aggiornato_at, visto_at) "
            "VALUES('plancia',?,?,'',?,?,'plancia','',?,?,?,?,?)",
            (f"t{r['id']}", r["title"], r["status"], r["status"], r["project_id"], r["id"],
             r["updated_at"], r["updated_at"], store.now()))

    for i, (agente, modo, prompt, key, stato, esito, token, costo, ore) in enumerate(LANCI):
        inizio = (ORA - timedelta(hours=ore)).strftime("%Y-%m-%dT%H:%M:%SZ")
        fine = (ORA - timedelta(hours=ore, minutes=-4)).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute(
            "INSERT INTO runs(agente, modo, prompt, cwd, stato, inizio, fine, sessione, "
            "esito, log, token, costo) VALUES(?,?,?,?,?,?,?,'',?,'',?,?)",
            (agente, modo, prompt, f"~/dev/{key}", stato, inizio, fine, esito, token, costo))
        store.add_event(conn, fine, "lancio", prompt,
                        f"{agente} · {stato}", ids[key], f"r{i}", agente, dedup=f"r{i}")

    # un repo con roba non committata: e' il segnale che fa nascere una proposta
    conn.execute("UPDATE repos SET dirty=7, branch='main', local_path='~/dev/lumen' "
                 "WHERE name='lumen'")

    store.set_meta(conn, "demo", "1")
    store.set_meta(conn, "onboarding_fatto", "1")
    store.set_meta(conn, "last_sync_end", store.now())
    store.rebuild_search(conn)
    scrivi_pagina(conn, ids)
    conn.commit()
    scrivi_turni(conn)

    # Il riepilogo lo scrive il motore a modello sui dati finti, così quello che
    # si vede negli screenshot è davvero quello che l'app produce.
    from plancia import recap  # noqa: E402
    recap.build(conn, lang="en", engine="template", cache=True)
    conn.close()
    print(f"archivio dimostrativo pronto in {store.config.DB_PATH}")
    print(f"per vedere lo stato \"chiusa\" (task Riprendi): "
          f"export CLAUDE_CONFIG_DIR={cartella_claude_config()}")


if __name__ == "__main__":
    main()

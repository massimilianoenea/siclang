# Il servizio e il driver — sic-driver@0.1 (bozza)

Ogni target genera l'applicazione come un **servizio senza trasporto**: le operazioni,
le query, i permessi e le attività pianificate della specifica, chiamati per nome con
valori JSON, uguali in ogni target e nell'interprete di riferimento. Come l'applicazione
si raggiunge da fuori (HTTP, WebSocket, gRPC, una coda, una riga di comando) è una scelta
del progetto, scritta in `native/` con le librerie che il progetto sceglie
([`native.md`](native.md)).

`sic` controlla il servizio attraverso un **driver**: un programma che ogni pack genera,
che legge un oggetto JSON per riga su stdin e risponde con uno per riga su stdout. Le
regole stanno in un solo posto,
[`targets/driver/contract.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/driver/contract.py), e vengono tutte dalla IR:
le leggono il pack TypeScript, il pack Rust e l'interprete di riferimento
([`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)), così `sic` non distingue i tre.

## Il servizio

| | TypeScript | Rust |
| --- | --- | --- |
| Si crea con | `createService(app, options)` (`calls.ts`) | `calls::start(options, database, integrations)` (`src/calls.rs`) |
| Un'operazione o una query | `service.call(nome, input, { user, now })` | `service.call(nome, input, Who { user, now, .. })` |
| Il permesso da solo | `service.allowed(nome, input, who)` | `service.allowed(nome, input, who)` |
| Un'attività pianificata | `service.schedule(nome)` | `service.schedule(nome, None)` |
| Cosa espone | `service.calls`, `service.schedules` | `service.operations`, `service.schedules` |

La risposta è il valore (`null` senza output) o l'errore, con il suo codice, il testo e
la riga della specifica (`at`). Le opzioni sono i due punti d'aggancio del progetto:
`report`, che riceve gli incidenti degli errori inattesi ([`autofix.md`](autofix.md)), e
`observe`, che vede ogni unità della specifica che gira
([`observability.md`](observability.md)). Le chiamate girano insieme, ognuna nella sua
transazione serializzabile: in TypeScript come promesse, in Rust sul thread di chi chiama,
con uno store suo preso dal database. Quante insieme lo decide il trasporto del
progetto, e con loro le connessioni che il suo pool dà.

`user` è nessuno (`null`), l'id di un `User` che esiste, oppure `{"email": e}`: l'email
che il login del progetto ha verificato porta al `User` con quella email. Un utente che
non è un `User` è `unauthenticated`. `now` è l'orologio, se manca, o un istante.

## Il driver

`node driver.ts` (TypeScript) e `cargo run --bin driver` (Rust) costruiscono
l'applicazione su uno store nuovo: in memoria, oppure, con `SIC_DATABASE_URL`, in uno
schema Postgres suo, cancellato all'uscita (in Rust con la feature `postgres`). Le
integrazioni non sono collegate: ogni chiamata fallisce e decide `on_failure`, come
nell'interprete. La prima riga è `{"ready": "sic-driver@0.1", "target": "<pack>"}`; il
driver finisce con la fine di stdin.

Le risposte vanno su stdout, oppure, se `SIC_DRIVER_OUT` nomina un descrittore di file,
lì: `sic` ne apre sempre uno (su macOS e Linux), così stdout resta del codice del
progetto che gira nello stesso processo, e un logger che scrive su stdout (pino,
`tracing_subscriber::fmt`, il `logger()` di Hono) non rompe il protocollo. Quello che il
progetto scrive su stdout e stderr `sic` lo mostra quando un driver si ferma.

| Richiesta | Risposta |
| --- | --- |
| `{"call": Nome, "input": v, "user": u, "now": t}` | l'output dell'operazione o della query, o `null` |
| `{"allowed": Nome, "input": v, "user": u, "now": t}` | `true` o `false`: il permesso da solo, senza i passi |
| `{"seed": Entità, "values": {...}, "state": s}` | l'id di un record scritto direttamente, come `given` negli esempi |
| `{"dump": null}` | tutti i record, per entità: `{Entità: [record, ...]}`, ogni record con il suo `id` |
| `{"schedule": Nome, "now": t}` | `null`: l'attività eseguita adesso |
| `{"pin": {"user": u, "now": t}}`, `{"pin": null}` | da qui in poi ogni chiamata gira come quell'utente a quell'ora, chiunque la faccia (anche il trasporto del progetto); `null` toglie il fermo |
| `{"serve": {"port": n}}` | l'indirizzo su cui ascolta il trasporto del progetto, avviato sullo stesso servizio |
| `{"session": {"user": record}}` | quello che serve al browser per essere quell'utente per il login del progetto (il suo aggancio `session`, [`native.md`](native.md)); `no_such_call` se il progetto non l'ha |

Ogni risposta è `{"ok": valore}` oppure `{"error": codice, "detail": testo, "at": riga
o null}`. I controlli vengono in quest'ordine: l'ora, l'utente, il nome, l'input.

`allowed` valuta `permission` nella IR: l'`allow` dell'operazione e, per un'operazione
del `crud`, la regola sul record (`allow: is_member(record.household)` diventa
`is_member(input.record.household)`). Servono solo gli input che il permesso legge:
quelli si controllano come li controlla l'operazione (un record deve esistere, altrimenti
`not_found`); gli altri possono mancare. Senza utente la risposta è `false`. Un permesso
che lascia passare non dice che l'operazione riuscirà: le sue altre regole (`require`,
le transizioni) un'interfaccia le legge dai dati.

`pin` e `serve` servono al gate delle schermate ([`screens.md`](screens.md)): il driver
avvia il trasporto del progetto, scrive i record dell'esempio e fissa l'attore e l'ora
dell'esempio, così le schermate girano sul server vero del progetto qualunque cosa dica
il suo login. Non sono mai per la produzione: il driver non è il server del progetto.

## I valori in JSON

| Tipo nella specifica | In JSON |
| --- | --- |
| `Text`, `Email`, alias di testo | stringa, così come è scritta (`case: insensitive` cambia solo i confronti) |
| `Integer` | numero senza parte decimale, fino a 2^53 - 1 (`5.0` vale `5`) |
| `Decimal` | numero finito |
| `Boolean` | `true` o `false` |
| `Date` | `"2026-12-05"`: un giorno vero scritto `AAAA-MM-GG`, altrimenti `invalid_input` |
| `Timestamp` | `"2026-12-03T10:00:00.000Z"`: in ingresso anche senza millisecondi, in uscita sempre con |
| `Duration` | millisecondi, intero |
| stati ed enum | stringa, uno dei valori |
| riferimento a un record | il suo id, intero (o testo: sotto) |
| `list<...>`, `many<...>` | array |
| struct | oggetto con esattamente i suoi campi |
| `page<E>` (in uscita) | `{"items": [record], "next": id o null}` |

Un valore `null` o assente è assente: vale il default dell'input, un valore facoltativo
è `null`, uno obbligatorio è un errore. Una chiave che l'input non ha è un errore.

**In uscita i record sono interi.** Se l'output è un record, o una lista di record, il
servizio restituisce `{"id", <campi>, "state"}` invece del solo id. I record sono letti
dentro la transazione dell'operazione, prima delle reazioni, e i riferimenti che
contengono restano id.

**Gli stessi valori in JSON Schema.** `sic build` scrive anche
`.sic/build/sic-api.schema.json` (draft 2020-12, D41): in `$defs` un record per entità,
le struct e gli enum, e per ogni chiamata `<Nome>Input`, `<Nome>Output` e `<Nome>Error`
(i codici con cui può rispondere). È traduzione meccanica della specifica: se e con che
strumento ricavarne i tipi dell'interfaccia (json-schema-to-typescript, quicktype, typify)
lo decide il progetto, e SicLang non genera client né funzioni per una libreria
dell'interfaccia. `tests/check_api_schema.py` controlla, sulle sessioni casuali dei due
esempi, che ogni input accettato e ogni risposta stiano nello schema.

**Le query a pagine** ([`syntax.md`](syntax.md#query-a-pagine)) prendono anche `after`,
l'id dell'ultimo record della pagina prima, e `limit`. Per la pagina dopo si rimanda la
stessa chiamata con `"after": next`; quando `next` è `null` le pagine sono finite. Su
Postgres la pagina la taglia il database quando sa dire tutta la lettura
([`targets/postgres/plan.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/postgres/plan.py), `Model.page`).

## Errori

I codici sono quelli della IR (ogni operazione elenca i suoi in `errors`: quelli che la
specifica dichiara, come `already_member`, e quelli del linguaggio, `forbidden`,
`not_found`, `conflict`, `invalid_transition`, `restricted`, `invalid_output`, `internal`), più tre del
driver: `invalid_input` quando un valore non è del suo tipo, `unauthenticated` per un
utente che non è un `User`, `no_such_call` per un nome che l'applicazione non ha. In più
`retry`: le chiamate girano insieme, ognuna nella sua transazione serializzabile, e
quando il database ne abbandona una per un'altra che toccava gli stessi dati (un
conflitto di serializzazione o un deadlock) la chiamata non ha scritto niente. Se e
quando riprovarla lo decide il chiamante: il trasporto del progetto, con la politica che
sceglie.

Prima che l'operazione parta, l'input si controlla tutto contro i suoi tipi (forma, tipi
JSON, campi obbligatori, chiavi in più): ogni errore qui è `invalid_input`. Poi
l'operazione controlla vincoli e record nell'ordine del suo input, come in ogni target.
`at` è la riga della regola che ha rifiutato, o del passo che girava per un errore
inatteso. Il `detail` cambia tra i target: si guarda `error` (e, nella verifica, `at`).

Un errore dichiarato dalla specifica parla di alcuni input: `bad_interval` di
`starts_at` ed `ends_at`. La IR li elenca per ogni operazione in `error_fields`, così
un'interfaccia mostra il messaggio accanto ai campi giusti.

I codici di stato HTTP, i messaggi per le persone e quanto dell'errore far vedere fuori
sono scelte del trasporto del progetto.

## Il trasporto del progetto

Il progetto scrive in `native/` il suo trasporto e il suo avvio, con le librerie che
sceglie, e passa al servizio le sue opzioni. Se vuole che il gate delle schermate giri
sul suo server, scrive anche l'aggancio `serve` (`native/typescript/serve.ts`,
`native/rust/src/serve.rs`): una funzione che avvia il trasporto su un servizio, su una
porta, e restituisce l'indirizzo. Il driver la chiama per `{"serve": ...}`.

I due esempi hanno scelto HTTP, con le stesse rotte:

| | La lista della spesa (TypeScript) | Le sale riunioni (Rust) |
| --- | --- | --- |
| Trasporto | `serve.ts`, con Hono | `src/serve.rs`, con axum e tokio |
| Avvio | `main.ts` (`npm start`) | `src/bin/server.rs` (`cargo run --features postgres --bin server`) |
| Login | `authenticate.ts`, con jose (OIDC) | `src/authenticate.rs`, con jsonwebtoken |

Le rotte sono `POST /operations/<Nome>`, `POST /queries/<Nome>` e `POST
/allowed/<Nome>`, con l'input nel corpo; gli errori sono `{"error", "detail"}` con uno
stato per codice (400 per `invalid_input`, 401 per `unauthenticated` e per `forbidden`
senza utente, 403, 404, 409, 422 per gli errori dichiarati, 500 per `internal` e `invalid_output`). L'interfaccia è tipata
da `ui/openapi.json`, che descrive queste rotte ed è un file del progetto come loro.

## La verifica

Il contratto è quello su cui lavora `sic verify` ([`verify.md`](verify.md)): avvia i
driver dei target, in memoria e su Postgres, manda a tutti e all'interprete le stesse
richieste casuali, valide e rotte, e confronta ogni risposta (con la riga di ogni
errore) e, dopo ogni richiesta, tutti i dati (`dump`). Lo stesso fanno `sic fix`, che
riproduce un incidente, e il gate di `sic lock`.

`sic` avvia ogni driver con `SIC_DRIVER=1`: il codice del progetto sa che le richieste
sono di `sic` e non di persone (gli esempi, per esempio, non tengono gli incidenti che
nascono lì). Un driver che non risponde entro `SIC_DRIVER_TIMEOUT` secondi (120 se non
è dato) viene fermato e la richiesta conta come fallita: un servizio bloccato è un
errore, non un'attesa senza fine. Quando `sic` ferma un driver, ferma anche i processi
che ha avviato.

Gli id sono opachi: unici per entità, stabili. Il contratto non promette che siano
consecutivi, né che vengano da un solo contatore, né che coincidano con quelli
dell'interprete: la verifica confronta a meno di una corrispondenza uno a uno tra i due.
Sono interi, oppure testo (UUID, chiavi di testo) se la riga `ready` lo dice con
`"ids": "text"`. Un id della forma giusta che il driver non ha dato è un record che non
esiste (`not_found`); un riferimento dell'altra forma è `invalid_input`. `sic verify`, il
gate delle schermate e `sic fix` appaiano gli id senza guardarne la forma: la prova
(`tests/check_ids.py`) mette davanti al driver TypeScript un driver che dà id come
`"t103"`.

## Fuori da SicLang

Il trasporto (HTTP, WebSocket, gRPC…), i codici di stato, il documento OpenAPI, il login
e le sessioni (OIDC, Better Auth, Auth.js…), CORS, i limiti sul corpo, lo scheduler, la
telemetria e il deploy non fanno parte di SicLang: le librerie affermate li fanno già, e
l'AI li collega nel progetto quando servono. SicLang dà il servizio e i suoi punti
d'aggancio; le regole d'ingresso («entrano solo le email @azienda.it») vanno nella
specifica, dove gli esempi le provano.

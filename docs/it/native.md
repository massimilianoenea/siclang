# Il codice del progetto: `native/`

La specifica dice cosa fa l'applicazione. Quello che non dice, e che serve per metterla
in funzione, è codice del progetto: come la si raggiunge da fuori (HTTP, WebSocket, una
coda), chi fa una richiesta (il login), come si raggiungono i servizi esterni delle
integrazioni, quando partono le attività pianificate, dove finiscono gli incidenti e la
telemetria, come si avvia il processo. Lo scrive l'AI, come la specifica e le schermate,
con le librerie scelte per quel progetto, e sta in `native/<target>/`.

```text
examples/shopping-list/
  project.yaml
  spec/
  ui/
  native/
    typescript/
      package.json        # le dipendenze e lo script di avvio del progetto
      main.ts             # l'avvio: lo store, il servizio, il trasporto, lo scheduler
      serve.ts            # il trasporto: HTTP con Hono
      authenticate.ts     # chi fa la richiesta: un token OIDC, con jose
      integrations.ts     # ProductLocator: il servizio del catalogo
      schedules.ts        # le attività pianificate, con croner
      incidents.ts        # dove finiscono gli incidenti: un file JSON ciascuno
      tracing.ts          # gli span, con l'API di OpenTelemetry
      native.test.ts      # i test di questo codice
```

`sic build` copia `native/<target>/` nel build, agli stessi percorsi, accanto al codice
generato, e non scrive mai in `native/`. Copia ogni file byte per byte (anche immagini,
font, certificati, `.npmrc`) tranne i segreti locali (`.env*`), le dipendenze e i build
degli strumenti (`node_modules/`, `target/`) e, se il progetto sta in un repository git,
quello che git ignora (`.gitignore`, chiesto a `git check-ignore`). Il compilatore del target controlla tutto
insieme (`tsc --strict`, `cargo build`), e i test del progetto girano con quelli della
specifica (`node --test`, `cargo test`).

## Cosa genera il pack, cosa scrive il progetto

Il pack genera l'applicazione come un **servizio senza trasporto** ([`driver.md`](driver.md)):
le operazioni, le query, i permessi e le attività pianificate, chiamati per nome con
valori JSON. Genera anche il driver con cui `sic` lo controlla. Non genera nessun server,
nessun punto d'ingresso, nessun login: il progetto li scrive con i pezzi che il pack gli dà.

| | TypeScript | Rust |
| --- | --- | --- |
| Il servizio | `createService(app, { report, observe })` (`calls.ts`) | `calls::start(Options { report, observe }, database, integrations)` (`src/calls.rs`) |
| L'applicazione | `new App(store, integrations)` (`app.ts`) | per ogni chiamata, dal servizio; nei test `App::new()`, `App::with(store, integrations)` (`src/app.rs`) |
| Lo store | `DrizzleStore.connect(url o pool, tabelle, riferimenti, onError)`, con un pool node-postgres configurato dal progetto e la funzione che riceve gli errori del pool (senza, vanno su stderr e il processo resta in piedi); o `new DrizzleStore(db, ...)` con qualunque database Drizzle per Postgres creato dal progetto (node-postgres, postgres.js, Neon, PGlite) | il database, che dà uno store a ogni chiamata: `Memory::default()`, o una chiusura `Fn() -> Res<Box<dyn Store>>` che restituisce `PgStore::lent(connessione)` con una connessione del pool del progetto (r2d2, deadpool…), `PgStore::from_client(client)` o `PgStore::connect(url)` |
| Le integrazioni | il tipo `Integrations` di `model.ts` | la struct `Integrations` di `src/app.rs` |
| Le attività | `service.schedules` (nome, cron, fuso) e `service.schedule(nome)` | `service.schedules` e `service.schedule(nome, None)` |
| Gli incidenti | l'opzione `report(incident)` | `Options::report` |
| L'osservazione | l'opzione `observe` ([`observability.md`](observability.md)) | `Options::observe` |
| Le reazioni | l'opzione `dispatch(run)` | `Options::dispatch` |
| Chi chiama | `{ user, now }`: nessuno, l'id di un `User`, o `{ email }` | `Who { user, now, context }` |
| La fine | `service.close()` | `service.stop()`, o `service.stop_within(Some(durata))`, che restituisce `false` se allo scadere ci sono ancora chiamate in corso |

Il servizio risponde con il valore o con l'errore, con il suo codice e la riga della
specifica. Le chiamate girano insieme, ognuna nella sua transazione serializzabile; una
che il database abbandona per un'altra che toccava gli stessi dati risponde `retry`
senza aver scritto niente ([`driver.md`](driver.md)). Il progetto decide tutto il resto:
come arrivano le richieste, quante insieme, il pool e le sue dimensioni, se e quando
riprovare un `retry`, chi è l'utente, quali codici di stato, cosa far vedere di un
errore, quante istanze, come si ferma.

## Gli agganci `serve` e `session`

Due soli file di `native/` il codice generato li chiama per nome. Il primo è il trasporto, se il
progetto vuole che il gate delle schermate giri sul suo server
([`screens.md`](screens.md)). Se esiste, il driver generato lo importa e lo avvia sul
proprio servizio quando `sic` glielo chiede (`{"serve": {"port": n}}`).

| Target | File | Cosa esporta |
| --- | --- | --- |
| TypeScript | `serve.ts` | `serve(service: Service<App>, options: { port: number }): Promise<string>`: l'indirizzo su cui ascolta |
| Rust | `src/serve.rs` | `pub fn serve(service: Service, port: u16) -> Result<String, String>`: l'indirizzo; il trasporto gira sui suoi thread |

Il trasporto usa lo stesso servizio dell'avvio vero: il driver gli dà uno store nuovo e
fissa l'utente e l'ora di ogni chiamata (`pin`), così le schermate girano qualunque cosa
dica il login del progetto. Senza `serve` il gate delle schermate non ha un server su cui
girare e lo dice.

Il secondo, facoltativo, serve quando il login del progetto ferma una richiesta prima del
servizio (un 401 del trasporto, un'interfaccia che rimanda alla pagina di accesso senza
sessione): dato l'utente di un esempio, dice cosa serve al browser per esserlo. Il gate lo
chiede per l'attore di ogni esempio (`{"session": {"user": record}}`, il record del `User`
o `null`) e lo mette nel browser prima di aprire la schermata. Come si fa una sessione
(un token firmato con una chiave di prova, un cookie del server, una voce di
`localStorage`) lo decide il progetto con la sua libreria di login: SicLang chiede solo il
risultato, e non si toglie il login sotto il gate.

| Target | File | Cosa esporta |
| --- | --- | --- |
| TypeScript | `session.ts` | `session(service: Service<App>, user: Record<string, unknown> \| null): Promise<Session>` (`Session` da `drive.ts`) |
| Rust | `src/session.rs` | `pub fn session(service: &Service, user: Value) -> Result<Value, String>` |

La sessione è `{"headers": {...}, "cookies": [{"name", "value", "url"?}], "storage": {...}}`,
ogni parte facoltativa: le intestazioni vanno su ogni richiesta del browser, i cookie
sull'indirizzo dell'interfaccia (o su quello che dicono), le voci in `localStorage` prima
degli script della pagina.

## Le tabelle del progetto

Il codice del progetto può avere tabelle sue nello stesso database (le sessioni di una
libreria di login, per esempio). `sic migrate` gestisce solo lo schema della specifica
([`migrations.md`](migrations.md)) e non tocca le altre tabelle: quelle le crea e le
migra il progetto, con lo strumento che sceglie, con nomi che non si scontrano con quelli
delle entità.

## Gli altri pezzi, negli esempi

Tutto il resto lo collega il punto d'ingresso del progetto; i nomi dei file sono scelte
degli esempi, non regole.

**Il login** risponde alla domanda «chi è l'utente di questa richiesta?» per il trasporto
del progetto: nessuno, l'id di un `User`, o l'email che la libreria di login ha
verificato. La specifica conosce un utente per la sua `email`, che è unica, e il servizio
cerca il `User` con quella email; un'email che nessun `User` ha è `unauthenticated`.
Chi crea le righe di `User` lo decide il progetto: il login alla prima entrata, o un
comando di amministrazione, scrivendole con il `seed` del servizio. Un'operazione della
specifica non le crea (E0216). Il
login vero (OIDC, sessioni, cookie) usa una libreria affermata: `jose` nella lista della
spesa, `jsonwebtoken` nelle sale riunioni. Le regole su chi può entrare («solo le email
@azienda.it») stanno invece nella specifica, dove gli esempi le provano.

**Le integrazioni** collegano quelle che la specifica dichiara ai servizi veri: un oggetto
con un'implementazione per ognuna, del tipo che il codice generato definisce, passato
all'`App`. La specifica dice cosa succede quando il servizio non risponde (`on_failure`);
il codice del progetto chiama il servizio. Senza integrazioni ogni chiamata fallisce e
decide `on_failure`: è così che girano il driver e l'interprete.

**Le attività pianificate**: il servizio dice *quando* (per ognuna il nome, un'espressione
cron `minuto ora giorno mese giorno-della-settimana` e il fuso del manifest) e le esegue
quando gli si chiede. Il *come* è del progetto: `croner` nella lista della spesa, il crate
`cron` con `chrono-tz` nelle sale riunioni; altrove pg-boss, cron di sistema, un CronJob
di Kubernetes che chiama un comando del progetto, oppure niente. Con più istanze è lo
scheduler scelto a dire chi esegue.

**Gli incidenti**: l'opzione `report` riceve l'incidente di ogni chiamata che fallisce in
modo inatteso, un documento `sic-incident/0.1` con la chiamata, la riga della specifica e
i record letti, e lo tiene dove il progetto sceglie: un file, un bucket, una tabella, il
servizio di error tracking. `sic fix` ne legge uno ([`autofix.md`](autofix.md)). Senza
`report` l'incidente non si prepara. Riceve anche l'incidente di una reazione che
fallisce in modo inatteso dopo il commit della sua operazione, che invece risponde (il
campo `reaction`). In Rust gira sul thread della chiamata prima che risponda: un `report`
lento la trattiene, e conviene che passi il lavoro a un altro thread.

**Le reazioni**: senza altro, le reazioni di una chiamata girano dopo il suo commit e
prima che risponda, ognuna nella sua transazione. La specifica dice solo che vengono dopo
l'operazione, nell'ordine degli eventi: quando farle partire è del progetto. L'opzione
`dispatch` riceve le reazioni di ogni transazione come un lavoro da eseguire una volta, e
il progetto lo esegue quando vuole: in una coda sua, su un altro thread, dopo la
risposta. Una reazione che fallisce in modo inatteso fa comunque il suo incidente.
Il driver non la usa mai: `sic verify` confronta i dati dopo ogni richiesta.

**L'osservazione**: l'opzione `observe` vede ogni unità della specifica che gira
([`observability.md`](observability.md)). Gli esempi ne fanno span con l'API di
OpenTelemetry; un altro progetto potrebbe scrivere log, contare, o non guardare niente.

**L'avvio**: `main.ts` (lo script `start` di `package.json`) e `src/bin/server.rs` (un
`[[bin]]` di `Cargo.toml`) leggono `DATABASE_URL` e `PORT`, creano lo store e il servizio
con le opzioni, avviano il trasporto e lo scheduler, e si fermano con SIGINT o SIGTERM.
Un altro progetto aggiunge TLS, CORS, limiti, più processi, un pool suo, un altro
listener: è codice suo.

Qualunque altro file di `native/` è libero: moduli del progetto, test, configurazione.
In Rust un file `src/<nome>.rs` (o `src/<nome>/mod.rs`) diventa un modulo della crate.

## Le regole

- **Un file di `native/` non può avere il percorso di un file generato** (`E0510`): il
  codice generato è quello della specifica, e cambia solo con lei.
- **I manifest si uniscono**: quello che `native/typescript/package.json` e
  `native/rust/Cargo.toml` aggiungono va in quelli generati: dipendenze di ogni tipo,
  script, feature con nomi nuovi, profili, binari, `[patch]`, qualunque tabella o chiave
  che il pack non scrive. Una versione che il pack fissa, o uno script del pack, il
  progetto la può cambiare: il build lo segnala (`warning: E0511`) e decidono i gate
  (`tsc`, i test, `sic verify`). In `[package]` il progetto scrive quello che vuole
  (`edition`, `rust-version`, `description`, `license`...) tranne `name`. Restano del pack
  il nome e il tipo del pacchetto e le sue feature (`error: E0511`).
- Senza `native/` il build è il servizio e il driver, senza un modo di raggiungerli da
  fuori: `sic verify` e `sic test` funzionano lo stesso.

## Gli esempi

- [`examples/shopping-list/native/typescript`](https://github.com/massimilianoenea/siclang/tree/main/examples/shopping-list/native/typescript):
  HTTP con Hono, il login con un token firmato dal fornitore d'identità (le chiavi da
  `AUTH_JWKS_URL`), ProductLocator con `fetch` verso `PRODUCT_LOCATOR_URL`, croner, gli
  incidenti su file, gli span con OpenTelemetry, e i loro test.
- [`examples/meeting-rooms/native/rust`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms/native/rust): HTTP con
  axum e tokio, il login con un token ES256 (la chiave da `AUTH_PUBLIC_KEY`) e il suo
  test, che passa da `service::identify`, la stessa funzione che il servizio usa; cron,
  gli incidenti, gli span.

## La prova

[`tests/check_native.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_native.py), su copie dei due esempi: il build
copia il codice del progetto (un'immagine byte per byte) e il driver collega `serve` solo se c'è; le dipendenze si
aggiungono a quelle del pack, e una versione fissata dal pack diventa quella del progetto
con un avviso; senza `native/` non cambia niente; `E0510` ferma il build, e così `E0511`
su `[package]` o su una feature del pack; il punto d'ingresso del progetto compila;
`tsc --strict`, `node --test` e `cargo test` passano, e un'email data dal login porta al
suo `User` (un'email sconosciuta è `unauthenticated`).

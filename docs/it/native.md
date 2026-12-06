# Il codice del progetto: `native/`

Questa pagina dice cosa scrive un progetto oltre alla specifica e alle schermate: il backend
e tutto quello che gli sta intorno. La leggono quelli che costruiscono o rivedono il codice
di un progetto.

La specifica dice cosa fa l'applicazione. Tutto quello che la fa funzionare è codice del
progetto (D52). Lo scrive l'AI, come la specifica e le schermate, nel linguaggio e con le
librerie scelte per quel progetto. Sta in `native/<target>/`, dove `<target>` è un nome che
il progetto sceglie (`typescript`, `python`).

```mermaid
flowchart LR
    SIC["sic"] -- "SIC_IR" --> DR["driver"]
    SIC -- "richieste, una riga JSON ciascuna" --> DR
    DR --> RT["runtime<br/>(la semantica del linguaggio)"]
    RT --> APP["applicazione<br/>(cosa fa ogni operazione)"]
    APP --> ST[("store")]
    MAIN["main: avvio"] --> TR["trasporto<br/>e login"]
    TR --> APP
    MAIN --> SC["scheduler"]
    SC --> APP
```

```text
examples/shopping-list/
  project.yaml            # backend: the build and the drivers
  spec/
  ui/
  native/
    typescript/
      package.json        # the project's dependencies and start script
      runtime.ts          # the language's semantics, read from the IR (runtime.md)
      app.ts              # what each operation, query, reaction, schedule and logic does
      ordering.ts         # the logic OrderForShopping
      stores.ts           # where the records are kept: memory, SQLite with node:sqlite
      driver.ts           # sic-driver@0.1, for sic
      main.ts             # startup: the store, the service, the transport, the scheduler
      serve.ts            # the transport: HTTP with Hono
      authenticate.ts     # who makes the request: an OIDC token, with jose
      integrations.ts     # ProductLocator: the catalog service
      schedules.ts        # the scheduled tasks, with croner
      incidents.ts        # where incidents end up: one JSON file each
      native.test.ts      # the tests of this code
```

SicLang non genera niente, non copia niente e non scrive mai in `native/`. `sic` conosce il
backend solo attraverso il manifest: il comando che lo costruisce e i comandi che avviano i
suoi driver ([`driver.md`](driver.md#il-backend-in-projectyaml)). Lo controlla solo attraverso
quei driver ([`verify.md`](verify.md)). File, nomi, linguaggio e librerie sono del progetto.

## Il backend

Cosa contiene lo sceglie il progetto. Gli esempi lo dividono così; un altro progetto può non
farlo:

- **il runtime della semantica del linguaggio**: tipi e vincoli, il modello degli errori con
  la riga di ogni regola letta dalla IR, l'ordine dei controlli, le transazioni, le chiavi
  `unique` e le invarianti, le letture e il loro ordine. Segue [`runtime.md`](runtime.md) e
  non sa niente del dominio del progetto. SicLang non ne fornisce nessuno: lo scrive l'AI,
  una volta per progetto, nel linguaggio del progetto;
- **l'applicazione**: cosa fa ogni operazione, query, reazione e attività pianificata, e il
  codice di ogni `logic`, scritto dalla specifica sopra il runtime. Nessuna riga della
  specifica si scrive a mano: ogni `at` viene dalla IR;
- **gli store**: dove si tengono i record. Gli esempi usano la memoria o un file SQLite; un
  altro progetto sceglie Postgres, uno store chiave-valore, dei file;
- **il driver**: un programma che mette il backend dietro `sic-driver@0.1` su uno store nuovo,
  uno per ogni store che il progetto vuole verificato.

Quando la specifica cambia, l'AI cambia il backend, e `sic verify` dice se fa ancora quello
che la specifica dice.

## Gli agganci `serve` e `session`

Due richieste del driver servono al gate delle schermate ([`screens.md`](screens.md)). Il
progetto risponde con il suo codice.

**`serve`** avvia il trasporto del progetto sullo stesso backend su cui gira il driver, sulla
porta che `sic` dà, e risponde con l'indirizzo su cui ascolta. Il driver fissa l'utente e
l'ora di ogni chiamata (`pin`), così le schermate girano sul server vero del progetto
qualunque cosa dica il suo login. Un driver che risponde `no_such_call` non ha un trasporto, e
il gate lo dice.

**`session`** è facoltativo. Serve quando il login del progetto ferma una richiesta prima del
backend (un 401 del trasporto, un'interfaccia che rimanda alla pagina di accesso se non c'è
una sessione). Dato l'utente di un esempio, dice cosa serve al browser per essere quell'utente.

- Il gate lo chiede per l'attore di ogni esempio (`{"session": {"user": record}}`, il record
  del `User` o `null`) e mette il risultato nel browser prima di aprire la schermata.
- Come si fa una sessione (un token firmato con una chiave di prova, un cookie del server, una
  voce di `localStorage`) lo decide il progetto con la sua libreria di login. SicLang chiede
  solo il risultato; il login non si toglie sotto il gate.
- Un driver che non ce l'ha risponde `no_such_call`.

La sessione è `{"headers": {...}, "cookies": [{"name", "value", "url"?}], "storage": {...}}`,
ogni parte facoltativa. Le intestazioni vanno su ogni richiesta del browser, i cookie
sull'indirizzo dell'interfaccia (o su quello che nominano), le voci in `localStorage` prima
degli script della pagina.

| Esempio | `serve` | `session` |
| --- | --- | --- |
| La lista della spesa | `serve.ts`, importato da `driver.ts` | nessuno: il suo login lascia passare l'attore fissato |
| Le sale riunioni | `serve.py` | `session.py`: un token bearer per l'email dell'utente, firmato con la chiave del login |

## Gli altri pezzi, negli esempi

Tutto il resto lo collega il punto d'ingresso del progetto. I nomi dei file sono scelte degli
esempi, non regole.

- **Il login** risponde alla domanda «chi è l'utente di questa richiesta?» per il trasporto
  del progetto: nessuno, un `User`, o l'email che la libreria di login ha verificato. La
  specifica conosce un utente per la sua `email`, che è unica. Il backend cerca il `User` con
  quella email; un'email che nessun `User` ha è `unauthenticated`. Chi crea le righe di `User`
  lo decide il progetto (il login alla prima entrata, o un comando di amministrazione);
  un'operazione della specifica non le crea (E0216). Gli esempi usano librerie affermate:
  `jose` (OIDC) nella lista della spesa; nelle sale riunioni, solo la libreria standard, un
  token HS256 controllato con `hmac`. Le regole su chi può entrare («solo le email
  @azienda.it») stanno invece nella specifica, dove gli esempi le provano.
- **Le integrazioni** collegano quelle che la specifica dichiara ai servizi veri. La specifica
  dice cosa succede quando un servizio non risponde (`on_failure`); il codice del progetto
  chiama il servizio e decide quanto aspettare. Senza un collegamento ogni chiamata fallisce e
  decide `on_failure`: così girano i driver e l'interprete.
- **Le attività pianificate**: la IR dice *quando* (per ognuna un'espressione cron `minuto ora
  giorno mese giorno-della-settimana` e il fuso del manifest). Il backend esegue un'attività
  per nome. Il *come* è del progetto: `croner` nella lista della spesa, un thread per attività
  con `zoneinfo` nelle sale riunioni; altrove pg-boss, cron di sistema, un CronJob di
  Kubernetes che chiama un comando del progetto. Con più istanze, lo scheduler scelto dice chi
  le esegue.
- **Gli incidenti**: quando una chiamata fallisce in modo inatteso, il backend può preparare
  un documento `sic-incident/0.1` con la chiamata, la riga della specifica e i record letti, e
  tenerlo dove il progetto sceglie: un file, un bucket, una tabella, un servizio di error
  tracking. `sic fix` ne legge uno ([`autofix.md`](autofix.md)). Gli esempi scrivono un file
  JSON ciascuno in `INCIDENTS_DIR`, e sotto `sic` (`SIC_DRIVER`) non tengono niente.
- **Le reazioni** girano dopo il commit della loro operazione, ognuna nella sua transazione
  ([`runtime.md`](runtime.md#le-reazioni)). Quando farle partire (prima di rispondere, su una
  coda, su un altro thread) lo sceglie il progetto. Sotto il driver hanno già girato quando la
  chiamata risponde.
- **L'osservazione**: span, metriche e log, con la libreria che il progetto sceglie, o niente.
  Il backend conosce dalla IR il nome e la riga di ogni unità che esegue, e può metterli dove
  vuole.
- **L'avvio**: `main.ts` (`npm start`) e `server.py` leggono `DATABASE_PATH`, `PORT` e la IR,
  creano lo store e il servizio, avviano il trasporto e lo scheduler, e si fermano con SIGINT
  o SIGTERM. In produzione la IR viene da `sic ir`, eseguito dal deploy
  ([`driver.md`](driver.md#in-produzione)). TLS, CORS, limiti, più processi, un pool, un altro
  listener: codice di un altro progetto.

## Gli esempi

- [`examples/shopping-list/native/typescript`](https://github.com/massimilianoenea/siclang/tree/main/examples/shopping-list/native/typescript):
  TypeScript su Node, eseguito con il type stripping. HTTP con Hono; login con un token firmato
  dal fornitore d'identità (le chiavi da `AUTH_JWKS_URL`, con jose); ProductLocator con `fetch`
  verso `PRODUCT_LOCATOR_URL`; croner; record in memoria o in SQLite (`node:sqlite`); incidenti
  su file; i suoi test (`node --test`).
- [`examples/meeting-rooms/native/python`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms/native/python):
  Python 3, solo libreria standard. HTTP con `http.server`; login con un token HS256
  (`AUTH_SECRET`, controllato con `hmac`); un thread dello scheduler per attività; record in
  memoria o in SQLite (`sqlite3`); incidenti su file; i suoi test (`python3 -m unittest`).

Quello che la specifica dice lo prova `sic verify`, attraverso i driver. I test del progetto
coprono quello che i driver non eseguono: il login, l'orologio dello scheduler, gli store
attraverso i riavvii, i collegamenti delle integrazioni.

## La prova

[`tests/check_backend.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_backend.py)
controlla `sic verify` sui driver dichiarati dal progetto. Passa sulle specifiche degli esempi
e su un piccolo progetto suo (anche con chiamate eseguite insieme in un altro ordine seriale o
abbandonate con `retry`, e con id di testo). Fallisce, con il messaggio giusto, su una regola
tolta, una garanzia rotta, una riga sbagliata, aggiornamenti persi in chiamate eseguite
insieme, un comando che non si può dividere, una build che fallisce e un driver che non parte.

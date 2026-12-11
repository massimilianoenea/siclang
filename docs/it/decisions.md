# SicLang – Registro delle decisioni

Ogni decisione ha data, scelta e motivo, e dove serve le alternative scartate. Le
decisioni si possono cambiare, ma qui resta traccia del perché: una decisione superata
resta al suo posto e dice quale la sostituisce. Le nuove decisioni nascono da una issue
con l'etichetta "decisione" e la citano. Il piano è in [`plan.md`](plan.md).

Le voci da D1 a D48 vengono dalla storia del progetto prima che il repository diventasse
pubblico: dicono la scelta e il perché, e il testo basta da solo.

## D1 · Chi legge la specifica: uno sviluppatore (02/12/2026)
- **Scelta:** la specifica la legge uno sviluppatore, non un cliente.
- **Perché:** così si possono usare struttura, tipi, stati ed errori senza annacquarli.

## D2 · Fonte di verità: solo la specifica (02/12/2026)
- **Scelta:** il codice generato non si modifica mai a mano; si cambia la specifica e si
  rigenera.
- **Perché:** se il generato diverge dalla specifica, la specifica smette di dire cosa fa
  l'applicazione. Il codice che la specifica non dice sta in `native/` (D28).
- **Sostituita in parte da D52:** non c'è codice generato. Il backend è codice del
  progetto, che l'AI cambia insieme alla specifica e che `sic verify` controlla su di
  essa; la specifica resta la fonte di verità.

## D3 · Formato: Markdown con blocchi in YAML vincolato (02–03/12/2026)
- **Scelta:** un file di specifica è Markdown, prosa libera con dentro blocchi
  ` ```yaml sic `. I blocchi sono YAML 1.2 senza ancore, validati da uno schema JSON
  (`docs/sic.schema.json`).
- **Perché:** ogni editor evidenzia lo YAML, lo schema dà validazione e completamento, ogni
  linguaggio ha un parser. La prosa resta documentazione accanto alle regole.
- **Scartata:** una grammatica tutta nostra, dopo lo studio dei precedenti (la lezione di
  Wasp: un DSL nuovo costa editor, parser e strumenti).

## D4 · Regole in CEL (03/12/2026)
- **Scelta:** condizioni, permessi e invarianti si scrivono in CEL (Common Expression
  Language), il linguaggio di espressioni di Google usato anche in Kubernetes. Le
  interrogazioni sulle entità si scrivono con la struttura YAML.
- **Perché:** con le regole in un linguaggio formale quasi tutto si genera con i template;
  all'AI resta solo la logica libera, dentro un gate.
- **Sostituita in parte da D52:** non si genera niente da template; le regole in CEL sono
  quello che l'interprete esegue e quello su cui `sic verify` controlla il backend.

## D5 · Blocchi formali in inglese, prosa in qualsiasi lingua (02/12/2026)
- **Scelta:** parole chiave e blocchi formali solo in inglese; la prosa nella lingua del
  team, dichiarata nel manifest.
- **Perché:** una sola grammatica, nessuna variante per lingua.

## D6 · L'ambiguità è un errore di compilazione (02/12/2026)
- **Scelta:** se per generare il codice bisognerebbe indovinare, il compilatore si ferma.
  La risposta finisce nella specifica, mai solo nel codice.
- **Esempi:** E0412 (le garanzie di una logica ammettono più risultati), E0521 (una
  migrazione che dovrebbe indovinare un rinomino).
- **Sostituita in parte da D52:** E0521 se n'è andato con `sic migrate`; E0412 resta.

## D7 · Lo stack si sceglie per progetto (02/12/2026)
- **Scelta:** il dominio è indipendente dallo stack; frontend, backend e database si
  scelgono per progetto con i target pack nominati nel manifest.
- **Perché:** Angular o Next, Node o Rust si decidono in base alle esigenze, non alle
  competenze del team.
- **Sostituita in parte da D52:** lo stack si sceglie ancora per il progetto, scrivendoci
  il backend; non ci sono target pack.

## D8 · Una suite di strumenti; il repository di un progetto contiene solo la specifica (02/12/2026)
- **Scelta:** compilatore, gate, auto-fix, aggiornamenti e lettore sono strumenti che si
  adottano uno per volta. Il repository di un progetto contiene specifiche, manifest,
  lockfile, `native/`, `ui/` e migrazioni; il codice generato non si versiona, come
  `node_modules`. Il compilatore e i pack sono pacchetti con la versione fissata.
- **Sostituita in parte da D52:** non ci sono codice generato, lockfile, pack né
  migrazioni scritte da `sic`; il repository di un progetto contiene specifiche, manifest,
  `native/` (backend compreso) e `ui/`, e la toolchain è l'unico pacchetto.

## D9 · Build deterministico (02/12/2026)
- **Scelta:** il build non chiama mai un modello e si ferma se il lockfile non corrisponde
  alla specifica (E0501).
- **Allora:** solo `generate`, in locale, poteva chiamare un modello. **Superata da D33:**
  `sic` non chiama mai un modello.
- **Sostituita da D52:** non ci sono né build né lockfile.

## D10 · La logica libera sta nel lockfile versionato (02–03/12/2026)
- **Scelta:** il codice scritto dall'AI per la logica libera sta nel lockfile del progetto,
  marcato come generato, un file per target, con l'hash delle garanzie da cui è nato. I
  frammenti orfani si tolgono.
- **Perché:** il build resta deterministico e riusa il codice già verificato; i conflitti di
  merge nascono solo sulla stessa logica.
- **Sostituita da D52:** il codice di una `logic` fa parte del backend, e `sic verify` lo
  controlla su casi fatti dalla IR, con la richiesta `logic` del driver.

## D11 · Una sola fonte, più viste (02/12/2026)
- **Scelta:** la vista funzionale si genera dai blocchi formali e non può divergere da
  essi; i dettagli legati al target stanno in `native/` e nel manifest.

## D12 · Operazioni standard sempre dichiarate, con `crud` come scorciatoia (02/12/2026)
- **Scelta:** creazione, modifica e cancellazione si dichiarano sempre; `crud` è una riga
  che il compilatore espande in quattro operazioni.

## D13 · Il tempo nel linguaggio fin dalla fase 0 (02/12/2026)
- **Scelta:** utente e ora corrente sono input espliciti; durate, scadenze e attività
  pianificate fanno parte del linguaggio.
- **Perché:** i test restano riproducibili.

## D14 · Dominio di prova: la lista della spesa (02/12/2026)
- **Scelta:** la lista della spesa condivisa da una famiglia, con tre moduli che usano tutti
  i costrutti. Dalla fase 2 c'è anche un secondo progetto, le sale riunioni.

## D15 · Il nome: SicLang, comando `sic` (03/12/2026)
- **Scelta:** SicLang (*Spec Is Code*); `sic` per il comando, i blocchi, le cartelle e il
  lockfile.
- **Scartati:** Speccast, Forma, Stele (già usato nella stessa nicchia).

## D16 · Un interprete di riferimento come semantica e oracolo (03/12/2026)
- **Scelta:** un interprete esegue la IR in memoria; è la semantica del linguaggio scritta
  come codice e l'oracolo con cui si confrontano tutti i target.

## D17 · Due target per il PoC: TypeScript e Rust (03/12/2026)
- **Scelta:** i primi target pack sono TypeScript e Rust.
- **Perché:** due linguaggi molto diversi provano che la specifica non dipende dal target
  e che il gate confronta davvero comportamenti, non codice.
- **Sostituita da D52:** non ci sono target pack; gli esempi hanno backend scritti
  dall'AI, in TypeScript e in Python.

## D18 · Le letture su Postgres passano da uno strato neutro (03/12/2026)
- **Scelta:** `targets/postgres/plan.py` decide una volta cosa valuta il database e cosa
  resta all'app; ogni libreria lo scrive a modo suo: Drizzle in TypeScript, SQL in Rust.
- **Perché:** un altro ORM (Prisma, SeaORM) è solo un altro rendering degli stessi piani.
- **Sostituita da D52:** lo strato Postgres se n'è andato con i pack; come un backend
  legge il suo store è una sua scelta.

## D19 · Togliere la spunta unisce i prodotti (04/12/2026)
- **Contesto:** comprare il latte, rimetterlo in lista e togliere la spunta al primo
  violava il vincolo `unique`.
- **Scelta:** le quantità si sommano, come fa `AddItem`; `UnmarkBought` unisce i due
  prodotti.

## D20 · Tre scelte di sintassi dal secondo progetto (04/12/2026)
- **Scelta:**
  - un valore di enum si scrive da solo dove il campo è quell'enum (`change: confirmed`),
    con E0109 se la stessa parola è anche una variabile;
  - negli esempi una durata si scrive come in `every` (`by: 90 minutes`);
  - `update` e `apply`, come `delete`, lavorano anche su un insieme di record.

## D21 · Le regole di autonomia dell'auto-fix (04/12/2026)
- **Scelta:**
  - da solo si correggono solo i bug di generazione (LOGIC) con un caso riprodotto;
  - la specifica non si tocca mai: ogni modifica la approva una persona;
  - se la correzione non passa il gate, il lockfile torna com'era;
  - SPEC e PACK restano a una persona, con la riproduzione come punto di partenza.
- **Sostituita in parte da D52:** il codice che l'AI corregge da sola è il backend del
  progetto (`LOGIC` e `BACKEND`), controllato da `sic fix --check`; non c'è un lockfile da
  rimettere a posto e non c'è il verdetto `PACK`. Ogni cambiamento della specifica lo
  decide ancora una persona.

## D22 · Paginazione: `page<E>` con il cursore sul record (04/12/2026)
- **Scelta:** una query con output `page<E>` prende `after` (l'ultimo record della pagina
  prima) e `limit`, e restituisce `items` e `next`.
- **Perché:** come lo `starting_after` di Stripe, le pagine non saltano né ripetono record
  se i dati cambiano, e gli esempi scrivono il cursore per nome.

## D23 · SicLang dà la struttura, l'AI costruisce (04/12/2026)
- **Scelta:** in SicLang stanno solo il linguaggio, i controlli, la traduzione meccanica e
  i contratti. Login e sessioni, CORS, temi, componenti grafici, layout e integrazioni li
  scrive l'AI nel progetto, con le librerie scelte per il progetto, e i gate li
  controllano.
- **Conseguenza:** il login esce dalla roadmap; SicLang offre solo l'aggancio, e le regole
  d'ingresso vanno nella specifica.
- **Sostituita in parte da D52:** la traduzione meccanica non c'è più; SicLang contiene il
  linguaggio, i controlli, la semantica del linguaggio come la definisce l'interprete di
  riferimento e i contratti.

## D24 · L'interfaccia è codice del progetto; SicLang chiede il contratto `ui@0.1` (04/12/2026)
- **Scelta:** l'interfaccia la scrive l'AI con lo stack del progetto (negli esempi React,
  shadcn/ui, Tailwind). SicLang chiede solo la mappa `ui/screens.yaml` e i segni
  `data-sic-*` nella pagina, e il gate esegue gli esempi attraverso l'interfaccia.
- **Scartati:** il catalogo di 19 componenti, il formato JSON delle schermate su
  json-render, il pack `react-shadcn` e `sic screens`: costruiti e poi tolti, perché
  facevano di SicLang un framework (D23).

## D25 · Il canvas è solo per rivedere (04/12/2026)
- **Scelta:** `sic canvas` mostra le foto degli esempi, con i nomi degli elementi da usare
  parlando all'AI. Niente editor: chi usa SicLang non modifica mai i file a mano.

## D26 · Gli aggiornamenti prima del design system; versioni dei pack affiancate (04/12/2026)
- **Scelta:** la fase 6 passa prima perché più piccola e senza scelte di sintassi. Ogni
  target pack ha versioni affiancate, ognuna con la sua toolchain; `sic upgrade` sposta il
  progetto solo se tutti i gate passano.
- **Sostituita da D52:** non ci sono pack da aggiornare; il progetto aggiorna il suo
  stack, e `sic verify` dice se fa ancora quello che la specifica dice.

## D27 · Nessun registro nostro: `sic` e i pack sono pacchetti Python via uv (04/12/2026)
- **Scelta:** si installa solo `sic`; ogni versione di un pack è un pacchetto
  `sic-pack-<nome>`, fissato con il suo hash in `sic.lock/packs.txt`. Indice, download,
  cache e verifica sono quelli di uv; la provenienza la daranno le attestazioni Sigstore di
  PyPI.
- **Perché:** esistono già strumenti affermati che lo fanno (D23).
- **Sostituita da D52:** solo `sic` è un pacchetto; non ci sono pack né
  `sic.lock/packs.txt`.

## D28 · Il codice del progetto sta in `native/` (04/12/2026)
- **Scelta:** quello che la specifica non dice e l'applicazione richiede lo scrive l'AI in
  `native/<target>/`; `sic build` lo copia e non scrive mai lì dentro. Un file con il
  percorso di un file generato ferma il build (E0510); le dipendenze si uniscono a quelle
  del pack (E0511).
- **Sostituita in parte da D52:** `native/` contiene tutto il backend; `sic` non copia e
  non costruisce niente, quindi E0510 ed E0511 non ci sono più.

## D29 · Le migrazioni: niente si indovina, le applica il deploy (04–05/12/2026)
- **Scelta:** `sic migrate` scrive la migrazione successiva nel progetto; rinomini ed
  eliminazioni li dice chi cambia la specifica (`--rename`, `--drop`), altrimenti E0521.
  Le migrazioni le applica il deploy del progetto con librerie affermate (drizzle-kit,
  refinery, Flyway), non i server all'avvio.
- **Sostituita da D52:** `sic migrate` se n'è andato con i pack; il progetto migra i suoi
  store con gli strumenti che sceglie.

## D30 · Regola vincolante: SicLang non diventa mai una libreria né un framework (05/12/2026)
- **Scelta:** SicLang dice *cosa* fa un'applicazione e prova che quello che è stato
  costruito lo fa; lascia totale libertà su *come*. Ogni modifica passa quattro controlli
  prima di scrivere codice (in quale delle quattro cose rientra, se è scritta nella
  specifica, se una libreria la fa già, se vincola un'implementazione). Un pezzo che non
  li passa si toglie, anche se funziona.
- **Dove:** [`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md), prima di ogni altra istruzione.
- **Conseguenza:** un audit indipendente del repository ha trovato otto pezzi da togliere o
  cambiare; le correzioni sono D31–D36.

## D31 · Lo scheduler è del progetto; il «server concorrente» esce dalla roadmap (05/12/2026)
- **Scelta:** la specifica dice *quando* (`every`, `at`, `timezone` nel manifest; solo gli
  intervalli che un'espressione cron dice esattamente, E0271 ed E0272). Il codice generato
  dà la lista con l'espressione cron e `run`; lo scheduler lo sceglie il progetto in
  `native/` (croner, il crate `cron`).
- **Scartato:** un motore delle attività scritto da noi dentro i server generati.
- **Anche:** quante richieste servire insieme è una scelta del progetto, non della
  specifica.
- **Sostituita in parte da D52:** non c'è codice generato: la IR dà l'espressione cron di
  ogni attività, e il backend esegue un'attività per nome.

## D32 · Servizio e driver: trasporto, login e telemetria sono del progetto (05/12/2026)
- **Scelta:** i pack generano l'applicazione come un servizio senza trasporto (chiamate per
  nome con valori JSON) e un driver `sic-driver@0.1` (una riga JSON per richiesta su stdin
  e stdout). Attraverso il driver passano `sic verify`, `sic fix`, `sic lock` e il gate
  delle schermate. Trasporto, avvio, login, scheduler, incidenti e tracing sono codice del
  progetto in `native/`; l'unico aggancio per nome è `serve`.
- **Scartati:** il server HTTP generato (`http@0.1`), il punto d'ingresso, la modalità di
  sviluppo, `sic serve`, `sic openapi`, gli span OpenTelemetry nei pack. Il servizio dà
  solo l'aggancio `observe` con i nomi e le righe della specifica.
- **Sostituita in parte da D52:** i pack non generano più il servizio e il driver: il
  driver è codice del progetto, dichiarato in `project.yaml`; `sic lock` non c'è più, e
  nemmeno l'aggancio `observe` e gli altri agganci della telemetria.

## D33 · `sic` non chiama mai un modello (05/12/2026)
- **Scelta:** scrive l'AI della sessione, `sic` controlla. La logica libera la scrive l'AI
  e `sic lock` la prova contro le garanzie; `sic design` apre il lavoro e `--check` lo
  prova con il gate; `sic fix --check` riprova un frammento contro l'incidente.
- **Perché:** quale modello usare, come e quando chiamarlo non è scritto nella specifica.
- **Sostituisce:** D9 nella parte su `generate`.
- **Sostituita in parte da D52:** `sic lock` non c'è più: `sic verify` controlla il codice
  di una `logic` sulle sue garanzie.

## D34 · Gli id sono opachi (05/12/2026)
- **Scelta:** `sic verify` confronta gli id a meno di una corrispondenza uno a uno con
  quelli dell'interprete.
- **Perché:** come un target numera i record è una scelta sua; `tests/check_ids.py` lo
  prova con un pack che numera ogni entità per conto suo.

## D35 · Gli incidenti li consegna l'aggancio `report` (05/12/2026)
- **Scelta:** il servizio prepara l'incidente nel formato `sic-incident/0.1` che `sic fix`
  legge e lo consegna all'aggancio `report`; dove tenerlo lo decide il progetto.
- **Scartato:** i server che scrivono file di incidenti.
- **Sostituita in parte da D52:** se e come il backend prepara gli incidenti e dove li
  tiene è codice del progetto; `sic fix` legge ancora `sic-incident/0.1`.

## D36 · Le integrazioni non hanno `timeout` (05/12/2026)
- **Scelta:** il `timeout` esce dalla sintassi delle integrazioni.
- **Perché:** quanto aspettare un servizio esterno è un comportamento a runtime che la
  specifica non nomina: lo decide il progetto con la sua libreria. La specifica dice solo
  il ripiego (`on_failure`).

## D37 · I testi: `startsWith`, `endsWith`, `contains`, senza espressioni regolari (05/12/2026)
- **Scelta:** le espressioni hanno i tre metodi standard di CEL sui testi. Su un testo
  con `case: insensitive` non distinguono maiuscole e minuscole, come `==`. «Entrano solo le
  email @azienda.it» si scrive `input.user.email.endsWith("@azienda.it")` e un esempio lo
  prova.
- **Scartato:** `matches`. JavaScript, Rust e Postgres leggono le espressioni regolari in
  modo diverso, e lo stesso esempio darebbe risultati diversi su target diversi.

## D38 · `date(now)`: il giorno nel fuso del progetto (05/12/2026)
- **Scelta:** `date(now)` dà la `Date` di un istante nel fuso orario del manifest
  (`timezone`, UTC senza); `date("2026-12-05")` scrive una data. Una `Date` si confronta
  solo con una `Date` (E0210), e un input `Date` deve essere un giorno vero.
  Sommare giorni a una data non c'è ancora: si aggiungerà quando un progetto lo chiederà.
- **Perché:** «niente date future» è specifica, e gli esempi fissano `now`: la regola si
  prova, invece di finire in un input riempito dal trasporto.

## D39 · `me.<campo>`: il record di chi chiama (05/12/2026)
- **Scelta:** un'entità dichiara di essere il record di un utente con `me: <campo>`, dove
  il campo è il suo `User` e un vincolo `unique` lo rende unico. Allora `me.<campo
  dell'entità>` legge il record di chi chiama, anche in `allow`: `allow: me.role ==
  "admin"`. Se chi chiama non ha quel record la risposta è `forbidden`. Un solo
  `me:` per progetto.
- **Perché:** il permesso per ruolo si scrive dove si legge, e `allowed` risponde secondo
  il ruolo: l'interfaccia lo usa per il menu invece di rifarlo a mano.
- **Scartato:** letture dentro `allow`, che renderebbero un permesso un piccolo programma.

## D40 · `unlinkable`: record che non si collegano a chi li crea (05/12/2026)
- **Scelta:** un'entità `unlinkable: true` promette che i suoi id non rivelano l'ordine in
  cui i record sono nati, e che le operazioni che la creano non passano chi chiama né
  all'incidente né a `observe`. Ogni pack sceglie come mantenerla; la specifica non nomina
  un tipo di id. `sic verify` la prova su quello che si vede: gli id nelle risposte e gli
  incidenti.
- **Fuori:** l'ordine fisico delle righe nel database e cosa scrivono i log del progetto
  sono del progetto (`native/`).
- **Sostituita in parte da D52:** non c'è `observe`; ogni backend, non ogni pack, sceglie
  come mantenere la promessa.

## D41 · `sic build` descrive le chiamate in JSON Schema (05/12/2026)
- **Scelta:** il build scrive una descrizione JSON Schema degli input, delle risposte e
  degli errori di ogni chiamata del driver. È traduzione meccanica della specifica; se e
  con che strumento ricavarne i tipi dell'interfaccia lo decide il progetto.
- **Scartato:** un client generato, funzioni o hook per un framework dell'interfaccia.
- **Sostituita da D52:** non c'è build, e il JSON Schema delle chiamate è stato tolto.

## D42 · La licenza: Apache-2.0, e 0BSD per quello che va nel progetto (06/12/2026)
- **Scelta:** `sic`, i pack e il resto del repository sono sotto Apache-2.0
  ([`LICENSE`](https://github.com/massimilianoenea/siclang/tree/main/LICENSE)). Quello che un progetto riceve da SicLang è sotto 0BSD
  ([`LICENSE-0BSD`](https://github.com/massimilianoenea/siclang/tree/main/LICENSE-0BSD)): i runtime che i pack copiano nel build (con la riga
  `SPDX-License-Identifier: 0BSD`) e tutto quello che `sic` e i pack scrivono nel
  progetto (codice generato, SQL, migrazioni, JSON Schema). La specifica, le schermate,
  `native/` e i frammenti di `sic.lock/` sono del progetto: nessuna licenza di SicLang li
  tocca, e il pack non scrive la licenza nel `package.json` o nel `Cargo.toml` del build.
  I pacchetti la dichiarano (`License-Expression`).
- **Perché:** Apache-2.0 è permissiva e dà la licenza sui brevetti, che conta per uno
  strumento nelle pipeline di altri. Con Apache o MIT anche sul build, chi distribuisce
  la sua applicazione dovrebbe portarsi dietro la nota di SicLang: un vincolo sul
  progetto, contro la regola vincolante. 0BSD non chiede nemmeno la nota, come
  l'eccezione di Bison per il codice che genera.
- **Scartato:** MIT su tutto (niente brevetti, e la nota da tenere nel build); GPL o AGPL
  (condizioni sui progetti degli altri); restare privati (niente pubblicazione, [#3](https://github.com/massimilianoenea/siclang/issues/3)).
- **Sostituita in parte da D54:** non ci sono più pack, runtime né codice generato;
  quello che copre oggi 0BSD è elencato in D54.

## D43 · Il testo degli errori sta nell'interfaccia (06/12/2026)
- **Scelta:** la specifica nomina gli errori con un codice (`require ... else: room_busy`)
  e la riga della regola; il testo che una persona legge lo scrive l'AI nell'interfaccia
  del progetto, con la libreria di traduzioni che il progetto sceglie. Il gate delle
  schermate controlla che ogni errore si veda (`data-sic-error`), non con quali parole
 .
- **Perché:** il testo è presentazione: cambia con la lingua, il tono e lo schermo, e la
  specifica ha una sola lingua (`docs_language`). Un'altra interfaccia, o un client
  dell'API, dà agli stessi codici le sue parole.
- **Scartato:** un `message:` accanto a `else`. Se un giorno le parole esatte saranno un
  requisito (un testo imposto dalla legge), sarà una questione nuova.

## D44 · Niente navigazione inversa: le letture restano esplicite (06/12/2026)
- **Scelta:** «i prodotti di una lista» si scrive come lettura `all: Item` con
  `where: item.list == input.list`; non esiste `list.items` nelle espressioni.
- **Perché:** le letture di entità sono struttura YAML, mai nascoste dentro
  un'espressione: chi legge vede ogni accesso al database, e un pack lo traduce in una
  query sola. C'è un solo modo di dirlo, e la specifica la scrive l'AI: la brevità conta
  poco.

## D45 · Nessun tetto alle letture nel linguaggio (06/12/2026)
- **Scelta:** il linguaggio non mette un massimo alle letture `all` dentro le
  operazioni. Un limite del dominio («al massimo 50 liste per famiglia») è una
  regola: `require` con `count`, provata dagli esempi. Quanti record un servizio regge è
  del pack e del progetto: le letture girano già nel database.
- **Scartato:** un tetto obbligatorio, che sarebbe un comportamento a runtime che la
  specifica non nomina; `limit: N` sulle letture («le ultime tre note»), che si
  aggiungerà quando un progetto lo chiederà.

## D46 · Nessun formattatore di SicLang (06/12/2026)
- **Scelta:** SicLang non ha un formattatore. Le forme YAML che cambierebbero il
  significato sono errori di `sic check` (E0001, E0002); il resto è stile, che l'AI
  segue da `docs/syntax.md`. Un progetto che vuole uno stile fisso usa uno strumento
  suo, per esempio prettier sui blocchi `yaml`.
- **Perché:** sarebbe un pezzo da mantenere che non prova niente; la specifica non la
  scrive una persona a mano.

## D47 · Le versioni del linguaggio: una per `sic`, errori che guidano (06/12/2026)
- **Scelta:** `language` nel manifest dice la versione della specifica, e un `sic`
  legge solo la sua (E0270 per le altre). Quando una versione cambia una forma in modo
  incompatibile, la forma vecchia dà un errore suo che mostra quella nuova; l'AI
  riscrive la specifica guidata dagli errori, e `sic upgrade` cambia `language` solo
  quando `check`, gli esempi e i gate passano, come fa oggi per i pack. Dopo la 1.0 una
  versione minore aggiunge soltanto ([#30](https://github.com/massimilianoenea/siclang/issues/30)).
- **Scartato:** più versioni lette insieme, come le edition di Rust: il compilatore
  dovrebbe portarsele dietro tutte. Una riscrittura automatica, come
  `cargo fix --edition`: un motore in più, per un lavoro che l'AI fa partendo dagli
  errori.
- **Sostituita in parte da D52:** `sic upgrade` non c'è più: `language` nel manifest
  cambia quando il controllo, gli esempi e i gate passano.

## D48 · Le mappe nelle espressioni hanno il tipo che il contesto aspetta (06/12/2026)
- **Scelta:** una mappa scritta in un'espressione (`{"aisle": 1, "shelf": 2}`) è un
  valore del tipo con campi che il contesto aspetta: un campo in `set`, un input in
  `with`, l'altro lato di un `==`. Una chiave che il tipo non ha, un campo obbligatorio
  che manca o un valore del tipo sbagliato sono errori del controllo; una mappa dove non
  si aspetta un tipo con campi è E0210.
- **Perché:** oggi una mappa sbagliata passa `sic check` e si scopre solo a runtime.
- **Scartato:** vietarle, che toglierebbe a un'operazione il modo di scrivere da sola un
  valore con campi.

## D49 · Documentazione in due lingue, un sito, un repository pubblico (06/12/2026)
- **Scelta:** la documentazione, il README e il sito sono in italiano e in inglese, e si
  tengono allineati: l'inglese sta ai percorsi che il codice cita (`docs/<nome>.md`, che
  `sic design` legge), l'italiano in `docs/it/`, con gli stessi nomi di file; una prova
  controlla che le due versioni abbiano le stesse pagine, le stesse sezioni e gli stessi
  blocchi di codice. Il sito si costruisce con Zensical e va su GitHub Pages, una
  versione per lingua. La lista della spesa è in inglese; le sale riunioni restano in
  italiano, perché la prosa di una specifica può essere in qualsiasi lingua. Issue,
  commenti e bacheca sono in inglese. Il repository pubblico parte da una storia nuova
  ([#31](https://github.com/massimilianoenea/siclang/issues/31)).
- **Perché:** SicLang si legge anche fuori dall'Italia; chi lo usa in italiano trova la
  stessa documentazione. Zensical, dei creatori di Material for MkDocs che ora è in sola
  manutenzione, legge il Markdown di `docs/` così com'è ed è uno strumento del
  repository, non dei progetti che usano SicLang.
- **Scartato:** solo inglese; una traduzione automatica a ogni build, che nessuno
  rilegge.

## D50 · Un valore che può essere di un tipo ci va, controllato (06/12/2026)
- **Scelta:** dove ci si aspetta un tipo, un valore il cui tipo può contenerne uno si
  accetta e si controlla quando l'operazione gira: un `Decimal` va dove va un `Integer` se
  non ha parte frazionaria, un `Text` dove va un'enumerazione se è uno dei suoi valori, in
  ogni posizione (un campo, un input, l'argomento di una regola, una lista).
  Un'enumerazione va dove va un `Text`, come il testo del suo valore. Ogni target fa lo
  stesso, e `tests/check_variance.py` lo mantiene
  ([#34](https://github.com/massimilianoenea/siclang/issues/34)).
- **Perché:** l'interprete e il target TypeScript accettavano già questi valori, il target
  Rust non li compilava: il linguaggio aveva una risposta per target. Controllare il valore
  tiene corte le specifiche (nessuna funzione di conversione da scrivere) e non perde
  niente, perché un valore che non va è un errore alla sua riga.
- **Scartato:** rifiutare il restringimento in compilazione, che chiederebbe conversioni
  esplicite nel linguaggio; rifiutare un'enumerazione dove va un testo, che vieta di
  scrivere uno stato in un campo di testo.

## D51 · Ciò che un'operazione restituisce o emette si controlla: `invalid_output` (06/12/2026)
- **Scelta:** il valore che un'operazione restituisce e i campi di un evento che emette si
  controllano contro il loro tipo e i loro vincoli, come un input. Un valore che non va
  finisce l'operazione con il nuovo errore del linguaggio `invalid_output`, alla riga del
  `return` o del campo dell'evento, e non si scrive niente. Il compilatore lo aggiunge agli
  errori di un'operazione solo dove un valore può non andare
  ([#35](https://github.com/massimilianoenea/siclang/issues/35)).
- **Perché:** l'interprete controllava gli output e i target no, così la stessa specifica
  rispondeva in modo diverso. `invalid_input` darebbe la colpa a chi chiama per un valore
  che l'operazione ha costruito.
- **Scartato:** nessun controllo (un valore fuori dal suo tipo arriva al client o alle
  reazioni); `invalid_input` o `internal` per questi valori.

## D52 · Niente pack: il backend è codice del progetto, verificato attraverso il driver (06/12/2026)
- **Scelta:** SicLang non genera nessun backend. I pack che generano codice (TypeScript con
  Drizzle, Rust, Postgres) vengono tolti; il backend è codice del progetto, scritto
  dall'AI in `native/<target>/` nel linguaggio e con le librerie che il progetto sceglie,
  e `sic verify` lo controlla solo attraverso `sic-driver@0.1`. `sic` esegue da sé ogni
  esempio della specifica attraverso il driver e confronta risposte e dati con
  l'interprete di riferimento, e le sessioni casuali aggiungono i dati che mettono alla
  prova i bordi del linguaggio. La semantica del linguaggio (intervalli, testo senza
  distinzione di maiuscole, istanti, codici d'errore, la riga di ogni errore letta dalla
  IR, l'ordine dei controlli) la scrive l'AI del progetto come un piccolo runtime,
  seguendo `docs/runtime.md`; SicLang non ne fornisce nessuno, e i casi semantici di
  `sic verify` lo controllano. Il lavoro va in quest'ordine: prima il kit, poi lo
  spostamento nel driver di ciò che passava dai pack, poi la rimozione dei pack, così
  che nessuna garanzia vada persa per strada
  ([#44](https://github.com/massimilianoenea/siclang/issues/44)).
- **Perché:** un generatore per ogni linguaggio e stack non scalava (circa 10.000 righe
  per due linguaggi) e limitava i progetti a quei linguaggi. Gli esperimenti su
  shopping-list (6 dicembre 2026) hanno mostrato un backend scritto a mano su un piccolo
  runtime verde al primo colpo dopo tre modifiche alla specifica, senza righe della spec
  scritte a mano, e ogni difetto sfuggito trovato dagli esempi della specifica, che il
  contratto dei pack lasciava alla traduzione del pack.
- **Scartato:** tenere i generatori (A); un backend scritto a mano senza runtime (B: le
  righe della spec copiate nel codice si rompono a ogni modifica del testo); un runtime
  fornito da SicLang e richiesto da `sic`, che farebbe di SicLang una libreria e
  riporterebbe un elenco di linguaggi supportati; tenere i pack come implementazioni di
  riferimento facoltative, che lascerebbe codice da mantenere che nessun progetto usa.

## D53 · I valori mancanti in fondo in ogni ordine (06/12/2026)
- **Scelta:** una chiave `order_by` mette i valori mancanti dopo quelli presenti, che
  sia crescente o `desc`; `desc` rovescia solo l'ordine dei valori presenti.
  L'interprete, `docs/runtime.md`, `docs/ir.md` e i backend degli esempi la seguono, e
  un esempio di meeting-rooms la tiene ferma ([#49](https://github.com/massimilianoenea/siclang/issues/49)).
- **Perché:** è la regola che la documentazione già dichiarava e quella che si aspetta
  il testo di una specifica ("prima le confermate più di recente e poi quelle mai
  confermate"). L'interprete rovesciava tutto il confronto, come fa Postgres di default
  per `DESC`; senza un database generato (D52) non c'è motivo di seguire il default di
  un database, e un backend su qualunque archivio può chiedere questo ordine (`NULLS
  LAST`, una funzione di ordinamento).
- **Scartato:** i valori mancanti per primi con `desc` (l'ordine dipenderebbe dalla
  direzione in un modo che chi legge non si aspetta); `nulls: first|last` su ogni chiave
  nella specifica (sintassi che nessuna specifica ha richiesto; può arrivare dopo senza
  cambiare questo default).

## D54 · 0BSD per quello che `sic` scrive o stampa per un progetto (06/12/2026)
- **Scelta:** resta la divisione di D42: `sic` e il repository sotto Apache-2.0, quello
  che un progetto riceve da SicLang sotto 0BSD. Senza pack (D52) è quello che `sic`
  scrive nella cartella `.sic/` di un progetto (l'IR, la pagina del canvas con i suoi
  script e stili, il brief di design, la riproduzione di un incidente) e gli esempi che
  stampa perché l'AI li copi nella specifica (il caso minimo che fallisce di `sic
  verify`, la riproduzione di `sic fix`). La specifica, le schermate e `native/` sono del
  progetto ([#53](https://github.com/massimilianoenea/siclang/issues/53)).
- **Perché:** questi pezzi finiscono tra i file del progetto, e la pagina del canvas si
  può pubblicare insieme a lui; 0BSD li lascia tutti senza condizioni, come D42 voleva
  per il codice generato.
- **Scartato:** solo Apache-2.0, che lascerebbe un dubbio, piccolo ma reale, sul testo
  che SicLang scrive nella specifica di un progetto e sulla pagina del canvas.

## D55 · `main` cambia solo con una pull request con i controlli verdi (07/12/2026)
- **Scelta:** un ruleset sul branch principale del repository pubblico: niente
  cancellazione e niente force push; ogni modifica passa da una pull request, senza
  approvazioni richieste; un solo controllo obbligatorio, `all checks` del workflow
  `checks`, verde quando ogni job è passato o è stato saltato apposta; nessun obbligo di
  essere aggiornati con `main`; merge, squash e rebase tutti ammessi; nessuno lo
  aggira, il proprietario compreso. Le sessioni di Claude lavorano su un branch, aprono
  una pull request e la uniscono quando `all checks` è verde ([#43](https://github.com/massimilianoenea/siclang/issues/43)).
- **Perché:** il repository è pubblico e niente impediva una push diretta, un force
  push o un'unione con la CI rossa. Un solo job obbligatorio, invece dei tre gruppi per
  nome, perché un job a matrice saltato su una modifica che tocca solo la documentazione
  riporta un unico controllo chiamato `checks`, e una regola che nominasse i gruppi li
  aspetterebbe per sempre. La CI gira di nuovo su `main` dopo ogni unione, quindi
  essere aggiornati prima di unire aggiungerebbe solo esecuzioni sulle pull request in
  pila.
- **Scartato:** push dirette per il proprietario con la sola protezione da force push e
  cancellazione (la CI resterebbe facoltativa); revisioni obbligatorie (un solo
  maintainer non può approvare le proprie pull request); storia lineare (finora si sono
  usati i merge commit); la protezione classica dei branch (i ruleset sono il meccanismo
  più nuovo e si esportano e importano come JSON).

## D56 · Un esempio può essere `like` un altro (07/12/2026)
- **Scelta:** un esempio può nominarne un altro con `like` e dire solo cosa cambia: il
  suo `given` si aggiunge dopo quello dell'altro, `actor`, `now`, `when` e `then`
  sostituiscono quelli dell'altro, e `with` cambia solo gli input che nomina nella
  `call` dell'altro. Il compilatore lo risolve in un esempio intero prima di ogni altro
  controllo, così l'IR, l'interprete e i gate vedono quello che vedevano prima; E0112
  per un nome che non è un esempio, un giro in tondo, o `with` senza `like` o senza
  una chiamata ([#64](https://github.com/massimilianoenea/siclang/issues/64)).
- **Perché:** il benchmark ha mostrato che gli esempi sui bordi di una regola sono gran
  parte di ciò che un agente scrive nella specifica, e differiscono l'uno dall'altro
  per un valore: una copia di dieci righe per cambiarne una costa token in uscita e
  nasconde la differenza a chi la rivede.
- **Scartati:** esempi parametrici (una tabella di valori per un esempio), che non danno
  a una riga che fallisce un nome e una riga propri; le ancore YAML, che il linguaggio
  vieta (E0002) e che non possono cambiare un valore in fondo a una mappa.

## D57 · La regola che dice se SicLang ripaga, fissata prima di misurare (07/12/2026)
- **Scelta:** il secondo progetto del benchmark (`workshop`, regole che si toccano, sei
  passi) gira con Sonnet e Haiku, tre esecuzioni per modo. I difetti lasciati sono i test
  nascosti che falliscono alla fine di ogni passo, sommati sui passi, la mediana delle
  esecuzioni per modo e modello. SicLang ripaga se, per almeno un modello, l'esecuzione
  peggiore del modo siclang lascia meno difetti della mediana del modo plain; il progetto si
  ferma e si ripensa se, per entrambi i modelli, la mediana del modo plain non lascia più
  difetti di quella del modo siclang; ogni altro caso vuol dire altre tre esecuzioni sul
  modello dove è vicino ([#71](https://github.com/massimilianoenea/siclang/issues/71)).
- **Perché:** il primo benchmark ha mostrato che SicLang costa circa 2,7 volte tanto e non ha
  dato niente che i test potessero vedere, su un'applicazione che Sonnet scrive giusta senza
  aiuto. Il prezzo vale la pena solo se evita difetti; una regola scritta dopo aver visto i
  numeri si potrebbe piegare a farli tornare.
- **Scartati:** andare avanti senza una misura del beneficio; giudicare solo sul costo, che
  in assoluto è piccolo per un'applicazione intera e cinque cambiamenti, e
  scende con i prezzi dei modelli.
- **Esito (07/12/2026):** nessun modo ha lasciato difetti, né con Haiku né con Sonnet; secondo
  questa regola il progetto si ferma e si ripensa. Come, lo decide il proprietario.

## D58 · Le richieste proprie del gate devono fallire, con un errore qualsiasi (08/12/2026)
- **Scelta:** quando una richiesta è sbagliata prima di arrivare alla logica
  dell'applicazione (la riga non è un oggetto JSON, l'orario, un utente che non è uno
  `User`, un nome che non è un'operazione, una query, un'entità, un'attività pianificata o
  una `logic`, i valori e lo stato di un `seed` prima della sua transazione), `sic verify`
  chiede al backend di fallire con un errore, e non ne confronta codice, dettaglio o riga.
  Tutto ciò che viene dalla forma dell'input in poi, e la transazione di un `seed` (i
  vincoli dei campi, le chiavi e le invarianti), si confronta come prima
  ([#78](https://github.com/massimilianoenea/siclang/issues/78)).
- **Perché:** nelle prime costruzioni del benchmark metà dei fallimenti delle sessioni
  casuali erano su queste richieste, che nessun utente dell'applicazione può mandare: il
  trasporto, l'orologio e il login stanno davanti. Ogni fallimento costa all'agente un giro
  di `sic verify`. Ciò che il gate garantisce non cambia: ogni risposta a una richiesta che
  un utente può mandare, e i dati dopo ogni richiesta, sono ancora quelli dell'interprete.
- **Scartate:** accettare un errore qualsiasi tra quelli possibili sulle chiamate sbagliate
  in più modi, che permetterebbe a due backend di rispondere diversamente alla stessa
  richiesta e a un incidente di indicare un'altra riga; tenere il confronto rigoroso, che
  spende giri su nulla che un utente possa raggiungere.

## D59 · SicLang lo scrivono e lo leggono gli agenti, non le persone (08/12/2026)
- **Scelta:** la specifica, la skill, i suoi riferimenti e l'output di `sic` sono
  ottimizzati per l'agente che li scrive e li legge, anche dove una persona li troverebbe
  più difficili da leggere. Nessuna prosa e nessun esempio restano solo come documentazione
  per le persone: la prosa dice ciò che lo YAML non può dire (l'intento di una regola), e
  gli esempi si scrivono dove il gate ne ha bisogno, come mostra `sic verify --mutants`. La
  persona parla con l'agente; il canvas resta un visore
  ([#83](https://github.com/massimilianoenea/siclang/issues/83)).
- **Perché:** SicLang costa circa 2,5 volte scrivere il codice direttamente
  ([`benchmark.md`](benchmark.md)), e la maggior parte della differenza è la dimensione di
  ciò che l'agente scrive e rilegge a ogni turno: il 73% della specifica di una prima
  costruzione erano esempi, mentre le sessioni casuali da sole scoprono più mutanti delle
  sue regole di quanti ne scoprano gli esempi.
- **Scartate:** tenere formati che una persona legge (prima la prosa, esempi come test di
  accettazione che una persona legge): pagati a ogni turno per un lettore che il
  proprietario non prevede.

## D60 · SicLang tiene i suoi esempi; la sintassi Gherkin solo se costa meno (11/12/2026)
- **Scelta:** gli esempi tengono la sintassi di SicLang, e la documentazione dice come
  SicLang sta rispetto a Gherkin ([#95](https://github.com/massimilianoenea/siclang/issues/95)). La sintassi Gherkin per gli esempi (given, when,
  then come step Gherkin, con le regole di SicLang a dargli il significato) si misura prima
  ([#96](https://github.com/massimilianoenea/siclang/issues/96)): se non abbassa il costo per l'agente (D59), il codice non si tocca e la decisione
  su di essa è rimandata.
- **Perché:** uno step Gherkin significa quello che fa la sua step definition, codice che
  scrive il team. Gli scenari non hanno un significato proprio, non girano prima che esista
  il codice e controllano solo ciò che è scritto: i soli esempi colgono circa l'80% delle
  regole sbagliate, con le sessioni casuali dell'interprete tutte
  ([`benchmark.md`](benchmark.md)). La sintassi Gherkin è uno standard che i modelli già
  conoscono, e potrebbe risparmiare all'agente una sintassi da imparare; se lo fa si misura,
  non si presume.
- **Scartate:** Gherkin come formato della specifica, con le step definition nel progetto:
  il significato tornerebbe nel codice, e con lui una fonte unica in meno.

## D61 · Esempi e fixture si scrivono in Gherkin (11/12/2026)
- **Scelta:** esempi e fixture si scrivono solo in blocchi ` ```gherkin sic `: uno
  `Scenario` per esempio, uno `Scenario` con il tag `@fixture` per fixture, con un insieme
  fisso di step che `sic` legge negli stessi esempi di prima
  ([#96](https://github.com/massimilianoenea/siclang/issues/96)). Lo YAML tiene le
  dichiarazioni; un esempio o una fixture in YAML è un errore (E0007). Gli step non hanno
  step definition: il loro significato è quello di SicLang, come in D60.
- **Perché:** misurato sui sei passi del benchmark, tre esecuzioni per braccio nello stesso
  giro, l'agente ha speso circa il 13% in meno con gli esempi in Gherkin che con quelli in
  YAML, ogni esecuzione sotto ogni esecuzione YAML, con gli stessi test superati; gli esempi
  richiedono circa il 18% di token in meno per scriverli. Il costo è una dipendenza
  (`gherkin-official`, il parser del progetto Cucumber) e una piccola grammatica di step.
- **Scartate:** tenere lo YAML accanto a Gherkin: due modi di scrivere lo stesso esempio
  sono una cosa in più da imparare e controllare. `Background`, `Rule` e `Scenario
  Outline`: ogni esempio dice tutto ciò che gli serve, e una copia (`the scenario "..."`)
  copre le varianti.

## Rimandati (05/12/2026)
- I passi ripetuti per ogni elemento ([#26](https://github.com/massimilianoenea/siclang/issues/26)) e le porte del gate restano tra le
  idee finché un progetto non li chiede di nuovo.

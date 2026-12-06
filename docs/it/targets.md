# Target pack — v0.1 (bozza)

Un target pack trasforma la IR ([`ir.md`](ir.md)) in codice di uno stack. Ognuno ha:

- un **generatore** (`targets/<nome>/generate.py`), deterministico: stessa IR, stesso
  lockfile e stessa versione del pack danno gli stessi file, byte per byte;
- un **runtime** scritto a mano (`targets/<nome>/runtime/`), che il codice generato usa e
  che non dipende da nessun progetto;
- un **contratto per la logica libera** (`targets/<nome>/logic.md`), che dice all'AI che
  lavora sul progetto com'è fatto un frammento in quel linguaggio.

Nel repository i pack stanno in `targets/`; chi usa `sic` li scarica quando il manifest
li nomina, come pacchetti `sic-pack-<nome>` fissati nel lockfile
([`distribution.md`](distribution.md)).

I pack ufficiali sono `typescript` e `rust`: lo stesso backend, in due linguaggi. Un altro
linguaggio richiede solo un altro pack, che passa gli stessi gate, e né `sic` né la
specifica cambiano ([cosa un pack dichiara a `sic`](#cosa-un-pack-dichiara-a-sic)). Ogni
pack ha versioni affiancate, ognuna con la sua toolchain (`typescript@0.2` è TypeScript 7), e il
manifest dice con quale si costruisce il progetto; un progetto passa a un'altra con
`sic upgrade` ([`upgrade.md`](upgrade.md)). Il manifest sceglie anche il database e,
dove serve, la libreria con cui parlargli. Il trasporto no: come si raggiunge
l'applicazione è codice del progetto ([`native.md`](native.md)).

```yaml
targets:
  app: typescript@0.2
  database: postgres@0.1
  orm: drizzle@0.1
  also: rust@0.1     # un target in più
```

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py build examples/shopping-list typescript
```

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py build examples/shopping-list rust
```

Il codice finisce in `<progetto>/.sic/build/<target>/`: non si versiona e non si
modifica. Le migrazioni del database (`migrations/`, scritte da `sic migrate`) le porta
nel build nel formato che strumenti affermati leggono; applicarle è del deploy del progetto
([`migrations.md`](migrations.md)). Il
codice del progetto (il trasporto, il login, l'avvio, il collegamento delle integrazioni) sta in
`<progetto>/native/<target>/`, e `build` lo copia accanto a quello generato
([`native.md`](native.md)).

## Cosa si genera

| | TypeScript | Rust |
| --- | --- | --- |
| Tipi, entità, validatori, vincoli | `model.ts` | `src/model.rs` |
| Regole, transizioni, operazioni, reazioni, attività | `app.ts` | `src/app.rs` |
| Logica libera, dal lockfile | `logic/<Nome>.ts` | `src/logic/<nome>.rs` |
| Gli esempi della specifica come test | `examples.test.ts` (`node --test`) | `tests/examples.rs` (`cargo test`) |
| Le tabelle (con `database: postgres@0.1`) | `schema.ts` (Drizzle) e `drizzle.config.ts` | `schema.sql` |
| Lo store su Postgres | `drizzle.ts` (runtime) | `src/pg.rs` (feature `postgres`) |
| Il servizio: le chiamate per nome con valori JSON ([`driver.md`](driver.md)) | `calls.ts`, `service.ts` (runtime) | `src/calls.rs`, `src/service.rs` (runtime) |
| Il driver con cui `sic` controlla il servizio | `driver.ts`, `drive.ts` (runtime) | `src/bin/driver.rs` |
| Le unità che il progetto può osservare ([`observability.md`](observability.md)) | `observe.ts` (runtime) | `src/observe.rs` (runtime) |
| La source map: da ogni riga generata alla riga della specifica | `sic.map.json` | `sic.map.json` |
| Dipendenze | `drizzle-orm` e `pg` con Postgres; per lo sviluppo `drizzle-kit`, `typescript` | `serde_json`; `postgres` con la feature `postgres` |

Senza `database` il pack genera solo lo store in memoria. Nessun pack genera un server,
un punto d'ingresso o un login, e nessuno dipende da una libreria di telemetria: il
trasporto, l'avvio e l'osservazione sono del progetto ([`native.md`](native.md)).

Ogni funzione generata comincia con la riga di specifica da cui viene, e ogni operazione
elenca i suoi errori. Anche ogni passo ha la sua riga, e prima di eseguirlo la scrive,
per l'errore inatteso che ne venisse: `sic build` raccoglie queste righe in `sic.map.json`, e
`sic explain` traduce con la mappa uno stack trace o un panic in righe della specifica
([`observability.md`](observability.md)):

```rust
// spec/lists.md:88: operation AddItem
// errors: conflict, forbidden, invalid_input, not_found
pub fn add_item(app: &mut App, ctx: &Ctx, raw: AddItemInput) -> Res<ItemId> {
```

### Come i due pack traducono le stesse cose

| Concetto | TypeScript | Rust |
| --- | --- | --- |
| Riferimento a un record | `Id<"Item">`, un numero con marchio | `ItemId(i64)` |
| Testo con `case: insensitive` | `string`, confronti con `eq(a, b, true)` | `CiText`, con `==` e `Ord` senza maiuscole |
| Valore che può mancare | `T \| null`, con `!` dove il compilatore ha provato che c'è | `Option<T>`, con `expect` dove il compilatore ha provato che c'è |
| Istanti e durate | millisecondi in `number` | `Timestamp(i64)`, `Duration(i64)` |
| Stati | unione di stringhe | `enum ItemState` |
| Letture | `async`; su Postgres, query builder di Drizzle | sincrone (un trasporto asincrono le chiama fuori dal suo ciclo degli eventi, come la sua libreria prevede per il codice bloccante); su Postgres, SQL col crate `postgres` |
| Date | testo `AAAA-MM-GG`, controllato all'ingresso (`day`); `date(t)` con `Intl.DateTimeFormat` nel fuso del progetto | `String`, controllata all'ingresso (`day`); `date(t)` con il crate `jiff`, aggiunto a `Cargo.toml` solo se la specifica usa `date()` |
| Errori | `throw new SpecError(code)` | `Err(SpecError::new(code))` |
| Transazione | `store.transaction(body)`: in memoria una copia, su Postgres `serializable` | `begin`, `commit`, `rollback` sullo store |

Gli id sono opachi: il contratto chiede solo che siano interi, unici per entità e che
non cambino. Come numerare è una scelta del pack: questi due usano un solo contatore per
tutte le entità (in Postgres la sequenza `sic_id`), come l'interprete, ma un altro pack
potrebbe usarne uno per tabella o un'identità del database. `sic verify` confronta a
meno di una corrispondenza tra gli id dell'interprete e quelli del target
([`verify.md`](verify.md)). Per un'entità `unlinkable` (D40) i due pack prendono 52 bit a
caso, un intero che JSON tiene esatto: in Postgres il `DEFAULT` della colonna, in memoria
`crypto.getRandomValues` (TypeScript) e l'hasher a chiave casuale della libreria standard
(Rust).

## Il database: uno strato neutro, una libreria per linguaggio

Una lettura della specifica (`all: Item`, `where`, `order_by`) diventa una query, ma la
decisione su *cosa* chiedere al database e cosa lasciare all'app si prende una volta
sola, in `targets/postgres/plan.py`, e ogni libreria la scrive a modo suo:

```text
IR ──► plan.py ──► piano neutro ──┬─► sql.py      testo SQL (Rust, test)
                                  └─► drizzle.py  query builder Drizzle (TypeScript)
```

Il piano dice, per ogni lettura:

- quali condizioni del `where` valuta il database e quali restano all'app (quelle che
  usano macro o liste in JSON, per esempio), valutate sulle righe che il database tiene;
- quali valori sono parametri calcolati dall'app (`input.list`, `now - days(7)`), e di
  che tipo;
- come si confrontano i testi (ordine dei code point, `lower()` dove il tipo è
  `case: insensitive`), dove vanno i valori mancanti (ultimi, primi se discendente),
  come si spezzano i pari (per id).

Le stesse scelte valgono per i vincoli `unique` e per gli invarianti, controllati in
fondo a ogni transazione che scrive un'entità che leggono (`reads` nell'IR). Le chiavi di
ogni `unique` senza `where` hanno un indice, e le liste di id (`many<...>`) un indice GIN;
non sono indici unique, perché la specifica controlla i vincoli alla fine della
transazione e non a ogni istruzione.

Quello che il database non sa valutare lo valuta l'app, sui record che legge: `sic build`
lo dice per ogni lettura e ogni vincolo (`warning: W0525`, [`migrations.md`](migrations.md)).
Dentro una transazione gli store su Postgres non chiedono due volte lo stesso record, e
caricano in una sola query i record che una lettura deve guardare e quelli che un input
lista nomina (`prefetch`); una cancellazione, che cambia anche altre righe, ricomincia da
capo.

Il rendering Drizzle usa gli helper di Drizzle dove ci sono (`eq`, `and`, `or`, `lt`,
`isNull`, `inArray`, `asc`, `desc`, `count`) e un valore confrontato con una colonna
passa così com'è, codificato dalla colonna. Le forme che Drizzle non ha
(`IS NOT DISTINCT FROM`, `COLLATE "C"`, `lower()`, campi di struct in `jsonb`,
intervalli) sono piccoli template `sql` del runtime `drizzle.ts`. Una lettura generata:

```ts
const r0 = alias(S.item, "r0");
return db.select({ id: r0.id }).from(r0)
  .where(orm.and(orm.eq(r0.list, p1), orm.eq(r0.state, "to_buy")))
  .orderBy(orm.asc(D.codePoints(D.lower(r0.name))), orm.asc(r0.id));
```

Lo store (`Store` in `runtime.ts`) non conosce la libreria: riceve funzioni
`run(db, params)` scritte con la libreria e le esegue nella transazione corrente. Lo
schema è `schema.ts` (pg-core); le migrazioni sono quelle del progetto
([`migrations.md`](migrations.md)), in `drizzle/` per `drizzle-kit migrate`; nei test,
ogni esempio gira in uno schema Postgres suo, creato con il DDL di `sic` (`DDL` in
`schema.ts`, lo stesso delle migrazioni). Le
cancellazioni seguono `on_delete` nell'app, come lo store in memoria; le chiavi esterne
dicono la stessa cosa, così il database rifiuta quello che l'app sbagliasse. In
`schema.sql` le chiavi esterne si aggiungono con `ALTER TABLE` dopo tutte le tabelle,
così l'ordine delle entità non conta e due entità possono puntarsi a vicenda.

Un'altra libreria TypeScript (Prisma, Kysely) è un altro renderer degli stessi piani,
con il suo runtime: `orm: prisma@0.1` nel manifest. Il Rust oggi scrive SQL; un pack come
`seaorm@0.1` sarebbe un renderer in più.

### Cosa il database pack dichiara a `sic`

Anche il database è un pack, e `sic` non sa quale ha davanti: lo legge dal suo
`pack.py` (quello di Postgres è `targets/postgres/pack.py`).

| Nome | Cosa dice |
|---|---|
| `NAME` | il nome con cui `sic verify` chiama lo store (`typescript/postgres`) |
| `URLS` | gli inizi degli URL che i driver accettano in `SIC_DATABASE_URL` (`postgres://`) |
| `SEQUENCE` | se gli id vengono da una sequenza, che non torna indietro con una transazione fallita: l'interprete con cui `sic verify` confronta li numera allo stesso modo |
| `MIGRATE` | il modulo di `sic migrate` (`migrate.py`), o `None` se il pack non scrive migrazioni |
| `notes(ir)` | facoltativo: cosa `sic build` dice di questo database (per Postgres, le letture che valuta l'app, W0525) |

`sic verify` prova il database quando `SIC_DATABASE_URL` è un URL che il pack accetta,
dice `SKIP` quando la variabile manca e fallisce quando l'URL è di un altro database;
`sic migrate` dice quando il pack non scrive migrazioni (`tests/check_pack.py` lo prova
con un database pack finto).

## Il lockfile e `sic lock`

La logica libera la scrive l'AI che lavora sul progetto, come la specifica e il codice di
`native/`: `sic` non chiama mai un modello. Il frammento sta in
`<progetto>/sic.lock/<target>/<Nome>.<ext>`, un file per frammento, e si versiona.
`sic lock` lo controlla e, se passa il suo gate, gli scrive l'intestazione:

```text
// sic-lock logic=OrderForShopping target=rust@0.1 spec=sha256:e16045405dd3a0e8 body=0c7b5e0b1d2f3a4c contract=logic@0.1
```

`spec` è l'hash di firma, `requires` e garanzie della `logic`; `body` quello del testo
del frammento, così un frammento cambiato dopo il gate non passa per controllato.
`build` usa solo frammenti bloccati:

| Codice | Quando |
| --- | --- |
| E0501 | Il frammento non è bloccato per questa versione della `logic` (cambiata una garanzia) o non è ancora passato dal gate |
| E0502 | Manca il frammento per quel target |
| E0503 | Il frammento è stato scritto per un'altra versione del pack: `sic upgrade` ([`upgrade.md`](upgrade.md)) |
| E0504 | Il frammento è cambiato dopo che il suo gate è passato |

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py lock examples/shopping-list --brief OrderForShopping --target rust
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py lock examples/shopping-list
```

`--brief` stampa quello che serve all'AI per scriverlo: il contratto del lavoro
`logic@0.1` (`tools/prompts/logic.md`), il contratto del target, la firma e le
dichiarazioni dei tipi che la logica tocca, e il testo della specifica (il modulo della
`logic` e quelli dei suoi tipi). Poi `sic lock` prende ogni frammento non bloccato (nuovo,
cambiato o di una specifica precedente), in ogni target (`--target`, `--logic` per
restringere; `--check` anche quelli bloccati):

1. il **gate** genera casi con l'interprete di riferimento (record e input che rispettano
   `requires` e i vincoli, con liste lunghe e testi in maiuscolo e minuscolo) e li
   scrive come esempi della specifica: ogni garanzia diventa un `expect`, con
   `input.<p>` sostituito dai valori del caso;
2. il target pack compila questi esempi con tutta l'applicazione e il frammento, come
   compila quelli della specifica, e li esegue;
3. se passa, il frammento è bloccato; se non compila, o se una garanzia non regge,
   `sic lock` stampa gli errori o i casi che falliscono, con il risultato che le garanzie
   ammettono, e il frammento resta una bozza che `build` rifiuta. L'AI lo riscrive e
   riprova.

## La verifica

I criteri di uscita delle fasi 1, 2, 3, 4 e 6, misurati da `tests/check_targets.py` e,
dove un criterio ne nomina uno, da un controllo a sé; `tests/run_all.py` li esegue tutti:

1. due build di ogni target danno gli stessi byte;
2. il TypeScript passa `tsc` in modalità strict;
3. gli esempi passano in TypeScript e in Rust, in memoria e su Postgres;
4. le letture danno quello che dà l'interprete, su dati casuali: il loro SQL
   (`tests/check_sql.py`) e le query dell'app TypeScript con Drizzle, più le
   cancellazioni a cascata (`tests/check_drizzle.py`); le sonde di
   `tests/sql/probes.md` provano le forme che gli esempi non toccano;
5. le modifiche del comportamento di `tests/check_mutations.py` vengono notate da
   entrambi i target: o fallisce un esempio, o `build` si ferma con E0501 perché la
   modifica tocca le garanzie della logica libera;
6. il gate di verifica, `sic verify` ([`verify.md`](verify.md)), passa sulla lista della
   spesa con le sonde e su [`examples/meeting-rooms`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms): gli
   esempi e centinaia di richieste casuali, valide e rotte, a cui i driver dei due
   target, in memoria e su Postgres, rispondono come l'interprete, con gli stessi
   errori dati dalle stesse regole;
7. un errore inatteso porta alla specifica (`tests/check_telemetry.py`): un'eccezione
   in TypeScript e un panic in Rust, iniettati in un passo, si ritrovano su quel passo
   con `sic explain`, e nell'osservatore che il progetto dà al servizio (`observe`);
8. un errore in produzione si corregge da solo se è del codice generato
   (`tests/check_autofix.py`, [`autofix.md`](autofix.md)): un frammento della logica
   libera che rompe una garanzia o fallisce scrive un incidente con i soli record letti
   (anche col servizio su Postgres); `sic fix` lo riproduce e lo attribuisce, e il
   frammento riscritto passa da `sic fix --check`, che non blocca uno ancora sbagliato;
   un bug del pack viene riconosciuto e lasciato a una persona;
9. una major della toolchain si adotta rigenerando (`tests/check_upgrade.py`,
   [`upgrade.md`](upgrade.md)): `sic upgrade` porta un progetto a `typescript@0.2`
   (TypeScript 7) attraverso i gate; un frammento che non compila più si ferma con il suo
   brief e, riscritto, passa, mentre un frammento riscritto male o un bug della versione
   nuova lasciano il progetto com'era.

```bash
python3 tests/run_all.py --only check_targets check_sql check_drizzle check_telemetry check_autofix check_upgrade
```

Senza Docker né `SIC_DATABASE_URL` i controlli su Postgres si saltano, e lo dice.

## Cosa un pack dichiara a `sic`

`sic` non sa quale pack ha davanti: come si compila un build, come si lanciano gli esempi
della specifica, come parte il driver e come si provano i frammenti della logica libera
lo dice il pack, nel suo `generate.py`. Un pack di terzi in un altro linguaggio passa
così dagli stessi gate dei due ufficiali, senza che `sic` cambi
(`tests/check_pack.py` lo prova con un pack il cui driver è l'interprete).

Oltre a `generate(ir, fragments)`, un pack definisce:

| Nome | Cosa dice |
|---|---|
| `NEEDS` | i programmi che servono, con una riga che dice cosa installare (`{"cargo": "a Rust toolchain"}`); `sic` si ferma prima se mancano |
| `KEEP` | cosa resta nella cartella del build tra due build (`node_modules`, `target`, i lockfile dei pacchetti) |
| `CHECKED` | cosa controlla la build oltre a compilare, per la riga di `sic verify` (`"tsc --strict"`) |
| `tool_env(env)` | facoltativo: l'ambiente in cui girano i suoi comandi (per esempio il `PATH` con la toolchain) |
| `compile(b)` | compila il build con il driver e gli esempi: `None`, o gli errori del compilatore |
| `examples(b, env)` | lancia gli esempi della specifica: `(True, "29 examples")` o `(False, l'output)` |
| `driver(b)` | il comando che avvia il driver (`sic-driver@0.1`, [`driver.md`](driver.md)) e la sua cartella |
| `gate(b)` | i casi di `sic lock` sui frammenti: `{"compiles", "passed", "failures", "output"}` |

`b` è il build che `sic` passa al pack: `b.dir` (la cartella), `b.env` (l'ambiente),
`b.ir`, `b.project`, `b.sh(cmd, env=None, timeout=900)` per lanciare un comando nella
cartella e `b.errors(tool, output, again, blocks)` per riportare gli errori del
compilatore sulle righe della specifica e dei frammenti.

Il database pack si cerca come gli altri: la cartella che il manifest dichiara in
`packs:`, poi `targets/<nome>` del repository, poi accanto al pack dell'app ufficiale
scaricato.

Il pack Rust tiene il binario del driver in una cartella sua dentro `CARGO_TARGET_DIR`
(`sic-drivers/<build>/driver`): con una cartella di Cargo condivisa tra progetti, il
`driver` compilato per ultimo non è sempre quello del progetto verificato.

## Limiti noti

- Le operazioni del `crud` compilano in entrambi i target, ma nessun esempio le usa (le
  cancellazioni dello store le prova `check_drizzle.py`).
- Il gate non sa ancora scrivere come espressione un input di tipo struct o Timestamp:
  per quelle `logic` `sic lock` lo dice e si ferma.
- `on_failure: { return: ... }` non è supportato.

# Osservabilità — v0.1 (bozza)

Quando un'applicazione generata sbaglia in produzione, la domanda utile non è quale
riga di codice ha fallito, ma quale riga della specifica. Il codice non lo scrive
nessuno e non lo legge nessuno: si corregge la specifica. Per questo ogni errore e ogni
unità che un target esegue porta il nome e la riga della specifica da cui viene.

| Cosa | Dove porta |
| --- | --- |
| un errore delle regole (`require`, vincoli, `allow`, transizioni...) | la regola che l'ha dato: `at` nell'errore |
| un errore inatteso (un'eccezione, un panic, il database che cade) | il passo che stava girando: `at` nell'errore, nell'incidente e per l'osservatore |
| una riga del codice generato (uno stack trace, un panic) | la riga della specifica, con `sic explain` e la source map |

## La regola di un errore

Nella IR ogni regola che può rifiutare una richiesta ha la sua riga (`at`), e
l'interprete e i due target la mettono nell'errore (`SpecError.at`):

| Errore | `at` |
| --- | --- |
| `invalid_input`: un input non rispetta tipo o vincoli | la riga dell'input |
| `not_found`: un input punta a un record che non c'è | la riga dell'input |
| `invalid_input` in scrittura: un valore non entra in un campo | la riga del campo |
| `forbidden` | la riga di `allow` (o del `require` che il `crud` ne ricava) |
| un errore dichiarato (`require ... else: room_busy`) | la riga del `require` |
| `invalid_transition` | la riga della transizione, o dell'entità se lo stato non esiste |
| `conflict` | la chiave `unique` o l'`invariant` violati |
| `restricted` | il campo con `on_delete: restrict` che ha impedito la cancellazione |
| un'integrazione fallita | la riga dell'integrazione |
| un `requires` di una `logic` | la riga della condizione |

Gli errori del driver (`unauthenticated`, `no_such_call`, un input che non è un
oggetto) non ne hanno: non vengono da una regola. Su Postgres il target Rust riconosce il
campo di `restricted` dal nome della chiave esterna, che `schema.sql` dichiara
esplicitamente (`"Booking_room_fkey"`).

Il servizio la dà in ogni risposta, con il codice e il testo
([`driver.md`](driver.md)):

```json
{"error": "room_too_small", "detail": "at spec/bookings.md:72", "at": "spec/bookings.md:72"}
```

Quanto farne vedere fuori è una scelta del trasporto del progetto: i due esempi mandano
al client il codice e il testo, e per un errore inatteso solo `internal`.

## L'osservazione

Il codice generato non dipende da nessuna libreria di telemetria. Ogni operazione,
query, reazione e attività pianificata che gira è un'**unità**, con il nome della
specifica (`RequestBooking`, `ListRooms`, `PurgeLog`), il tipo, la riga della
dichiarazione e il modulo. Il servizio prende un'opzione, `observe`, che il progetto
scrive in `native/` ([`native.md`](native.md)) e che viene chiamata intorno a ogni unità:

| | La firma | |
| --- | --- | --- |
| TypeScript | `observe(unit, run)` (`observe.ts`) | chiama `run()` una volta e restituisce quello che dà, o rilancia quello che lancia; `failure(e)` dà il codice, la riga e il testo dell'errore |
| Rust | `Box<dyn Fn(&Observed) -> Box<dyn FnOnce(Option<&SpecError>)> + Send + Sync>` (`src/observe.rs`) | chiamata quando l'unità parte; la chiusura che restituisce quando finisce, con l'errore se è fallita, anche per un panic |

Quello che vede:

| Campo | Valore |
| --- | --- |
| `name` | il nome nella specifica |
| `kind` | `operation`, `query`, `reaction`, `schedule` |
| `at` | la riga della dichiarazione: `spec/bookings.md:58` |
| `module` | il modulo |
| `user` | l'utente della chiamata, se c'è; mai per un'operazione che crea record di un'entità `unlinkable` (`unlinkable` sull'unità, D40) |
| `context` (Rust) | quello che il chiamante ha messo in `Who::context`: per esempio `traceparent` e `tracestate`, se il trasporto ha letto la richiesta su un altro thread (un task async che chiama in `spawn_blocking`); le integrazioni e `report`, che girano sul thread della chiamata, lo leggono con `observe::context()`, e le reazioni messe in coda con `dispatch` lo conservano |
| l'errore, se fallisce | il codice (`internal` per uno inatteso) e la riga: della regola, o del passo per un errore inatteso |

Cosa farne è del progetto: span con la libreria di tracing che sceglie, metriche, log,
oppure niente, e quale SDK, quali esportatori e verso dove. I due esempi ne fanno span
con l'API di [OpenTelemetry](https://opentelemetry.io) (`tracing.ts`, `src/tracing.rs`),
con gli attributi `sic.kind`, `sic.at`, `sic.module`, `enduser.id`, `error.type` e
`sic.error.at`; l'SDK e l'esportatore li installa il deploy, e senza ogni chiamata è
vuota. Lo span della richiesta e quelli del database li aggiungono le instrumentation che
il progetto sceglie, e lo span della specifica ne diventa figlio.

```ts
// native/typescript/tracing.ts, in breve
export const observe: Observe = (unit, run) =>
  trace.getTracer("shopping-list").startActiveSpan(unit.name, { attributes: { "sic.at": unit.at } }, async (span) => {
    try { return await run(); }
    catch (e) { span.setAttribute("sic.error.at", failure(e).at ?? unit.at); throw e; }
    finally { span.end(); }
  });
```

### Gli errori inattesi

Un errore inatteso non ha una regola. Ha però un passo: prima di ogni passo il codice
generato scrive la sua riga (`ctx.step = "spec/bookings.md:68"` in TypeScript,
`crate::observe::step("spec/bookings.md:68")` in Rust), e l'errore la porta come `at`.
In TypeScript l'eccezione arriva all'osservatore con il suo stack trace. In Rust un
panic chiude l'unità con un errore `internal` sul passo, e `sic explain` lo trova dal
panic.

Un frammento della logica libera che rompe una garanzia, lancia un'eccezione o va in
panic dà un errore `internal` con la riga della garanzia o della `logic`, non del passo.
Ogni errore inatteso diventa anche un incidente, che il servizio passa all'opzione
`report` del progetto, per `sic fix` ([`autofix.md`](autofix.md)).

## La source map e `sic explain`

Il codice generato ha già, prima di ogni dichiarazione e di ogni passo, un commento con
la riga della specifica:

```ts
// spec/bookings.md:58: operation RequestBooking
...
      // spec/bookings.md:68
      ctx.step = "spec/bookings.md:68";
```

`sic build` li raccoglie in `sic.map.json`, accanto ai file generati, qualunque sia il
linguaggio:

```json
{"version": 1, "files": {"app.ts": [[49, "spec/bookings.md:58", "operation RequestBooking"],
                                    [74, "spec/bookings.md:68", null], ...]}}
```

Una riga di codice viene dal commento più vicino sopra di lei; il più vicino con
un'etichetta dice in quale dichiarazione si trova. `sic explain` legge un testo (uno
stack trace, un panic, un log: un file, o lo standard input) e traduce ogni
`<file generato>:<riga>` che trova:

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py explain examples/meeting-rooms typescript server.log
```

```text
app.ts:76 -> spec/bookings.md:68  (operation RequestBooking, spec/bookings.md:58)
    - require: input.room.active
src/app.rs:130 -> spec/bookings.md:68  (operation RequestBooking, spec/bookings.md:58)
    - require: input.room.active
```

Senza target legge le mappe di tutti i build del progetto; `--build` ne indica una
cartella diversa (`sic verify` scrive i suoi in `.sic/verify/<target>`).

## Come si verifica

- **`sic verify`** ([`verify.md`](verify.md)) confronta la riga di ogni errore con
  quella dell'interprete, attraverso il driver. Non richiede telemetria.
- **`tests/check_telemetry.py`** prova l'aggancio e gli errori inattesi: dà a
  `examples/meeting-rooms` un programma del progetto con un osservatore che scrive ogni
  unità in un file, inietta un'eccezione (TypeScript) e un panic (Rust) nel primo passo
  di `RequestBooking`, e controlla che la risposta sia `internal`, che l'osservatore
  abbia visto l'operazione con il suo nome, il tipo e la riga, chiusa con `internal` su
  quel passo, e che `sic explain` ci arrivi dallo stack trace o dal panic.

## Limiti

- I passi delle reazioni e delle attività pianificate hanno la loro riga, ma l'osservatore
  non vede i passi: la granularità è la dichiarazione.
- La source map copre i file `.ts` e `.rs` del pack; le righe dei runtime scritti a
  mano non vengono dalla specifica e `sic explain` le salta.

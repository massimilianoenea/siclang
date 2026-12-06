# Rappresentazione intermedia e interprete di riferimento — v0.1 (bozza)

Questa pagina descrive la IR e l'interprete di riferimento. La leggono quelli che scrivono un
backend o uno strumento che legge la IR.

La IR (rappresentazione intermedia) è quello che `sic` e il backend del progetto leggono al
posto del Markdown: un solo documento JSON, prodotto dal compilatore dopo che la specifica ha
passato tutti i controlli. L'interprete di riferimento esegue la IR in memoria. È la semantica
del linguaggio scritta come codice, e l'oracolo dei test: ogni backend deve comportarsi come
lui su ogni esempio ([`runtime.md`](runtime.md)).

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py ir examples/shopping-list
```

Il file finisce in `<progetto>/.sic/ir.json` e non si versiona. `sic` lo riscrive a ogni
esecuzione e ne passa il percorso al backend in `SIC_IR`. In produzione il deploy esegue `sic ir`
prima di avviare il backend ([`driver.md`](driver.md#in-produzione)).

## Cosa cambia rispetto alla specifica

| | Specifica | IR |
| --- | --- | --- |
| Tipi | `ShelfLocation?`, `many<User>` | `{"kind": "struct", "name": "ShelfLocation", "optional": true}` |
| Espressioni | testo CEL | testo, albero sintattico e tipo di ogni nodo |
| `crud` | una riga | quattro operazioni con i loro passi |
| Fixture | richiamate per nome | copiate dentro ogni esempio |
| Passi | riconosciuti dalla prima chiave | un oggetto con `op` e campi fissi |
| Origine | posizione nel file | `at` su dichiarazioni, passi e controlli: `spec/lists.md:128` |
| Errori | sparsi nei passi | `errors`: l'elenco completo per ogni operazione |

## Forma

```json
{
  "ir": "sic-ir/0.1",
  "project": { "name": "shopping-list", "language": 0.1, "docs_language": "en", "timezone": "Europe/Rome" },
  "modules":      { "Lists": { "uses": ["Households"], "at": "..." } },
  "types":        { "ItemName": { "kind": "alias", "base": {...}, "constraints": {...} } },
  "entities":     { "User": { "builtin": true, ... }, "Item": { "fields", "states", "unique", "row", "me"?, "unlinkable"? } },
  "events":       { "ItemAdded": { "fields": {...} } },
  "rules":        { "is_member": { "params": {...}, "expr": E } },
  "operations":   { "AddItem": { "kind", "input", "output", "allow", "permission", "steps", "errors", "unlinkable"? } },
  "reactions":    { "LocateNewItem": { "on_event", "steps" } },
  "schedules":    { "ArchiveBought": { "every": { "n": 1, "unit": "day" }, "time": "03:00", "cron": "0 3 * * *", "steps" } },
  "logic":        { "OrderForShopping": { "input", "output", "requires": {...}, "guarantees": {...} } },
  "integrations": { "ProductLocator": { "actions", "on_failure" } },
  "examples":     [ { "name", "given", "actor", "now", "when", "then" } ]
}
```

- Ogni dichiarazione ha `module` e `at`.
- Un campo è `{"type": T, "at"}` più, se ci sono, `constraints` (`length` come `{"min", "max"}`,
  `min`, `max`, `trim`, `case`), `default` e `on_delete`. Gli input di operazioni, query e
  `logic` hanno la stessa forma.
- Un riferimento a un tipo (`T`) ha `kind` tra `scalar`, `alias`, `struct`, `enum`, `entity`,
  `list`, più `name`, `of` per le liste, `many` e `optional`.
- Un'entità ha `me` (il nome del campo) e `unlinkable` quando la specifica li scrive. Un'operazione
  ha `unlinkable: true` quando crea record di un'entità `unlinkable` (D40).

**`at`** sta su ogni regola che può rifiutare una richiesta, perché l'errore la nomini
([`runtime.md`](runtime.md#gli-errori-e-la-loro-riga)): i campi e gli input, `allow`, ogni
chiave di `unique`, ogni `invariant` e ogni `requires` di una `logic`, ogni transizione, ogni
passo. L'interprete la mette nell'errore (`SpecError.at`), e il backend fa lo stesso, leggendola
da qui. Anche ogni garanzia di una `logic` ha la sua riga: un backend che le controlla su ogni
risultato dà una garanzia rotta come errore `internal` con quella riga
([`autofix.md`](autofix.md)).

**`reads`.** Ogni `unique` e ogni `invariant` ha `reads`: le entità che la sua espressione legge
(la propria compresa), ordinate. Alla fine di una transazione si controllano solo quelli che
leggono un'entità che la transazione ha scritto: gli altri valgono ancora. Quando l'espressione
legge qualcosa che non si sa dire (una `logic`, per esempio), `reads` elenca tutte le entità.

### Espressioni

Ogni espressione (`E`) è `{"src", "type", "ast"}`. I nodi dell'albero sono:

| `k` | Campi | Esempio |
| --- | --- | --- |
| `lit` | `value` | `"to_buy"`, `7`, `null` |
| `var` | `name` | `input`, `now`, `item` |
| `field` | `of`, `name` | `item.list` |
| `binary` | `op`, `left`, `right` | `&&`, `==`, `in`, `+` |
| `not`, `neg` | `of` | `!has(...)` |
| `cond` | `if`, `then`, `else` | `a ? b : c` |
| `list` | `items` | `[me]` |
| `index` | `of`, `key` | `latest[0]` |
| `struct` | `fields`, `at` | `{"aisle": 1, "shelf": input.shelf}`: un valore del tipo con campi del suo `type` |
| `call` | `fn`, `args` | funzioni di SicLang: `has`, `days`, `consecutive`, ... |
| `rule` | `name`, `args` | `is_member(input.list.household)` |
| `logic` | `name`, `args` | `OrderForShopping(to_buy)` |
| `integration` | `integration`, `action`, `args` | `ProductLocator.locate(...)` |
| `macro` | `name`, `of`, `var`, `body` | `.all(p, ...)`, `.map(i, i.name)` |
| `method` | `name`, `of`, `args` | `.size()`, `.startsWith(s)`, `.endsWith(s)`, `.contains(s)` |
| `me` | `name`, `entity`, `read`, `at` | `me.role`: il campo del record di chi chiama |

- **Nodi con un `at`.** Oltre a `me` e `struct`, hanno un loro `at` i nodi che possono fallire a
  runtime, la riga dell'espressione in cui stanno: un `call` a `days`, `hours` o `minutes`, e un
  `binary` `+` o `-` di tipo `Timestamp` o `Duration` (`invalid_input` fuori intervallo).
- **`date`.** `date(t)` è un `call` con `fn: "date"`. `date("2026-12-05")` diventa il `lit` della
  data.
- **`me`.** Un nodo `me` porta la lettura del record di chi chiama (`one: Person where
  person.user == me`), che il backend esegue come le altre. Se non trova niente, l'errore è
  `forbidden` alla riga `at` dell'espressione (D39).
- **`struct`.** Un nodo `struct` ha per `type` il tipo con campi che il contesto aspetta (D48). I
  campi opzionali che non scrive mancano. Il backend lo costruisce e lo controlla come un valore
  di quel tipo: un valore fuori dai vincoli è `invalid_input` alla riga `at`.
- **Tipi.** Ogni nodo ha il suo `type`. Per i record (`input`, `event`) il tipo è solo
  `{"kind": "record"}`: i campi sono nella dichiarazione, e ogni lettura di campo ha il suo tipo.
  Il tipo di un'espressione è quello di base (`ItemName` diventa `Text`). I vincoli di un alias
  si applicano quando un valore entra in un campo o in un input dichiarati con quell'alias, e,
  dove `check` lo dice, quando si restituisce o si emette (`invalid_output`).

### Passi

| `op` | Campi |
| --- | --- |
| `let` | `name` + `value: E` oppure `read` |
| `require` | `cond`, `error` |
| `if` | `cond`, `then`, `else` |
| `create` | `entity`, `bind`, `set: {campo: E}` |
| `update` | `target` oppure `read`, `set`, `clear`, e `only_present` nelle operazioni del `crud` |
| `apply` | `transition`, `entity`, `target` oppure `read` |
| `delete` | `target` oppure `read` |
| `emit` | `event`, `with`, `check`: i campi il cui valore il tipo dell'evento deve controllare (D51) |
| `return` | `value` oppure `read`; `check`: vero quando il tipo dell'output deve controllare il valore (D51) |

Una lettura (`read`) è `{"mode", "entity", "row", "where", "order_by": [{"expr", "desc"}]}`, con
`mode` tra `one`, `all`, `count`, `exists` e, nei controlli degli esempi, `none`. In `update` e
`apply` una lettura vuol dire ogni record che trova; dentro `set` il record di turno è la
variabile `row`.

Nei dati degli esempi (`given`, `when.with`) una `Duration` è un numero di millisecondi, come
nell'API HTTP: `90 minutes` diventa `5400000`. Un valore di enum scritto da solo nella specifica
(`change: confirmed`) è un letterale nell'albero.

### Il `crud` diventa quattro operazioni

`crud: ShoppingList` con `allow: is_member(record.household)` produce `CreateShoppingList`,
`GetShoppingList`, `UpdateShoppingList` e `DeleteShoppingList`. Hanno
`origin: {"crud", "action"}` e passi normali. `allow` diventa `authenticated` più un `require`
sul record:

- `Create` controlla il record appena creato;
- `Update` controlla prima e dopo la modifica, così non si sposta una lista in una famiglia di
  cui non si fa parte;
- negli input di `Update` tutti i campi sono facoltativi, e si cambia solo quello che arriva.

**`permission`.** Ogni operazione ha `permission`, ciò che valuta la richiesta `allowed` del
driver ([`driver.md`](driver.md)). Per le operazioni scritte a mano è il loro `allow`. Per quelle
del `crud` è la regola sul record riscritta sull'input: `is_member(input.record.household)` per
`Get`, `Update` e `Delete`, `is_member(input.household)` per `Create`. Se la regola di `Create`
usa il record intero e non solo i suoi campi, `permission` resta `authenticated`.

**`error_fields`.** Ogni operazione ha `error_fields`: per ogni errore dichiarato con
`require ... else`, gli input che la condizione legge, direttamente o attraverso i `let` che usa,
nell'ordine dell'input. In `InviteMember`, `unknown_user` parla di `email`, perché la condizione
legge `user`, cercato per `input.email`. Un errore la cui condizione non legge input (solo `me`,
`now` o i dati) non ne ha.

**Pagine.** Una query `page<E>` ha `output: {"kind": "page", "of": E}`, `page` (la dimensione
massima della pagina) e, alla fine del suo `input`, `after` (`E` opzionale) e `limit` (`Integer`
da 1 a `page`, con default `page`). Nella lettura del suo `return` finale c'è `"page": true`: il
backend taglia lì la pagina, dopo `input.after` nell'ordine della lettura e al massimo
`input.limit` record, e restituisce `{items, next}`.

### Un estratto

`MarkBought` nella IR, con gli alberi sintattici omessi:

```json
{
  "kind": "operation",
  "module": "Lists",
  "at": "spec/lists.md:123",
  "input": { "item": { "type": { "kind": "entity", "name": "Item" } } },
  "output": null,
  "allow": { "kind": "expr", "expr": { "src": "is_member(input.item.list.household)", "type": { "kind": "scalar", "name": "Boolean" }, "ast": "…" } },
  "steps": [
    { "op": "apply", "at": "spec/lists.md:128", "transition": "buy", "entity": "Item",
      "target": { "src": "input.item", "type": { "kind": "entity", "name": "Item" }, "ast": "…" } }
  ],
  "errors": ["conflict", "forbidden", "invalid_input", "invalid_transition", "not_found"]
}
```

## L'interprete di riferimento

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py test examples/shopping-list
```

È lento e semplice di proposito. Queste sono le scelte che ogni backend deve rispettare (tutte,
con precisione, in [`runtime.md`](runtime.md)):

- **Record.** Ogni entità è una tabella in memoria. Un riferimento a un record è la coppia entità
  e id; due riferimenti sono uguali se puntano allo stesso record. Leggere un campo legge il
  valore attuale, quindi `milk.quantity` in un `then` vede la modifica.
- **Valori in ingresso.** Quando un valore entra in un campo o in un input si applicano il tipo e
  i vincoli: `trim`, `length`, `min`, `max`. Con `case: insensitive` il testo resta com'è scritto
  ma si confronta e si ordina senza badare alle maiuscole: `Milk == milk`. `many<...>` toglie i
  doppioni.
- **Transazioni.** Un'operazione lavora su una copia dei dati. Alla fine controlla i vincoli
  `unique` e gli `invariants` che leggono un'entità scritta dall'operazione (`reads`); una query
  non ne controlla nessuno. Se c'è un errore la copia si butta e gli eventi emessi si annullano.
- **Reazioni.** Partono dopo l'operazione, in ordine di emissione, ognuna in una sua
  transazione. Una reazione fallita non cambia l'esito dell'operazione.
- **Ordinamento.** Una chiave `order_by` mette i valori mancanti in fondo, crescente o `desc`:
  `desc` rovescia solo l'ordine dei valori presenti (D53). A parità di chiave vale l'ordine di
  creazione. Una lettura `all` senza `order_by` non promette nessun ordine: l'interprete usa
  quello di creazione.
- **Cancellazione.** Segue `on_delete`: `cascade` cancella chi punta al record, `clear` svuota il
  riferimento, `restrict` dà `restricted`. Il record sparisce anche dalle liste `many<...>`.
- **Tempo.** `now` è fisso per tutta l'operazione. Negli esempi senza `now` vale
  `2026-01-01T00:00:00Z`.
- **Integrazioni.** L'interprete non ne ha nessuna: ogni chiamata fallisce e decide `on_failure`.
  Con `absent` il risultato manca.
- **Logica libera.** Una `logic` non ha un'implementazione: l'interprete trova il risultato
  cercandolo. Prova le permutazioni della lista indicata da `same_elements(output, ...)` e tiene
  quelle che soddisfano tutte le garanzie. Ne deve restare una sola. La stessa ricerca, su input
  generati, dà E0412 ed E0413 in `check`. Il limite è di 8 voci per lista.
- **Il driver.** [`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)
  mette l'interprete dietro il contratto `sic-driver@0.1` ([`driver.md`](driver.md)). È il
  riferimento con cui `sic verify` ([`verify.md`](verify.md)) confronta il backend. I record che
  un'operazione restituisce si leggono dentro la sua transazione, prima delle reazioni.

## Limiti noti

- Le `logic` che non restituiscono una permutazione dell'input non si possono ancora provare
  (W0414).
- `on_failure: { return: expr }` non si esegue ancora.

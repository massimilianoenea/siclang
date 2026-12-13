# Sintassi dei blocchi SicLang — v0.1

Questa pagina è il riferimento del linguaggio: come si scrive ogni dichiarazione di una
specifica. La leggono l'AI che scrive le specifiche e quelli che le rivedono. Non serve
leggerla per seguire il resto della documentazione: prima viene [SicLang in breve](index.md).

Riletta con il proprietario il 6 dicembre 2026 (D43–D48). L'esempio completo, che usa ogni costrutto, è in
[`examples/shopping-list`](https://github.com/massimilianoenea/siclang/tree/main/examples/shopping-list). La forma di ogni dichiarazione è
fissata da [`sic.schema.json`](https://github.com/massimilianoenea/siclang/blob/main/docs/sic.schema.json); il validatore è
[`tools/validate_spec.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/validate_spec.py).

## Principi

1. **Formato noto, regole nostre.** La struttura è YAML 1.2 vincolato e validato da uno
   schema JSON; le regole e le condizioni sono espressioni
   [CEL](https://cel.dev). Niente grammatica da imparare da zero: chi conosce YAML legge
   la struttura, chi ha visto un `if` legge le espressioni. Editor, LLM e validatori
   esistenti funzionano dal primo giorno.
2. **Niente di implicito che cambi il comportamento.** Ogni operazione dichiara chi può
   eseguirla (`allow`), le operazioni standard vanno dichiarate (`crud`), la
   cancellazione a cascata va dichiarata. Quello che non è scritto non esiste.
3. **Ogni ambiguità è un errore di compilazione.** Se il compilatore dovrebbe indovinare,
   si ferma e chiede (vedi [Controlli del compilatore](#controlli-del-compilatore)).
4. **Ogni operazione è una transazione.** O va a buon fine tutta, o non cambia nulla.
5. **Il contesto è esplicito.** L'utente corrente (`me`) e l'ora corrente (`now`) sono
   input dell'operazione, non letture nascoste: negli esempi si fissano con `I am` e
   `it is`.

## File e blocchi

Una specifica è un insieme di file Markdown in `spec/`, scritti e letti da agenti (D59).
Il compilatore legge solo i blocchi recintati con ` ```yaml sic ` (dichiarazioni) e
` ```gherkin sic ` (esempi e fixture). La prosa fuori dai blocchi
è facoltativa: una riga dove lo YAML non può dire l'intento di una regola, nella lingua
dichiarata nel manifest (`docs_language`), mai una ripetizione dello YAML.

Dentro un blocco, `---` separa più dichiarazioni. **La prima chiave di ogni
dichiarazione ne dice il tipo e il nome**: `entity: Item`, `operation: AddItem`.

Ogni file appartiene a un modulo, dichiarato nel suo primo blocco. Un modulo vede le
dichiarazioni di un altro solo se lo elenca in `uses`, e gli import non sono transitivi:
`Ordering` usa `is_member` di `Households`, quindi elenca `Households` anche se lo
importa già `Lists`. I campi raggiunti navigando (`input.list.household`) non contano
come import.

````markdown
```yaml sic
module: Lists
uses: [Households]
```
````

## YAML ammesso

YAML 1.2, con alcune restrizioni che il validatore controlla:

| Regola | Perché |
| --- | --- |
| Niente ancore, alias, tag espliciti (`&a`, `*a`, `!tag`) | Ogni dichiarazione si legge da sola, senza salti |
| Niente chiavi duplicate | In YAML vincerebbe in silenzio l'ultima |
| Orari e istanti sempre tra virgolette: `at: "03:00"`, `now: "2026-12-09T03:00:00Z"` | YAML 1.1 legge `03:00` come il numero 180 |
| Mai `yes`, `no`, `on`, `off` senza virgolette | YAML 1.1 li legge come booleani; per questo la reazione agli eventi usa `on_event` |
| Espressioni che iniziano con `!` tra virgolette: `"!(x in y)"` | `!` a inizio valore apre un tag |
| Espressioni lunghe o con `? :` su più righe con `>-` | Dentro `>-` nessun carattere è speciale |
| Liste e mappe brevi in forma compatta (`{ type: Quantity, default: 1 }`), lunghe in forma a blocchi | Leggibilità |

Le forme che cambierebbero il significato `sic check` le rifiuta (E0001, E0002); le altre
righe della tabella sono stile, per chi rilegge e per gli strumenti che leggono ancora
YAML 1.1. SicLang non ha un formattatore (D46): un progetto che vuole uno stile fisso usa
uno strumento suo.

## Nomi

| Elemento | Forma | Esempi |
| --- | --- | --- |
| Tipi, entità, operazioni, query, eventi, moduli | PascalCase | `ShoppingList`, `AddItem` |
| Campi, stati, regole, errori, variabili, fixture | snake_case | `bought_at`, `to_buy` |
| Esempi | una frase in inglese | `only members can add items` |

## Tipi

Tipi base: `Text`, `Integer`, `Decimal`, `Boolean`, `Date`, `Timestamp`, `Duration`,
`Email`.

- Un `Integer` va da -(2^53 - 1) a 2^53 - 1, i numeri che JSON e JavaScript tengono
  esatti. Un calcolo che esce da lì e finisce in un campo fa fallire l'operazione con
  `invalid_input`, come un valore fuori da `min` o `max`.
- Un `Timestamp` va dall'anno 1 all'anno 9999 (UTC) e una `Duration` non è più lunga di
  quell'intervallo. `days(n)`, `hours(n)`, `minutes(n)`, o un `+`/`-` su istanti e durate
  che ne escono, fanno fallire l'operazione con `invalid_input` alla riga
  dell'espressione, nell'interprete e in ogni backend, anche dentro una lettura
  ([`runtime.md`](runtime.md)).
- `User` è un'entità predefinita, fornita dall'autenticazione, con `email` unica. La
  specifica la legge e la crea negli esempi (`given`), ma un'operazione non la crea
  (E0216). Le righe di `User` le scrive il codice del progetto, quando il login riconosce
  una persona nuova o quando un amministratore la registra, con il `seed` del servizio
  ([`driver.md`](driver.md)).
- Quello che l'applicazione sa di una persona oltre all'email (un ruolo, un nome) sta di
  solito in un'entità della specifica che punta al suo `User`. Se quell'entità dichiara
  `me: <campo>`, le espressioni leggono il record di chi chiama come campi di `me` (vedi
  [`me` e il record di chi chiama](#me-e-il-record-di-chi-chiama)).
- La cancellazione di un `User` la gestisce l'autenticazione, che lo toglie anche dagli
  insiemi `many<User>`.

| Forma | Significato |
| --- | --- |
| `T?` | opzionale: può mancare |
| `list<T>` | lista ordinata |
| `many<E>` | insieme di riferimenti a entità |
| `page<E>` | una pagina di record, solo come output di una `query` (vedi [Query a pagine](#query-a-pagine)) |

Un campo si scrive col solo tipo (`name: ItemName`) o con tipo e vincoli:

| Vincolo | Esempio |
| --- | --- |
| `length` | `length: 1..80` |
| `min`, `max` | `min: 1` |
| `trim` | `trim: true` |
| `case` | `case: insensitive` (o `sensitive`) |
| `default` | `default: 1` |
| `on_delete` | `on_delete: cascade` (o `restrict`, `clear`), sui riferimenti |

Un tipo con nome restringe un tipo base, raggruppa campi o elenca valori:

```yaml sic
type: ItemName
base: Text
length: 1..80
trim: true
case: insensitive
---
type: ShelfLocation
fields:
  aisle: { type: Integer, min: 1 }
  shelf: { type: Integer, min: 1 }
---
type: Unit
values: [pieces, kg, liters]
```

## Dichiarazioni

| Prima chiave | Cosa dichiara |
| --- | --- |
| `module` | il modulo del file e i moduli che usa |
| `type` | un tipo con nome |
| `entity` | dati salvati, con stati, transizioni, vincoli `unique` e invarianti |
| `crud` | le operazioni standard su un'entità e chi può farle |
| `rule` | una condizione con nome, riusabile in `allow` e altrove |
| `operation` | un'azione che cambia dati |
| `query` | una lettura |
| `event` | un fatto che è successo |
| `reaction` | cosa fare quando succede un evento |
| `schedule` | un'attività pianificata |
| `logic` | logica libera, descritta da garanzie |
| `integration` | un servizio esterno, e cosa succede quando non risponde |
| `fixture` | dati di prova riusabili, uno Scenario Gherkin `@fixture` |
| `example` | un caso di prova: dati, azione, risultato atteso, uno Scenario Gherkin |

### `entity`

```yaml sic
entity: Item
fields:
  list: { type: ShoppingList, on_delete: cascade }
  name: ItemName
  quantity: { type: Quantity, default: 1 }
  location: ShelfLocation?
  bought_at: Timestamp?
states:
  values: [to_buy, bought]
  initial: to_buy
  transitions:
    buy:
      from: to_buy
      to: bought
      set: { bought_at: now }
    unbuy:
      from: bought
      to: to_buy
      clear: [bought_at]
unique:
  - fields: [list, name]
    where: item.state == "to_buy"
```

- `states` aggiunge il campo `state`, che cambia solo attraverso le transizioni.
  Applicare una transizione da uno stato non previsto dà l'errore `invalid_transition`.
- `from` accetta uno stato o una lista di stati. `set` assegna, `clear` svuota un campo
  opzionale: per svuotare non si assegna mai `null`.
- `unique` può avere una condizione: qui vale solo tra i prodotti ancora da comprare.
- `invariants` (facoltativo) elenca condizioni con nome sempre vere per ogni record.
- `me: <campo>` (facoltativo) fa dell'entità il record di un utente: vedi sotto.
- `unlinkable: true` (facoltativo) dice che i record non si collegano a chi li crea né
  all'ordine in cui sono nati: vedi [Record non collegabili](#record-non-collegabili).

#### `me` e il record di chi chiama

```yaml
entity: Person
fields:
  user: { type: User, on_delete: cascade }
  role: Role
unique:
  - fields: [user]
me: user
```

Con `me: user`, `me.role` è il ruolo della `Person` di chi chiama, ovunque si legga `me`: in
`allow` (`allow: me.role == "admin"`), nelle regole, nei passi e nelle letture. `me.email` resta
l'email del suo `User`.

- Il campo nominato da `me` è un `User` non opzionale con un vincolo `unique` tutto suo. Una
  sola entità del progetto dichiara `me` (E0217).
- Se chi chiama non ha quel record, l'operazione risponde `forbidden`, alla riga
  dell'espressione che l'ha letto, e `allowed` risponde no. Gli esempi lo provano come ogni
  altro permesso.

#### Record non collegabili

```yaml
entity: Suggestion
fields:
  body: Text
unlinkable: true
```

Un'entità `unlinkable` promette due cose:

- Gli id dei suoi record non rivelano l'ordine in cui sono nati. Ogni backend sceglie come (gli
  esempi li prendono a caso); la specifica non nomina un tipo di id. `sic verify` controlla gli
  id ([`verify.md`](verify.md)).
- Le operazioni che la creano non passano chi chiama all'incidente, che non porta né l'utente
  né i record ([`autofix.md`](autofix.md)).

Quello che la specifica scrive resta suo: un campo con l'autore, o un numero progressivo,
collega il record quanto un id. L'ordine fisico delle righe nel database e quello che scrivono
i log e la telemetria del progetto restano al progetto.

### `crud`

```yaml sic
crud: ShoppingList
actions: [create, read, update, delete]
allow: is_member(record.household)
```

`record` è il record su cui si agisce (per `create`, quello che si sta creando).

### `rule`

```yaml sic
rule: is_member
params:
  household: Household
expr: me in household.members
```

### `operation` e `query`

```yaml sic
operation: AddItem
input:
  list: ShoppingList
  name: ItemName
  quantity: { type: Quantity, default: 1 }
output: Item
allow: is_member(input.list.household)
steps:
  - let: existing
    one: Item
    where: >-
      item.list == input.list
      && item.name == input.name
      && item.state == "to_buy"
  - if: existing != null
    then:
      - update: existing
        set:
          quantity: existing.quantity + input.quantity
      - return: existing
    else:
      - create: Item
        as: added
        set:
          list: input.list
          name: input.name
          quantity: input.quantity
      - emit: ItemAdded
        with: { item: added }
      - return: added
```

`allow` vale `anyone`, `authenticated` o un'espressione. Se è falsa, l'errore è
`forbidden`. Una `query` ha la stessa forma, ma i suoi passi non possono scrivere.

I passi possibili, riconosciuti dalla loro prima chiave:

| Passo | Forma | Effetto |
| --- | --- | --- |
| `let` | `let: x` + `value: expr` oppure una lettura | definisce una variabile |
| `require` | `require: expr` + `else: errore` | si ferma con l'errore se la condizione è falsa |
| `if` | `if: expr` + `then: [passi]` + `else: [passi]` | ramo condizionale |
| `create` | `create: Entità` + `as: x` + `set: {...}` | crea un record |
| `update` | `update: expr` oppure una lettura `all`, + `set: {...}` e/o `clear: [...]` | modifica un record o un insieme |
| `apply` | `apply: transizione` + `to: expr` oppure una lettura `all` | applica una transizione di stato a un record o a un insieme |
| `delete` | `delete: expr` oppure una lettura | cancella un record o un insieme |
| `emit` | `emit: Evento` + `with: {...}` | pubblica un evento |
| `return` | `return: expr` oppure una lettura | restituisce il risultato |

### Letture

Le letture di entità si scrivono come struttura YAML, non come espressione:

```yaml
- let: to_buy
  all: Item                 # one, all, count, exists
  where: item.list == input.list && item.state == "to_buy"
  order_by: [item.name]     # { desc: item.name } per l'ordine decrescente
```

Dentro `where` e `order_by` il record è legato a una variabile che ha il nome
dell'entità in snake_case (`Item` → `item`, `ShoppingList` → `shopping_list`); `as` ne
sceglie un altro. Così ogni nome nell'espressione ha una sola origine possibile.

| Lettura | Risultato |
| --- | --- |
| `one` | un record, o `null` se non c'è; richiede un `unique` che garantisca al più un risultato |
| `all` | lista se c'è `order_by`, altrimenti insieme |
| `count` | numero di record |
| `exists` | vero se c'è almeno un record |

`update`, `apply` e `delete` lavorano anche su un insieme: al posto del record si
scrive una lettura `all`. I record si leggono una volta, prima della prima modifica.
Dentro `set` il record di turno ha il nome della lettura, come in `where`:

```yaml
- update:
    all: Booking
    where: booking.room == input.from_room && booking.state == "requested"
  set:
    room: input.to_room
    title: booking.title + " (spostata)"
- apply: expire
  to:
    all: Booking
    where: booking.state == "requested" && booking.starts_at <= now
```

Se un solo record non può fare la transizione, l'operazione si ferma con
`invalid_transition` e non cambia niente: per questo il `where` sceglie di solito lo
stato di partenza.

Ogni accesso ai record di un'entità è una lettura scritta così. Non c'è una navigazione
inversa dentro le espressioni (`list.items`): «i prodotti della lista» è `all: Item` con
`where: item.list == input.list` (D44). Il linguaggio non mette un tetto alle letture: un
limite del dominio è una regola, `require` con `count`, e quanti record un servizio
regge è del progetto (D45).

### Query a pagine

Una query che può restituire molti record li dà una pagina alla volta:

```yaml sic
query: MyLists
output: page<ShoppingList>
page: 20                    # facoltativo, 50 se manca
allow: authenticated
steps:
  - return:
      all: ShoppingList
      where: is_member(shopping_list.household)
      order_by: [shopping_list.name]
```

Una query `page<E>` ha due input in più, che non si dichiarano:

| Input | Tipo | Significato |
| --- | --- | --- |
| `after` | `E?` | l'ultimo record della pagina prima; se manca, la prima pagina |
| `limit` | `Integer`, da 1 a `page`, `page` se manca | quanti record al massimo |

Il risultato ha due campi: `items`, la lista dei record della pagina, e `next`, il suo
ultimo record se ne seguono altri, altrimenti `null`. Per la pagina dopo si manda
`after: next`. Su HTTP è `{"items": [...], "next": id o null}`.

La query finisce restituendo una lettura `all` di `E` con `order_by`, e non restituisce altro
(E0263). La pagina si taglia da quella lettura, nel suo ordine (a parità di chiavi vale l'ordine
di creazione). Il cursore è il record stesso, non la sua posizione:

- se intanto si aggiungono o tolgono altri record, la pagina dopo non salta né ripete niente,
  perché riparte dalle chiavi di `after`;
- `after` può non soddisfare più il `where` (un prodotto appena comprato): conta solo dove cade
  nell'ordine;
- se `after` è stato cancellato, la query risponde `not_found`, come per ogni riferimento: si
  ricomincia dalla prima pagina.

Negli esempi `after` è il nome di un record di prova:

```yaml
when:
  call: MyLists
  with: { after: groceries, limit: 1 }
then:
  - expect: output.items == [party]
  - expect: output.next == party
```

### `event`, `reaction`, `schedule`

```yaml sic
event: ItemAdded
fields:
  item: Item
---
reaction: LocateNewItem
on_event: ItemAdded
steps:
  - update: event.item
    set:
      location: ProductLocator.locate(event.item.name)
---
schedule: ArchiveBought
every: day                  # minute, 15 minutes, hour, 6 hours, day, week
at: "03:00"                 # solo per giorni e settimane, nel fuso del manifest
steps:
  - delete:
      all: Item
      where: >-
        item.state == "bought"
        && has(item.bought_at)
        && item.bought_at < now - days(7)
```

`every` è ogni N minuti (N divide 60), ogni N ore (N divide 24), ogni giorno o ogni
settimana (il lunedì); `at` è l'ora per giorni e settimane, nel fuso che il manifest dice
(`timezone: Europe/Rome`, UTC senza). Sono gli intervalli che un'espressione cron dice
esattamente: la specifica dice *quando*, e lo scheduler lo sceglie il progetto
([`native.md`](native.md#gli-agganci-serve-e-session)).

### `logic`

La logica libera non si scrive nella specifica: si descrive con garanzie. L'AI ne scrive
il codice nel backend del progetto, e `sic verify` la controlla attraverso la richiesta
`logic` del driver, su casi fatti dalla IR, contro le garanzie
([`verify.md`](verify.md)). `requires` elenca le condizioni che l'input deve rispettare;
`guarantees` quelle che l'output rispetta sempre.

```yaml sic
logic: OrderForShopping
input:
  items: list<Item>
output: list<Item>
requires:
  distinct_names: all_distinct(input.items.map(i, i.name))
guarantees:
  same_items: same_elements(output, input.items)
  unknown_last: >-
    consecutive(output).all(p, has(p.a.location) || !has(p.b.location))
  tie_break: >-
    consecutive(output).all(p,
      p.a.location != p.b.location || p.a.name <= p.b.name)
```

L'esempio completo, con la serpentina, è in
[`ordering.md`](https://github.com/massimilianoenea/siclang/blob/main/examples/shopping-list/spec/ordering.md).

### `integration`

```yaml sic
integration: ProductLocator
actions:
  locate:
    input:
      name: ItemName
    output: ShelfLocation?
on_failure: absent          # oppure { return: expr } o { error: nome }
```

Le azioni si chiamano come funzioni, con gli argomenti nell'ordine di `input`:
`ProductLocator.locate(event.item.name)`. Il servizio vero lo collega il codice del
progetto, in `native/` ([`native.md`](native.md)): anche quanto aspettarlo prima di
considerarlo fallito è una sua scelta.

### Esempi e fixture

Esempi e fixture si scrivono in blocchi ` ```gherkin sic `, in Gherkin ([D61](decisions.md)):
una `Feature` per blocco, uno `Scenario` per ogni esempio, uno `Scenario` con il tag
`@fixture` per ogni fixture, i record che una fixture dà agli esempi che la nominano. Gli
step sono un insieme fisso, e il compilatore dice quale doveva avere una riga (E0008); un
esempio o una fixture in un blocco `yaml sic` è E0007.

```gherkin sic
Feature: Lists

  @fixture
  Scenario: home_list
    Given this User exists:
      | as   | email            |
      | anna | anna@example.com |
    And this Household exists:
      | as   | name | members |
      | home | Home | [anna]  |
    And this ShoppingList exists:
      | as        | name      | household |
      | groceries | Groceries | home      |

  Scenario: adding an item already on the list increases its quantity
    Given the fixture home_list
    And this Item exists:
      | as   | list      | name | quantity |
      | milk | groceries | milk | 1        |
    And I am anna
    When I call AddItem with { list: groceries, name: Milk, quantity: 2 }
    Then milk.quantity == 3
    And there is 1 Item where item.list == groceries

  Scenario: adding an item already on the list with quantity 5 makes it 6
    Given the scenario "adding an item already on the list increases its quantity"
    When it is called with { quantity: 5 }
    Then milk.quantity == 6
```

| Step | Cosa dice |
| --- | --- |
| `Given the fixture <name>` | i record della fixture |
| `Given these <Type> exist:` / `this <Type> exists:` | record, uno per riga della tabella che segue; la colonna `as` dà il nome a ciascuno, le altre sono campi (valori YAML in forma compatta), una cella vuota lascia il campo non impostato |
| `Given I am <name>` | chi chiama, `me` |
| `Given it is <instant>` | l'ora, `now` |
| `Given the scenario "<example>"` | parte come una copia di un altro esempio |
| `When I call <Name> [with { ... }]` | chiama un'operazione, una query o una logica, con i suoi input |
| `When the schedule <Name> runs` | lancia un'attività pianificata |
| `When it is called with { ... }` | in una copia, cambia solo gli input che nomina |
| `Then it fails with <error>` | l'errore atteso |
| `Then there are <n> <Type> [as x] [where <expr>]` | quanti record valgono; `there is 1` |
| `Then a <Type> exists ...` / `no <Type> exists ...` | un record vale, o nessuno |
| `Then <expression>` | qualunque altra riga: un'espressione CEL che deve essere vera |

- Una fixture ha solo step `Given` che creano record, e un nome snake_case.
- `And` e `But` continuano lo step precedente. Niente `Background`, `Rule` o `Scenario
  Outline`: ogni esempio dice tutto ciò che gli serve.
- Una copia (`the scenario "..."`) aggiunge i suoi record dopo quelli dell'altro; i suoi
  `I am`, `it is`, `When` e `Then`, quando li ha, sostituiscono quelli dell'altro. Gira
  comunque da sola e fallisce con il suo nome e la sua riga.

## Valori: dati o espressioni

È la regola che evita di dover mettere virgolette dentro le virgolette.

- **Nelle tabelle di `Given` e negli input di `When` i valori sono dati**, interpretati secondo il tipo del
  campo: `name: Milk` è il testo "Milk", `members: [anna]` è l'insieme che contiene il
  record creato come `anna`, `location: { aisle: 1, shelf: 5 }` è un `ShelfLocation`,
  `by: 90 minutes` è una `Duration` (come in `every`: `minute`, `hour`, `day`, `week`,
  al singolare o al plurale, con o senza il numero).
- **Ovunque altrove i valori sono espressioni CEL**: `quantity: existing.quantity + 1`,
  `where: item.name == "bread"`. Un testo letterale dentro un'espressione va tra
  virgolette doppie, come in ogni linguaggio.
- In posizione di espressione, una lista YAML è una lista CEL i cui elementi sono
  espressioni: `members: [me]` equivale a `members: "[me]"`. Allo stesso modo una mappa
  YAML è un valore di un tipo con campi i cui valori sono espressioni:
  `location: { aisle: 1, shelf: input.shelf }` (vedi [Valori con campi](#valori-con-campi)).
- Un valore di un enum si può scrivere da solo dove il campo è quell'enum:
  `set: { change: confirmed }` invece di `change: '"confirmed"'`. Se la stessa parola è
  anche una variabile, il compilatore non sceglie e dà E0109: allora si scrive il valore
  tra virgolette.

## Espressioni

Le espressioni sono [CEL](https://github.com/google/cel-spec): operatori `== != < <= >
>=`, `&& || !`, `+ - * / %`, `in`, `? :`, liste `[a, b]`, macro `all`, `exists`,
`exists_one`, `map`, `filter`, `has()`. CEL non ha cicli né effetti collaterali e
termina sempre: un'espressione si può valutare nel backend, nel database, nel frontend
e nei test con lo stesso significato.

Variabili disponibili:

| Nome | Dove | Cosa |
| --- | --- | --- |
| `me` | ovunque | l'utente corrente; con `me:` su un'entità, anche i campi del suo record |
| `now` | ovunque | l'istante corrente, uguale per tutta l'operazione |
| `input` | operation, query, logic | i parametri |
| `output` | logic, example | il risultato |
| `record` | crud | il record su cui si agisce |
| `event` | reaction | l'evento ricevuto |
| nome dell'entità in snake_case, o `as` | letture | il record corrente |

Di CEL, SicLang usa come metodi `size()` (`list.size()`, `text.size()`, uguale a
`size(x)`), i tre metodi dei testi e le macro qui sopra. Un altro metodo, come `matches`, è
E0105: il controllo lo rifiuta prima che l'interprete o un backend lo trovino a runtime.

| Metodo | Vero quando |
| --- | --- |
| `t.startsWith(s)` | il testo `t` comincia con `s` |
| `t.endsWith(s)` | il testo `t` finisce con `s` |
| `t.contains(s)` | `s` compare dentro `t` |

Su un testo con `case: insensitive` non distinguono maiuscole e minuscole, come `==`. «Entrano
solo le email dell'azienda» si scrive `input.user.email.endsWith("@azienda.it")`, e un
esempio lo prova. Le espressioni regolari restano fuori: ogni linguaggio e ogni
database le leggono in modo diverso (D37).

Un elemento di una lista si legge con l'indice, contato da zero: `latest[0].body` dopo
una lettura `all`. L'indice è un `Integer`.

Le date (`Date`) e gli istanti (`Timestamp`) sono tipi diversi: confrontarli è E0210, come
confrontare un numero con un testo. In un confronto, un testo scritto come una data
(`"2026-12-05"`) vale per una `Date` e uno scritto come un istante
(`"2026-12-05T09:00:00Z"`) per un `Timestamp`. Un istante si scrive in UTC, al minuto, al
secondo o al millisecondo (`2026-12-05T09:00:00.001Z`, al massimo tre cifre), come la
precisione del runtime. `date(t)` dà il giorno dell'istante `t` nel
fuso orario del manifest (`timezone`, UTC senza): `require: input.day >= date(now)` vieta i
giorni passati, e un esempio con `now: 2026-12-04T23:30:00Z` a Roma è già il 5 dicembre.
`date("2026-12-05")` scrive una data (D38). Nei dati di prova una data si può scrivere con
o senza virgolette: `day: 2026-12-05` è il testo `"2026-12-05"`. Un input `Date` che non è
un giorno vero scritto `AAAA-MM-GG` è `invalid_input`.

Funzioni aggiunte da SicLang:

| Funzione | Significato |
| --- | --- |
| `same_elements(a, b)` | stesse voci, con le stesse ripetizioni, in qualunque ordine |
| `all_distinct(list)` | nessuna voce ripetuta |
| `consecutive(list)` | le coppie di elementi adiacenti, con campi `a` e `b` |
| `days(n)`, `hours(n)`, `minutes(n)` | durate |
| `date(t)`, `date("AAAA-MM-GG")` | il giorno di un istante nel fuso del progetto; una data scritta |

Le regole (`rule`), le logiche e le azioni delle integrazioni si chiamano come funzioni.

### Valori con campi

Un valore di un tipo con campi (`ShelfLocation`) si scrive come mappa: in YAML
`{ aisle: 1, shelf: input.shelf }`, o in CEL `{"aisle": 1, "shelf": input.shelf}`, con i
nomi dei campi tra virgolette (in CEL `{aisle: 1}` leggerebbe la variabile `aisle`). Una
mappa prende il tipo che il contesto aspetta: un campo in `set`, un campo di un evento in
`with`, il valore restituito, l'argomento di una regola, l'altro lato di `==` o `!=`
(`item.location == {"aisle": 1, "shelf": 4}`). Il controllo vuole ogni campo senza `?`
(E0208), nessun campo che il tipo non ha (E0103) e ogni valore del suo tipo (E0210); una
mappa dove non si aspetta un tipo con campi è E0210. I vincoli dei campi (`min: 1`) si
controllano quando il valore si costruisce: fuori dai vincoli è `invalid_input` alla riga
dell'espressione (D48).

### Valori opzionali

- Un campo opzionale si legge solo dopo averne controllato la presenza con
  `has(item.location)`. Confrontarlo per intero con `==` o `!=` invece si può sempre:
  due valori mancanti sono uguali.
- `one` restituisce `null` se non trova niente: si controlla con `existing != null`.
- Per svuotare un campo si usa `clear`, mai un'assegnazione a `null`.

### Come si relazionano i tipi

Un valore va dove ci si aspetta un tipo (un campo in `set` o `create`, un input,
l'argomento di una regola o di una `logic`, un campo di un evento, il valore restituito,
un lato di `==`) quando il compilatore sa che è di quel tipo, o quando il valore può
essere di quel tipo e allora si controlla (D50). Il controllo fallisce con `invalid_input`
alla riga del passo, o con `invalid_output` per un valore restituito o emesso (D51). Dove
ci si aspetta un tipo, un valore di:

| Valore | Dove va | Dove è E0210 (E0221 per `T?`) |
| --- | --- | --- |
| un tipo con nome (`ItemName` su `Text`) | il suo tipo base e ogni tipo sulla stessa base, nei due sensi; i vincoli si controllano sul valore (`invalid_input`) | un tipo su un'altra base |
| `Integer` | `Decimal`, e un `Decimal` va dove va un `Integer` se non ha parte frazionaria | `Text`, `Boolean` |
| `Date` | `Date` | `Timestamp` (e viceversa) |
| `T` | `T?` | |
| `T?` | `T` dopo `has()` o `!= null` | `T` senza controllo (E0221) |
| `null` | `T?` (in `set` svuota il campo: si scrive con `clear`) | `T` |
| un'entità, un tipo con campi, un'enumerazione | lo stesso nome | un altro nome, anche con gli stessi campi o valori |
| una mappa | il tipo con campi che il suo posto si aspetta (D48) | qualunque altra cosa |
| `Text` | un'enumerazione, controllato sul valore; un testo letterale che non è un valore è E0241 | |
| un'enumerazione | la stessa enumerazione, e `Text` come il testo del suo valore | un'altra enumerazione |
| `list<A>` | `list<B>` e `many<B>` quando `A` va dove va `B` (un `many` toglie le ripetizioni) | `list<B>` quando `A` non va dove va `B` |

Dentro un'espressione:

- `==`, `!=`, gli ordinamenti e `in` confrontano valori di un solo tipo: un `Integer` con un
  `Decimal`, un'enumerazione con un `Text`, una `Date` o un `Timestamp` con un testo scritto
  come tale. Due entità diverse, due enumerazioni diverse, un numero con un testo sono E0210.
- `+ - * / %` lavorano sui numeri (un `Integer` con un `Decimal` dà un `Decimal`, un
  `Integer` diviso un `Integer` resta un `Integer`); `+` unisce anche due testi e due liste
  degli stessi elementi; `Timestamp ± Duration`, `Timestamp - Timestamp` e
  `Duration ± Duration` come sopra. `Text + Integer`, `Date + Duration` sono E0210.
- `!`, `&&`, `||`, la condizione di `? :` e l'espressione di `all`, `exists`,
  `exists_one` e `filter` sono `Boolean`. I due rami di `? :` sono di un solo tipo (un
  ramo `null` lo rende opzionale), e così gli elementi di una lista.
- `case: insensitive` appartiene al tipo, non al valore: un `ItemName` scritto in un campo
  `Text` si confronta tenendo conto delle maiuscole, e un `Text` passato a un parametro di
  tipo `ItemName` si confronta senza. L'argomento di una regola non si controlla contro i
  vincoli del suo parametro.

Il valore che un'operazione restituisce e i campi di un evento che emette si controllano
contro il loro tipo come un input: un `Decimal` con parte frazionaria restituito come
`Integer`, un testo che non è un valore dell'enumerazione, un testo fuori dai vincoli del
suo tipo con nome finiscono l'operazione con `invalid_output` alla riga del `return` o del
campo dell'evento, e non si scrive niente (D51).

`tests/check_variance.py` mantiene queste regole. Fa passare ogni relazione dal
compilatore. Le relazioni accettate il cui significato dipende dal valore le fa passare
anche dall'interprete e dalle righe JSON del driver, come seed, input e risposte. Una
modifica che rifiuta una relazione accettata, ne accetta una rifiutata o cambia cosa
significa un valore nel JSON del driver fa fallire i controlli. Il backend di un progetto
rispetta queste regole con i suoi esempi e `sic verify`.

## Controlli del compilatore

`tools/sic.py check` fa tutti i controlli qui sotto. Prima controlla la forma
(YAML, schema, parsing CEL, Gherkin, da E0001 a E0008), poi il significato: risolve ogni nome tra i moduli e ricava
il tipo di ogni espressione. Infine prova le `logic` sull'interprete di riferimento
(E0412, E0413). `tests/check_mutations.py` rompe l'esempio un errore alla volta e
verifica che ognuno venga segnalato con il suo codice.

| Codice | Quando scatta |
| --- | --- |
| E0001 | YAML non valido; o una chiave senza valore dentro `{ ... }`, di solito una virgola in un valore senza virgolette (`{ name: Rossi, Mario }`) |
| E0002 | Alias, ancore o tag espliciti di YAML |
| E0003 | Un blocco che non è una mappa, o la cui prima chiave non è un tipo di dichiarazione |
| E0004 | La dichiarazione non rispetta lo schema (chiavi mancanti, in più, di tipo sbagliato): per esempio un'operazione o una query senza `allow`. Una mappa che può avere più forme (un passo di `given`) e non ne nomina nessuna riceve le forme ammesse |
| E0005 | Un'espressione CEL che non si legge |
| E0006 | Un file che non comincia con il suo unico `module` |
| E0007 | Un esempio o una fixture in un blocco `yaml sic`: si scrivono in un blocco `gherkin sic` |
| E0008 | Un blocco `gherkin sic` che non si legge, o uno step che non è nessuno degli step (l'errore li elenca) |
| E0009 | Un blocco `sic` mai chiuso, o un blocco che si apre dentro un altro: chiudilo con una riga ```` ``` ```` |
| E0101 | Nome sconosciuto: tipo, entità, regola, logica, evento, fixture, azione, modulo in `uses` |
| E0102 | Nome dichiarato in un modulo che non compare in `uses` (gli import non sono transitivi) |
| E0103 | Campo sconosciuto; `me.<campo>` senza un'entità che dichiara `me` |
| E0104 | Variabile o record di prova sconosciuto; esempio senza `I am` dove serve |
| E0105 | Funzione o metodo sconosciuti |
| E0106 | Numero di argomenti sbagliato |
| E0107 | Nome già usato nello stesso contesto, o dichiarazione già dichiarata |
| E0109 | Una parola che è sia un nome sia un valore dell'enum del campo |
| E0112 | Un esempio che copia (`the scenario "..."`) un nome che non è un esempio, o copie che girano in tondo; `it is called with` fuori da una copia, o sulla copia di un esempio che non fa una chiamata |
| E0207 | Un riferimento punta a un'entità cancellabile senza `on_delete` |
| E0208 | Campo obbligatorio non assegnato in una creazione, un evento, una chiamata o un valore con campi |
| E0209 | `clear` su un campo non opzionale |
| E0210 | Tipo sbagliato; un confronto tra tipi diversi (una `Date` con un `Timestamp`); un metodo dei testi su un non testo; `date()` su altro che un istante o una data scritta `AAAA-MM-GG`; una mappa dove il contesto non aspetta un tipo con campi; un operatore, una condizione, un ramo di `? :` o un elemento di una lista del tipo sbagliato (vedi [Come si relazionano i tipi](#come-si-relazionano-i-tipi)) |
| E0215 | `one` usato dove nessun vincolo `unique` garantisce un solo risultato |
| E0216 | `create: User` in un'operazione: gli utenti vengono dal login del progetto (negli esempi si creano) |
| E0217 | `me:` su un campo che non è un `User` obbligatorio, senza il suo `unique`, o in più di un'entità |
| E0221 | Valore che può mancare usato senza `has()` o `!= null` |
| E0231 | Testo in un vincolo `unique` senza `case` |
| E0241 | Stato, valore o transizione sconosciuti |
| E0242 | `state` assegnato fuori da una transizione |
| E0251 | Un esempio si aspetta un errore che l'operazione non può dare |
| E0261 | Una query che modifica dati |
| E0262 | `page<E>` su qualcosa che non è un'entità, o `page` senza l'output `page<E>` |
| E0263 | Una query `page<E>` che non finisce restituendo una lettura `all` di `E` con `order_by`, o che restituisce altro prima |
| E0271 | Un'attività pianificata con un intervallo che cron non dice esattamente (ogni 7 minuti, 5 ore, 2 giorni), `at` su minuti o ore, o un orario che non esiste (`25:00`) |
| E0270 | `project.yaml` manca, non è YAML o non rispetta il suo schema (`docs/project.schema.json`): una chiave sconosciuta, `language` che non è `0.1`, un comando del backend che non si può dividere in parole |
| E0272 | `timezone` nel manifest non è un fuso del database IANA |
| E0412 | Le garanzie di una `logic` ammettono più risultati corretti |
| E0413 | Le garanzie di una `logic` non ammettono nessun risultato, per un input valido |
| W0108 | Campo opzionale mai assegnato da nessuna operazione, reazione o transizione |
| W0110 | Un'operazione o una query che nessun esempio chiama |
| W0111 | Un errore dichiarato con `require ... else` che nessun esempio di quell'operazione si aspetta |
| W0414 | Una `logic` che l'interprete non sa provare (manca `same_elements(output, ...)`) |

Come funziona E0215: il `where` di una `one` deve contenere un'uguaglianza su ogni campo
di un vincolo `unique` e, se il vincolo ha una condizione, la stessa condizione.

Come funziona E0221: il controllo segue le condizioni. Dopo `require: x != null`, dentro
`if: x != null`, a destra di `has(x.f) &&` o di `!has(x.f) ||` il valore è presente.

Come funzionano E0412 ed E0413: per ogni `logic` il compilatore genera 300 input piccoli
(con un seme fisso, così il risultato è sempre lo stesso) e scarta quelli che non
rispettano `requires`. Per ognuno prova tutte le permutazioni della lista indicata da
`same_elements(output, ...)` e conta quelle che soddisfano tutte le garanzie. Se sono
più di una chiede uno spareggio (E0412), se nessuna le garanzie si contraddicono
(E0413). Il messaggio mostra il controesempio con i campi che le garanzie leggono:

```text
spec/ordering.md:45: error: E0412 the guarantees of OrderForShopping admit 2 results
for items = [f (location: none), b (location: none)]: [f, b] or [b, f].
Add a guarantee that picks one (a tie-break)
```

## Errori a runtime

Oltre agli errori dichiarati con `require ... else`, ogni operazione può finire con un
errore che viene dal modello dei dati. L'insieme completo di ogni operazione è nella IR
(`errors`), così ogni backend espone gli stessi codici, ognuno con la sua riga
([`runtime.md`](runtime.md#gli-errori-e-la-loro-riga)).

| Errore | Quando |
| --- | --- |
| `forbidden` | `allow` è falso, o serve un utente e non c'è |
| `invalid_input` | un input non rispetta il suo tipo o i suoi vincoli, un valore scritto in un campo non ci sta, un record rompe un invariante alla fine dell'operazione, o una `logic` riceve un input fuori da `requires` |
| `invalid_output` | il valore restituito, o un campo di un evento emesso, non rispetta il suo tipo o i suoi vincoli |
| `not_found` | un input punta a un record che non esiste |
| `invalid_transition` | `apply` da uno stato che la transizione non prevede |
| `conflict` | alla fine dell'operazione due record violano un vincolo `unique` |
| `restricted` | si cancella un record a cui un altro punta con `on_delete: restrict` |

Un errore annulla tutta l'operazione. Le reazioni partono dopo, ognuna per conto suo:
se una reazione fallisce, l'operazione resta valida.

La specifica dà a ogni errore un codice e la riga della regola, non un testo. Le parole
che una persona legge le scrive l'interfaccia del progetto, nelle sue lingue; il gate
delle schermate controlla che l'errore si veda ([`screens.md`](screens.md)), non come è
scritto (D43).

## Versioni del linguaggio

`language` nel manifest dice in che versione è scritta la specifica, e un `sic` legge solo
la sua: un'altra versione è E0270. Quando una versione cambierà una forma in modo
incompatibile, la forma vecchia darà un errore suo che mostra quella nuova; l'AI riscrive
la specifica partendo dagli errori, e `language` nel manifest cambia solo quando il
controllo, gli esempi e i gate passano (D47, [#30](https://github.com/massimilianoenea/siclang/issues/30)). Dalla 1.0 una versione minore
aggiunge soltanto.

# SicLang

[English](README.md) · **Italiano** · [Documentazione](https://massimilianoenea.github.io/siclang/it/)

*Spec Is Code*: si esegue quello che la specifica dice, *sic*, così come è scritto.

SicLang è un linguaggio di specifica. Dice **cosa** fa un'applicazione (entità, operazioni,
regole, permessi, errori, esempi) e **prova** che quello che è stato costruito lo fa. Su
**come** è fatta lascia libertà totale: nessuna libreria, server, database, login o
architettura è imposta. La specifica la scrive l'AI e la rilegge uno sviluppatore; `sic`,
la toolchain, la controlla, ne genera il backend e verifica che ogni target faccia
esattamente quello che la specifica dice. La specifica non dipende da nessun linguaggio di
programmazione: è un target pack a tradurla in uno. Oggi ce ne sono due, TypeScript e
Rust; un pack per un altro linguaggio passa gli stessi test, e la specifica non cambia.

SicLang non è un framework né una libreria. Contiene quattro cose: il linguaggio, i
controlli, la traduzione meccanica della specifica e i contratti che rendono possibile la
verifica. Tutto il resto (trasporto, login, interfaccia, integrazioni) è codice del
progetto, scritto dall'AI con le librerie scelte per quel progetto, e i gate lo
controllano.

## Com'è una specifica

Una specifica è Markdown: prosa libera, in qualsiasi lingua, e blocchi ` ```yaml sic `
in YAML vincolato, con regole e condizioni in [CEL](https://cel.dev).

```yaml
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
    where: item.list == input.list && item.name == input.name && item.state == "to_buy"
  - if: existing != null
    then:
      - update: existing
        set: { quantity: existing.quantity + input.quantity }
      - return: existing
    else:
      - create: Item
        as: added
        set: { list: input.list, name: input.name, quantity: input.quantity }
      - return: added
---
example: adding an item already on the list increases its quantity
given:
  - fixture: home_list
  - create: Item
    as: milk
    set: { list: groceries, name: milk, quantity: 1 }
actor: anna
when:
  call: AddItem
  with: { list: groceries, name: Milk, quantity: 2 }
then:
  - expect: milk.quantity == 3
```

Ogni ambiguità è un errore di compilazione, ogni operazione è una transazione e ogni
errore a runtime porta alla riga della regola che l'ha dato.

## Provarlo

Serve [uv](https://docs.astral.sh/uv/); per i target servono Node e npm (TypeScript) o
una toolchain Rust. `sic` e i pack non sono ancora su PyPI: si usano da un checkout, gira
su macOS e Linux.

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
```

```bash
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py'
```

```bash
sic check examples/shopping-list
```

```bash
sic test examples/shopping-list
```

```bash
sic build examples/shopping-list typescript
```

```bash
sic verify examples/shopping-list
```

`check` controlla la specifica; `test` ne esegue gli esempi sull'interprete di
riferimento; `build` genera il backend in `examples/shopping-list/.sic/build/typescript`;
`verify` prova ogni target con gli stessi test (esempi e sessioni di richieste casuali
confrontate con l'interprete; con `SIC_DATABASE_URL` anche su Postgres).

## Come funziona

- **La specifica** diventa una rappresentazione intermedia (IR) con un interprete di
  riferimento, che ne è la semantica.
- **I target pack** (oggi TypeScript e Rust) generano dalla IR un servizio senza
  trasporto, in modo deterministico, e un driver (`sic-driver@0.1`) con cui `sic` lo
  prova. Come si raggiunge da fuori lo decide il progetto, in `native/`.
- **La logica libera** la scrive l'AI che lavora sul progetto; `sic lock` la prova contro
  le garanzie della specifica prima di fissarla nel lockfile. `sic` non chiama mai un
  modello.
- **L'interfaccia** è codice del progetto; il gate delle schermate esegue gli esempi
  della specifica attraverso di essa, in un browser.
- **In produzione** ogni errore nomina la riga della specifica; `sic explain` traduce uno
  stack trace, e `sic fix` porta un incidente a una riproduzione e, quando si può, a una
  correzione provata.

## Documentazione

Il sito: **https://massimilianoenea.github.io/siclang/it/**. Nel repository la
documentazione italiana è in [`docs/it/`](docs/it/), quella inglese in [`docs/`](docs/).

| Da leggere | Cosa c'è |
| --- | --- |
| [Sintassi](docs/it/syntax.md) | Il riferimento del linguaggio, v0.1 |
| [Piano](docs/it/plan.md) | Visione, regola, fasi concluse e traguardi aperti |
| [Decisioni](docs/it/decisions.md) | Il registro delle decisioni (D1, D2, …) |
| [Target](docs/it/targets.md), [Driver](docs/it/driver.md), [Verifica](docs/it/verify.md) | Come si genera e come si prova |
| [Codice del progetto](docs/it/native.md), [Schermate](docs/it/screens.md) | Cosa scrive il progetto e cosa controlla SicLang |

Il lavoro si segue sulla [bacheca](https://github.com/users/massimilianoenea/projects/3).

## Stato

Versione 0.1, sperimentale. Il linguaggio, i due target (TypeScript con Drizzle, Rust con
SQL), Postgres, i gate, l'osservabilità, l'auto-fix, gli aggiornamenti dei pack e le
migrazioni funzionano e sono provati in CI; la sintassi può ancora cambiare prima della
1.0 ([decisione D47](docs/it/decisions.md)). Prossimi passi: la pubblicazione su PyPI e
un nuovo progetto vero costruito da zero.

## Licenza

`sic`, i pack e il resto del repository: [Apache-2.0](LICENSE). Quello che un progetto
riceve da SicLang, cioè il codice generato e i runtime copiati nel build, è sotto
[0BSD](LICENSE-0BSD): il progetto lo usa e lo distribuisce come vuole, senza portarsi
dietro nessuna nota. La specifica, le schermate e `native/` sono del progetto.

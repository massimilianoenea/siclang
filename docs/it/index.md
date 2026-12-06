# SicLang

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

Una specifica è Markdown: prosa libera, in qualsiasi lingua, e blocchi `yaml sic` in YAML
vincolato, con regole e condizioni in [CEL](https://cel.dev).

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
una toolchain Rust. `sic` e i pack non sono ancora su PyPI: si usano da un checkout del
[repository](https://github.com/massimilianoenea/siclang). Girano su macOS e Linux.

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py'
sic check examples/shopping-list
sic test examples/shopping-list
sic build examples/shopping-list typescript
sic verify examples/shopping-list
```

`check` controlla la specifica; `test` ne esegue gli esempi sull'interprete di
riferimento; `build` genera il backend in `examples/shopping-list/.sic/build/typescript`;
`verify` prova ogni target con gli stessi test (esempi e sessioni di richieste casuali
confrontate con l'interprete; con `SIC_DATABASE_URL` anche su Postgres).

## La documentazione

| Pagina | Cosa c'è |
| --- | --- |
| [Sintassi](syntax.md) | Il riferimento del linguaggio, v0.1 |
| [IR](ir.md) | La rappresentazione intermedia e l'interprete di riferimento |
| [Target](targets.md) | Come un target pack genera il codice dalla IR |
| [Driver](driver.md) | Il contratto `sic-driver@0.1` con cui `sic` prova un target |
| [Verifica](verify.md) | Come `sic verify` prova che un target fa quello che la specifica dice |
| [Codice del progetto](native.md) | Cosa scrive il progetto in `native/`, e gli agganci |
| [Schermate](screens.md) | L'interfaccia, il suo contratto e il gate delle schermate |
| [Osservabilità](observability.md) | Errori che nominano la loro riga della specifica |
| [Auto-fix](autofix.md) | Da un incidente in produzione a una correzione provata |
| [Aggiornamenti](upgrade.md) | Portare un progetto a un'altra versione di un pack |
| [Migrazioni](migrations.md) | Come il database segue la specifica |
| [Distribuzione](distribution.md) | Da dove vengono i pack, e il lockfile |
| [Piano](plan.md) | Visione, regola, fasi concluse e traguardi aperti |
| [Decisioni](decisions.md) | Il registro delle decisioni (D1, D2, …) |

Il lavoro si segue sulla [bacheca](https://github.com/users/massimilianoenea/projects/3).
`sic`, i pack e il resto del repository sono sotto
[Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE); quello che un
progetto riceve da SicLang (il codice generato e i runtime copiati nel build) è sotto
[0BSD](https://github.com/massimilianoenea/siclang/blob/main/LICENSE-0BSD).

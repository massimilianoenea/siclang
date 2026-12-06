# SicLang

*Spec Is Code*: si esegue quello che la specifica dice, *sic*, così come è scritto.

SicLang è un linguaggio di specifica. Dice **cosa** fa un'applicazione (entità, operazioni,
regole, permessi, errori, esempi) e **prova** che quello che è stato costruito lo fa. Su
**come** è fatta lascia libertà totale: nessuna libreria, server, database, login o
architettura è imposta. La specifica la scrive l'AI e la rilegge uno sviluppatore; `sic`,
la toolchain, la controlla e verifica che il backend faccia esattamente quello che la
specifica dice. La specifica non dipende da nessun linguaggio di programmazione: il
backend lo scrive l'AI nel linguaggio che il progetto sceglie (gli esempi ne hanno uno in
TypeScript e uno in Python), e `sic` lo verifica sempre allo stesso modo, attraverso un
driver che esegue ogni esempio e migliaia di richieste casuali confrontandole con
l'interprete di riferimento.

SicLang non è un framework né una libreria, e non genera codice. Contiene quattro cose:
il linguaggio, i controlli, la semantica del linguaggio come la definisce l'interprete di
riferimento e i contratti che rendono possibile la verifica. Tutto il resto (il backend,
trasporto, login, interfaccia, integrazioni) è codice del progetto, scritto dall'AI con le
librerie scelte per quel progetto, e i gate lo controllano.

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

Serve [uv](https://docs.astral.sh/uv/); il backend della lista della spesa vuole Node 24
o più recente e npm, quello delle sale riunioni solo Python 3. `sic` non è ancora su PyPI:
si usa da un checkout del [repository](https://github.com/massimilianoenea/siclang). Gira
su macOS e Linux.

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py'
sic check examples/shopping-list
sic test examples/shopping-list
sic verify examples/shopping-list
```

`check` controlla la specifica; `test` ne esegue gli esempi sull'interprete di
riferimento; `verify` esegue il build del backend del progetto
(`examples/shopping-list/native/typescript`) e lo prova, attraverso ognuno dei suoi
driver, con gli stessi test: gli esempi, i casi della sua logica libera e sessioni di
richieste casuali confrontate con l'interprete.

## La documentazione

| Pagina | Cosa c'è |
| --- | --- |
| [Sintassi](syntax.md) | Il riferimento del linguaggio, v0.1 |
| [IR](ir.md) | La rappresentazione intermedia e l'interprete di riferimento |
| [Runtime](runtime.md) | La semantica del linguaggio, con precisione, per chi scrive un backend |
| [Driver](driver.md) | Il contratto `sic-driver@0.1` con cui `sic` prova il backend |
| [Verifica](verify.md) | Come `sic verify` prova che il backend fa quello che la specifica dice |
| [Codice del progetto](native.md) | Il backend e tutto il resto che il progetto scrive in `native/` |
| [Schermate](screens.md) | L'interfaccia, il suo contratto e il gate delle schermate |
| [Auto-fix](autofix.md) | Da un incidente in produzione a una correzione provata |
| [Distribuzione](distribution.md) | Installare `sic` |
| [Piano](plan.md) | Visione, regola, fasi concluse e traguardi aperti |
| [Decisioni](decisions.md) | Il registro delle decisioni (D1, D2, …) |

Il lavoro si segue sulla [bacheca](https://github.com/users/massimilianoenea/projects/3).
`sic` e il resto del repository sono sotto
[Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE); quello che un
progetto scrive, backend compreso, è del progetto.

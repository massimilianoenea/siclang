# SicLang

[English](https://github.com/massimilianoenea/siclang/blob/main/README.md) · **Italiano** · [Documentazione](https://massimilianoenea.github.io/siclang/it/)

*Spec Is Code*: si esegue quello che la specifica dice, *sic*, così come è scritto.

SicLang è un linguaggio di specifica per applicazioni scritte da un'AI. Una specifica
dice **cosa** fa un'applicazione (entità, operazioni, regole, permessi, errori, esempi).
`sic`, la toolchain, **dimostra** che quello che è stato costruito lo fa: il backend,
attraverso un driver che esegue ogni esempio e migliaia di richieste casuali confrontandole
con l'interprete di riferimento, e le schermate web, attraverso un browser vero. Su
**come** è fatta l'applicazione SicLang lascia libertà totale: nessuna libreria, server,
database, login o architettura è imposta.

SicLang non è un framework né una libreria, e non genera codice. Contiene quattro cose: il
linguaggio, i controlli, la semantica del linguaggio come la definisce l'interprete di
riferimento e i contratti che rendono possibile la verifica. Tutto il resto (il backend,
trasporto, login, interfaccia, integrazioni) è codice del progetto, scritto dall'AI con le
librerie scelte per quel progetto, e i gate lo controllano.

**Una fonte, tre viste.** In un progetto SicLang la specifica, la documentazione e i test
sono la stessa cosa, e il codice viene provato su di essa a ogni modifica. La
documentazione non può restare indietro rispetto al codice: se il codice smette di fare
quello che la documentazione dice, la verifica fallisce.

Se è la prima volta, parti da [SicLang in breve](https://github.com/massimilianoenea/siclang/blob/main/docs/it/index.md): una pagina che spiega
come tutto si tiene insieme, con dei diagrammi.

## Com'è una specifica

Una specifica è Markdown: prosa libera, in qualsiasi lingua, blocchi ` ```yaml sic `
in YAML vincolato, con regole e condizioni in [CEL](https://cel.dev), e gli esempi che le
provano in blocchi ` ```gherkin sic `.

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
```

```gherkin
Scenario: adding an item already on the list increases its quantity
  Given the fixture home_list
  And this Item exists:
    | as   | list      | name | quantity |
    | milk | groceries | milk | 1        |
  And I am anna
  When I call AddItem with { list: groceries, name: Milk, quantity: 2 }
  Then milk.quantity == 3
```

Ogni ambiguità è un errore di compilazione, ogni operazione è una transazione e ogni
errore a runtime porta alla riga della regola che l'ha dato.

## Provarlo

Serve [uv](https://docs.astral.sh/uv/); il backend della lista della spesa vuole Node 24
o più recente e npm, quello delle sale riunioni solo Python 3. `sic` si installa da PyPI,
gli esempi vengono dal repository. Gira su macOS e Linux.

```bash
uv tool install siclang
```

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
```

```bash
sic check examples/shopping-list
```

```bash
sic test examples/shopping-list
```

```bash
sic verify examples/shopping-list
```

`check` controlla la specifica; `test` ne esegue gli esempi sull'interprete di
riferimento; `verify` esegue il build del backend del progetto
(`examples/shopping-list/native/typescript`) e lo prova, attraverso ognuno dei suoi
driver, con gli stessi test: gli esempi, i casi della sua logica libera e sessioni di
richieste casuali confrontate con l'interprete.

## Come funziona

- **La specifica** diventa una rappresentazione intermedia (IR) con un interprete di
  riferimento, che ne è la semantica.
- **Il backend** è codice del progetto, in `native/`: lo scrive l'AI nel linguaggio e
  con le librerie che il progetto sceglie, con un piccolo runtime della semantica del
  linguaggio che legge la IR. Il manifest nomina i driver (`sic-driver@0.1`) con cui
  `sic` lo prova; SicLang non genera codice.
- **`sic verify`** esegue ogni esempio della specifica attraverso ogni driver, i casi
  della logica libera contro le sue garanzie e sessioni casuali, confrontando ogni
  risposta e tutti i dati con l'interprete. `sic` non chiama mai un modello.
- **L'interfaccia** è codice del progetto; il gate delle schermate esegue gli esempi
  della specifica attraverso di essa, in un browser, sul backend del progetto.
- **In produzione** ogni errore nomina la riga della specifica, letta dalla IR;
  `sic fix` porta un incidente a una riproduzione e, quando si può, a una correzione
  provata.

## Cosa dà, e cosa costa

Con SicLang un agente consegna la stessa applicazione funzionante e, insieme, quello che il
codice scritto direttamente non lascia mai: le regole scritte separate dal codice, una documentazione
sempre allineata al codice perché è la stessa fonte, test che restano al progetto, e un gate che controlla il codice su ogni regola a ogni modifica. Il
gate cattura ogni regola sbagliata messa nelle specifiche (il 100%); scrivendo il codice
direttamente non resta nessun test. Le stesse regole controllano un backend in qualunque
linguaggio, e un errore in produzione porta alla riga della specifica che viola.

Oggi questo lavoro costa di più all'agente: circa 2,3 volte scrivere il codice
direttamente. Il costo è in fase di ottimizzazione ed è già sceso di circa il 15%. I numeri:
[Benchmark](https://github.com/massimilianoenea/siclang/blob/main/docs/it/benchmark.md).

## Documentazione

Il sito: **https://massimilianoenea.github.io/siclang/it/**. Nel repository la
documentazione italiana è in [`docs/it/`](https://github.com/massimilianoenea/siclang/tree/main/docs/it/), quella inglese in [`docs/`](https://github.com/massimilianoenea/siclang/tree/main/docs/).

| Da leggere | Cosa c'è |
| --- | --- |
| [Sintassi](https://github.com/massimilianoenea/siclang/blob/main/docs/it/syntax.md) | Il riferimento del linguaggio, v0.1 |
| [Piano](https://github.com/massimilianoenea/siclang/blob/main/docs/it/plan.md) | Visione, regola, fasi concluse e traguardi aperti |
| [Decisioni](https://github.com/massimilianoenea/siclang/blob/main/docs/it/decisions.md) | Il registro delle decisioni (D1, D2, …) |
| [Runtime](https://github.com/massimilianoenea/siclang/blob/main/docs/it/runtime.md), [Driver](https://github.com/massimilianoenea/siclang/blob/main/docs/it/driver.md), [Verifica](https://github.com/massimilianoenea/siclang/blob/main/docs/it/verify.md) | Cosa deve fare un backend e come si prova |
| [Codice del progetto](https://github.com/massimilianoenea/siclang/blob/main/docs/it/native.md), [Schermate](https://github.com/massimilianoenea/siclang/blob/main/docs/it/screens.md) | Cosa scrive il progetto e cosa controlla SicLang |
| [Benchmark](https://github.com/massimilianoenea/siclang/blob/main/docs/it/benchmark.md) | Un agente con SicLang e senza: costo, tempo, difetti |

Il lavoro si segue sulla [bacheca](https://github.com/users/massimilianoenea/projects/3).

## Stato

Versione 0.1, sperimentale. Il linguaggio, l'interprete di riferimento, la verifica di un
backend attraverso i suoi driver, il gate delle schermate e l'auto-fix funzionano e sono
provati in CI, su due backend di esempio (TypeScript su Node, Python); la sintassi può
ancora cambiare prima della 1.0 ([decisione D47](https://github.com/massimilianoenea/siclang/blob/main/docs/it/decisions.md)). `sic` è su PyPI. Prossimo passo:
un nuovo progetto vero costruito da zero.

## Licenza

`sic` e il resto del repository: [Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE). SicLang non mette codice in un
progetto: la specifica, le schermate e `native/`, backend compreso, sono del progetto.
Quello che `sic` scrive in `.sic/` o stampa per la specifica (l'IR, la pagina del canvas,
gli esempi che suggerisce) è sotto [0BSD](https://github.com/massimilianoenea/siclang/blob/main/LICENSE-0BSD): nessuna condizione, nemmeno una
nota.

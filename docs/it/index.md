# SicLang in breve

*Spec Is Code*: si esegue quello che la specifica dice, *sic*, così come è scritto.

Questa pagina spiega come funziona SicLang, a chi sviluppa e non l'ha mai sentito nominare.
Le altre pagine vanno più a fondo; l'ultima sezione dice dove.

## Cos'è e quale problema risolve

Oggi un'AI sa scrivere un'applicazione intera partendo da una conversazione. Scriverla non
è più la parte difficile. La parte difficile è sapere che quello che ha scritto fa ciò che
hai chiesto, e che lo fa ancora dopo la modifica successiva.

SicLang è un **linguaggio di specifica**. Una specifica dice **che cosa** fa
l'applicazione: le entità, le operazioni, le regole, i permessi, gli errori e gli esempi
che la mostrano al lavoro. Non dice mai **come**: nessuna libreria, server, database,
login o architettura è imposta. `sic`, la toolchain, **controlla** la specifica e
**dimostra** che l'applicazione costruita a partire da essa fa quello che la specifica
dice.

SicLang non è un framework né una libreria, e non genera codice. Contiene quattro cose: il
linguaggio, i controlli, la semantica del linguaggio (scritta con precisione ed eseguita
da un interprete di riferimento) e i contratti che rendono possibile la verifica. Tutto il
resto è codice del progetto, scritto dall'AI con le librerie scelte per quel progetto.

## Chi fa che cosa

- **La persona** parla con l'AI. Nessuno modifica a mano i file della specifica.
- **L'AI** scrive la specifica, le schermate e il codice del progetto (backend compreso), e
  li cambia quando la persona chiede qualcosa di diverso.
- **`sic`** controlla, esegue e verifica. Non chiama mai un modello e non scrive mai nel
  codice del progetto.
- **Il canvas** (`sic canvas`) serve solo a rivedere: la persona guarda le schermate invece
  di leggere il codice.

```mermaid
flowchart LR
    P([Persona]) -- "chiede a parole" --> AI([AI])
    AI -- scrive --> S["spec/<br/>cosa fa l'applicazione"]
    AI -- scrive --> U["ui/<br/>le schermate"]
    AI -- scrive --> N["native/<br/>il backend"]
    S --> C{{"sic<br/>check, test, verify"}}
    U --> C
    N --> C
    C -- "passa, oppure un errore preciso" --> AI
    C -- "schermate da guardare<br/>(canvas)" --> P
```

## Le parti di un progetto

```mermaid
flowchart TB
    subgraph Progetto
        Y["project.yaml<br/>il manifest"]
        S["spec/*.md<br/>la specifica"]
        U["ui/<br/>l'interfaccia<br/>e la sua mappa screens.yaml"]
        N["native/&lt;linguaggio&gt;/<br/>il backend, in qualunque linguaggio"]
        D[".sic/<br/>quello che scrive sic"]
    end
    S -- "sic ir" --> D
    D -- "SIC_IR" --> N
    N -- "driver<br/>sic-driver@0.1" --> V(("sic verify"))
    U -- "segni nella pagina" --> G(("gate delle schermate"))
    S --> V
    S --> G
```

| Parte | Cosa contiene | Chi la scrive |
| --- | --- | --- |
| `project.yaml` | il manifest: il nome del progetto, la versione della grammatica, il fuso orario, il comando di build e i driver del backend, la cartella dell'interfaccia | l'AI |
| `spec/` | la specifica: Markdown con prosa e blocchi `yaml sic` | l'AI |
| `ui/` | l'interfaccia, con lo stack che il progetto sceglie, e la sua mappa `ui/screens.yaml` | l'AI |
| `native/<linguaggio>/` | il backend e tutto il resto che gira: trasporto, login, store, scheduler | l'AI |
| `.sic/` | quello che scrive `sic`: la IR (la forma controllata della specifica), il canvas, le riproduzioni degli incidenti | `sic` |

`sic` non scrive mai in `ui/` né in `native/`.

## Che aspetto ha una specifica

Una specifica è Markdown: prosa in qualunque lingua e blocchi `yaml sic` in un YAML con
regole precise, con le regole e le condizioni in [CEL](https://cel.dev). Ecco una versione
accorciata di un'operazione di `examples/shopping-list/spec/lists.md` (quella vera emette
anche l'evento `ItemAdded`), con uno dei suoi esempi:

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

- `input` e `output` dicono i tipi dell'operazione. `ItemName` e `Quantity` sono tipi che
  la specifica definisce, con i loro vincoli.
- `allow` dice chi può chiamarla: un membro della famiglia della lista.
- `steps` dicono cosa succede. Ogni operazione è una sola transazione: se un passo
  fallisce, non viene scritto niente.
- L'`example` è un test scritto come una piccola storia: i record di partenza (`given`),
  chi agisce (`actor`), la chiamata (`when`) e cosa deve valere dopo (`then`).

Ogni ambiguità è un errore di compilazione, e ogni errore a runtime porta alla riga della
regola che l'ha sollevato. La sintassi è in [Sintassi](syntax.md).

## L'interfaccia

L'interfaccia è parte del progetto quanto il backend, e `sic` controlla anche lei. La
scrive l'AI in `ui/`, con qualunque stack web (React, Angular, ...) e qualunque libreria
di componenti. SicLang non disegna niente. Chiede due cose, che insieme formano il
contratto `ui@0.1`:

- una **mappa**, `ui/screens.yaml`: le schermate, ognuna con il suo indirizzo, le query
  che mostra e le operazioni che offre;
- pochi **segni nella pagina** (`data-sic-op`, `data-sic-input`, ...) che dicono al
  gate quale form esegue quale operazione e quale campo è quale input.

```yaml
screens:
  ShoppingList:
    path: /lists/:list
    params: {list: ShoppingList}
    shows: [GetShoppingList, ItemsToBuy]
    offers: [AddItem, MarkBought, RemoveItem]
```

Il **gate delle schermate** (`sic test <progetto> --screens`) apre un browser vero
(Chromium). Per ogni esempio della specifica compila i form come farebbe una persona,
preme i pulsanti e confronta quello che è successo con quello che dice l'interprete di
riferimento. Se l'API risponde con un errore, la schermata deve mostrarlo. Se la
specifica dice che un utente non può fare una cosa, la schermata non deve lasciargliela
fare. Oggi il gate controlla solo interfacce web. I segni, i controlli e i dettagli sono in
[Schermate](screens.md).

## Il backend

Il backend è codice del progetto, in qualunque linguaggio, in `native/<linguaggio>/`. Gli
esempi ne hanno uno in TypeScript su Node (la lista della spesa) e uno in Python con la
sola libreria standard (le sale riunioni). Segue la semantica del linguaggio, fa quello
che dice ogni operazione e contiene tutto quello che sta intorno: il trasporto (HTTP o
altro), il login, gli store, lo scheduler.

`sic` non lo legge. Gli parla solo attraverso un **driver**: un piccolo programma del
progetto che legge una richiesta JSON per riga e risponde con una riga JSON. `sic` manda le
stesse richieste al driver e all'interprete di riferimento, e confronta le risposte e i
dati.

```mermaid
sequenceDiagram
    participant S as sic
    participant R as interprete di riferimento
    participant D as driver (codice del progetto)
    D->>S: ready: sic-driver@0.1
    S->>D: seed: i record dell'esempio
    S->>R: gli stessi record
    S->>D: call AddItem, come anna
    S->>R: la stessa chiamata
    D-->>S: risposta
    R-->>S: risposta
    S->>D: dump: tutti i dati
    Note over S: stessa risposta, stessi dati?
```

Il contratto è in [Driver](driver.md), la semantica che il backend deve seguire in
[Runtime](runtime.md), e cosa scrive il progetto in [Codice del progetto](native.md).

## Cosa si può costruire

- **Interfacce web**, con qualunque stack, in `ui/`. Il gate le controlla in un browser
  vero contro gli esempi. Oggi si controllano solo le interfacce web.
- **Backend e API**, in qualunque linguaggio, in `native/<linguaggio>/`, controllati
  attraverso il driver.
- **Attività pianificate** (`schedule`), **reazioni a eventi** (`event`, `reaction`),
  **integrazioni con servizi esterni** (`integration`, con `on_failure` per quando il
  servizio non risponde) e **logica libera descritta da garanzie** (`logic`: il codice lo
  scrive l'AI e lo si controlla contro le garanzie).
- **ETL, in parte.** Uno `schedule` può leggere da un sistema esterno attraverso
  un'`integration`, trasformare i dati con le espressioni, arricchire i record esistenti
  uno alla volta (`update` su una lettura `all`, con una chiamata all'integrazione per
  record) e creare o aggiornare record. Non può ancora creare un record per ogni riga
  letta dall'esterno: i passi non hanno un "per ciascuno"
  ([issue #26](https://github.com/massimilianoenea/siclang/issues/26), rimandata). Oggi il
  ciclo sulle righe della sorgente sta nel codice del progetto, che chiama un'operazione
  della specifica per ogni riga. La specifica tiene le regole che ogni riga deve
  rispettare, e gli esempi le controllano.
- **Tutto quello che chiama l'API del backend** (uno strumento a riga di comando, un'app
  per telefono, un bot) può essere codice del progetto. Ma `sic` verifica solo il backend
  (attraverso il driver) e le schermate web (attraverso il gate).

## Come funziona la verifica

```mermaid
flowchart LR
    SP["spec/"] --> CK["sic check<br/>la specifica e la mappa delle schermate"]
    CK --> T["sic test<br/>gli esempi sull'<br/>interprete di riferimento"]
    T --> VF
    T --> SG["sic test --screens<br/>gli esempi attraverso le<br/>schermate vere, in Chromium"]
    subgraph VF ["sic verify, per ogni driver"]
        direction TB
        B["build"] --> E["gli esempi della specifica"]
        E --> L["i casi della logica"]
        L --> M["la semantica del linguaggio"]
        M --> RS["sessioni casuali<br/>confrontate con l'interprete"]
    end
    VF --> OK(["quello che è stato costruito fa quello che dice la specifica"])
    SG --> OK
```

- `sic check` controlla la specifica: tipi, riferimenti, regole e la mappa delle
  schermate.
- `sic test` esegue gli esempi sull'interprete di riferimento. Non serve nessun backend.
- `sic verify` costruisce il backend e, attraverso ogni driver, esegue gli esempi, i casi
  di ogni `logic` (ogni risposta deve rispettare le sue garanzie), un elenco fisso di casi
  sulla semantica del linguaggio e sessioni casuali: migliaia di richieste mirate ai bordi
  della specifica, mandate al backend e all'interprete. Le risposte (con la riga della
  regola che ha sollevato ogni errore) e i dati devono essere uguali. Un fallimento viene
  ridotto alla sequenza più corta che fallisce ancora e stampato come un esempio da
  aggiungere alla specifica.
- `sic test --screens` è il gate delle schermate, descritto sopra.
- **`sic fix`** chiude il cerchio per la produzione. Quando una chiamata fallisce in modo
  inatteso, il backend può scrivere un *incidente*. `sic fix` lo riesegue sull'interprete e
  sul backend e dice di chi è l'errore: della specifica (decide una persona), di una
  `logic` o del resto del backend (l'AI corregge il codice, e `sic fix --check` controlla
  la correzione).

```mermaid
flowchart LR
    A["una chiamata fallisce<br/>in produzione"] --> I["incidente<br/>sic-incident/0.1"]
    I --> F["sic fix<br/>riproduce e riduce"]
    F --> X{"chi fallisce?"}
    X -- "anche l'interprete" --> SPEC["SPEC: una persona completa<br/>la specifica"]
    X -- "una garanzia o una logic" --> LG["LOGIC: l'AI la riscrive"]
    X -- "qualunque altra cosa" --> BK["BACKEND: l'AI lo corregge"]
    LG --> CH["sic fix --check"]
    BK --> CH
```

Dettagli: [Verifica](verify.md) e [Auto-fix](autofix.md).

## Provarlo

Serve [uv](https://docs.astral.sh/uv/). Il backend della lista della spesa richiede Node
24 o più recente e npm; quello delle sale riunioni solo Python 3. `sic` non è ancora su
PyPI: si usa da una copia del [repository](https://github.com/massimilianoenea/siclang).
Gira su macOS e Linux.

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py'
sic check examples/shopping-list
sic test examples/shopping-list
sic verify examples/shopping-list
```

## I comandi

| Comando | Cosa fa |
| --- | --- |
| `sic check <progetto>` | controlla la specifica e la mappa delle schermate |
| `sic ir <progetto>` | scrive la IR, `<progetto>/.sic/ir.json` |
| `sic test <progetto>` | esegue gli esempi sull'interprete di riferimento |
| `sic test <progetto> --screens` | li esegue attraverso le schermate del progetto, in un browser, sul backend del progetto |
| `sic canvas <progetto>` | scrive una pagina HTML con le schermate da rivedere |
| `sic design <progetto> "<richiesta>"` | prepara una modifica all'interfaccia chiesta a parole; `--check`, `--accept` e `--discard` la concludono |
| `sic verify <progetto>` | il gate di verifica sul backend del progetto, attraverso i suoi driver |
| `sic fix <progetto> <incidente>` | da un incidente di produzione a una correzione provata (`--check` controlla la correzione) |
| `sic --version` | la versione della toolchain |

## Dove andare dopo

| Pagina | Cosa c'è |
| --- | --- |
| [Sintassi](syntax.md) | Il riferimento del linguaggio, v0.1 |
| [IR](ir.md) | La forma controllata della specifica e l'interprete di riferimento |
| [Runtime](runtime.md) | La semantica del linguaggio, con precisione, per chi scrive un backend |
| [Driver](driver.md) | Il contratto `sic-driver@0.1` con cui `sic` prova il backend |
| [Verifica](verify.md) | Come `sic verify` dimostra che il backend fa quello che dice la specifica |
| [Codice del progetto](native.md) | Il backend e tutto il resto che il progetto scrive in `native/` |
| [Schermate](screens.md) | L'interfaccia, il suo contratto e il gate delle schermate |
| [Auto-fix](autofix.md) | Da un incidente in produzione a una correzione provata |
| [Distribuzione](distribution.md) | Installare `sic` |
| [Piano](plan.md) | Visione, regola, fasi completate e tappe aperte |
| [Decisioni](decisions.md) | Il registro delle decisioni (D1, D2, ...) |

Il lavoro si segue sulla [roadmap](https://github.com/users/massimilianoenea/projects/3).
`sic` e il resto del repository sono sotto
[Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE); quello che un
progetto scrive, backend compreso, è del progetto.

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

Una specifica si legge come un documento: è soprattutto **prosa, in linguaggio naturale**,
con dentro dei blocchi precisi che `sic` controlla ed esegue. Per questo è anche la
**documentazione del progetto**, e resta vera: se il codice smette di fare quello che dice,
la verifica fallisce.

SicLang non è un framework né una libreria, e non genera codice. Contiene quattro cose: il
linguaggio, i controlli, la semantica del linguaggio (scritta con precisione ed eseguita
da un interprete di riferimento) e i contratti che rendono possibile la verifica. Tutto il
resto è codice del progetto, scritto dall'AI con le librerie scelte per quel progetto.

## Chi fa che cosa

La persona e l'AI si parlano in due modi:

- **a parole, per quello che l'applicazione fa.** La persona dice cosa vuole, nella sua
  lingua: «una richiesta che nessuno conferma deve scadere quando arriva il suo orario».
  L'AI lo scrive nella specifica, come prosa e come regola, e cambia il codice di
  conseguenza. Quando qualcosa non è chiaro, chiede.
- **con il canvas, per come appare.** La persona guarda le schermate vere, in ogni stato
  degli esempi, sul computer e sul telefono, e indica gli elementi per nome: «sposta
  `AddItem` sotto `ItemsToBuy`». Prima di accettare una modifica vede le schermate prima e
  dopo.

Nessuno modifica a mano i file. I ruoli:

- **La persona** chiede, rivede e decide. Legge la specifica quando vuole sapere cosa fa
  l'applicazione, e guarda il canvas quando vuole vedere come appare.
- **L'AI** scrive la specifica, le schermate e il codice del progetto (backend compreso), e
  li cambia quando la persona chiede qualcosa di diverso.
- **`sic`** controlla, esegue e verifica. Non chiama mai un modello e non scrive mai nel
  codice del progetto.
- **Il canvas** (`sic canvas`) è una pagina HTML con le schermate da rivedere: serve a
  guardare, non a modificare.

```mermaid
flowchart LR
    P([Persona]) -- "a parole:<br/>cosa deve fare" --> AI([AI])
    P -- "dal canvas:<br/>questa schermata, questo elemento" --> AI
    AI -- scrive --> S["spec/<br/>prosa e regole"]
    AI -- scrive --> U["ui/<br/>le schermate e la loro mappa"]
    AI -- scrive --> N["native/<br/>il backend"]
    S --> C{{"sic<br/>check, test, verify"}}
    U --> C
    N --> C
    C -- "passa, oppure un errore preciso" --> AI
    C -- "il canvas:<br/>le schermate da guardare" --> P
    S -- "si legge come<br/>documentazione" --> P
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
| `spec/` | la specifica: documenti Markdown, prosa nella lingua del progetto con dentro i blocchi `yaml sic` e `gherkin sic` | l'AI |
| `ui/` | l'interfaccia, con lo stack che il progetto sceglie, e la sua mappa `ui/screens.yaml` | l'AI |
| `native/<linguaggio>/` | il backend e tutto il resto che gira: trasporto, login, store, scheduler | l'AI |
| `.sic/` | quello che scrive `sic`: la IR (la forma controllata della specifica), il canvas, le riproduzioni degli incidenti | `sic` |

`sic` non scrive mai in `ui/` né in `native/`.

## Che aspetto ha una specifica

Una specifica è un documento Markdown, e si legge come un documento. Ha titoli e
paragrafi, nella lingua che il progetto sceglie: i paragrafi spiegano cosa fa
l'applicazione e perché, come li spiegherebbe una persona. Dove una frase diventa una
regola, segue un blocco `yaml sic` che dice la stessa cosa in una forma precisa, con le
condizioni in [CEL](https://cel.dev). La prosa è per le persone; i blocchi sono quello
che `sic` controlla ed esegue.

Questa è una sezione vera di `examples/meeting-rooms/spec/bookings.md`, la specifica delle
sale riunioni, scritta in italiano:

````markdown
## Chiedere una sala

La sala deve essere in servizio e abbastanza grande per l'organizzatore e i suoi
invitati. L'organizzatore non conta tra gli invitati. Gli invitati si scelgono tra i
colleghi, cioè le altre persone dell'ufficio, in ordine di email.

```yaml sic
operation: RequestBooking
input:
  room: Room
  title: { type: Text, length: 1..80, trim: true }
  starts_at: Timestamp
  ends_at: Timestamp
  attendees: many<User>
output: Booking
allow: authenticated
steps:
  - require: input.room.active
    else: room_out_of_service
  - require: input.ends_at > input.starts_at && input.ends_at <= input.starts_at + hours(8)
    else: bad_interval
  - require: size(input.attendees) < input.room.capacity
    else: room_too_small
  - require: "!(me in input.attendees)"
    else: organizer_invited
  - create: Booking
    as: booking
    set:
      room: input.room
      organizer: me
      title: input.title
      starts_at: input.starts_at
      ends_at: input.ends_at
      attendees: input.attendees
  - return: booking
```
````

Ogni frase del paragrafo ha la sua riga nel blocco. «In servizio» è
`require: input.room.active`, con l'errore `room_out_of_service`. «Abbastanza grande per
l'organizzatore e i suoi invitati» è `size(input.attendees) < input.room.capacity`.
«L'organizzatore non conta tra gli invitati» è l'errore `organizer_invited`. Il resto del
blocco:

- `input` e `output` dicono i tipi dell'operazione;
- `allow` dice chi può chiamarla: chiunque abbia un account;
- `steps` dicono cosa succede. Ogni operazione è una sola transazione: se un passo
  fallisce, non viene scritto niente.

Più avanti, lo stesso documento ha gli **esempi**: piccole storie con un titolo in
linguaggio naturale, scritte in Gherkin, che sono anche i test. Questo dice che quattro invitati non entrano
nella Sala Rossa, che ha quattro posti:

```gherkin sic
Feature: Bookings

  Scenario: a room too small for the attendees
    Given the fixture agenda
    And these User exist:
      | as    | email             |
      | dario | dario@example.com |
      | elena | elena@example.com |
    And I am anna
    When I call RequestBooking with { room: red, title: "All hands", starts_at: 2026-01-03T09:00:00Z, ends_at: 2026-01-03T10:00:00Z, attendees: [bruno, carla, dario, elena] }
    Then it fails with room_too_small
```

I record di partenza (`Given`), chi agisce (`I am`), la chiamata (`When`) e cosa deve
valere dopo (`Then`). Ogni ambiguità è un errore di compilazione, e ogni errore a runtime
porta alla riga della regola che l'ha sollevato. La specifica della lista della spesa,
`examples/shopping-list`, è scritta allo stesso modo in inglese. La sintassi è in
[Sintassi](syntax.md).

## La specifica è la documentazione

In un progetto SicLang la specifica, la documentazione e il codice sono tre viste di una
sola fonte: la specifica dice cosa fa l'applicazione, si legge come la documentazione, e il
codice viene provato su di essa a ogni modifica. Così la documentazione è sempre allineata
al codice; non c'è un documento dei requisiti a parte, che invecchia mentre il codice
cambia. La specifica è quel documento:

- **si legge** come qualunque documentazione, su GitHub o in un sito: titoli, paragrafi,
  tabelle, nella lingua del progetto;
- **è precisa**: ogni regola scritta a parole ha il suo blocco, e `sic check` rifiuta un
  blocco ambiguo o incoerente con il resto;
- **resta vera**: gli esempi sono i casi d'uso del documento e sono anche i test. `sic test` li
  esegue sull'interprete di riferimento, `sic verify` sul backend, il gate nelle
  schermate. Se il codice smette di fare quello che il documento dice, la verifica
  fallisce;
- **cambia per prima**: quando la persona chiede qualcosa di diverso, l'AI cambia la
  specifica, prosa e blocchi insieme, e da lì il codice.

```mermaid
flowchart LR
    R["una richiesta<br/>a parole"] --> SP["la specifica<br/>prosa, regole, esempi"]
    SP -- "la leggono" --> PE(["le persone"])
    SP -- "la eseguono" --> CK["sic test, sic verify,<br/>il gate delle schermate"]
    CK -- "fallisce se il codice<br/>non fa quello che dice" --> AI([AI])
```

`sic` controlla i blocchi, non la prosa. Che il paragrafo dica la stessa cosa del suo
blocco è compito dell'AI che li scrive insieme e della persona che rivede.

## L'interfaccia

L'interfaccia è parte del progetto quanto il backend, e `sic` controlla anche lei. La
scrive l'AI in `ui/`, con qualunque stack web (React, Angular, ...) e qualunque libreria
di componenti. SicLang non disegna niente.

La persona dice all'AI come vuole le schermate in tre modi, che si usano insieme:

- **a parole**: «nella pagina della sala, metti le prenotazioni in una tabella». L'AI apre
  il lavoro con `sic design <progetto> "<richiesta>"`, che mette da parte l'interfaccia com'è
  e le prepara il brief. Se la richiesta tocca la specifica (un dato, una regola, un
  ordinamento che non c'è), l'AI non cambia niente e dice cosa servirebbe nella specifica;
- **con il canvas**: `sic canvas <progetto>` scrive una pagina HTML con le schermate di ogni
  esempio, prima, al momento della conferma e dopo, sul computer e sul telefono. Ogni
  elemento segnato porta il suo nome: il form di un'operazione (`RequestBooking`), un suo
  campo (`RequestBooking.title`), la lista di una query (`RoomBookings`), o un nome dato
  con `data-sic`. Un tocco copia il nome, così la persona può indicare all'AI proprio
  quell'elemento. Prima di accettare una modifica,
  `sic design <progetto> --check --canvas` mostra ogni schermata prima e dopo;
- **con la mappa in YAML**, `ui/screens.yaml`, che si legge come un indice: le schermate,
  ognuna con il suo indirizzo, le query che mostra e le operazioni che offre. «Aggiungi
  una schermata con le mie prenotazioni» diventa una voce nuova nella mappa:

```yaml
screens:
  Home:
    path: /
    home: true
    shows: [OutOfService]
    offers: [CreateRoom, DeleteRoom]
  Room:
    path: /rooms/:room
    params: {room: Room}
    shows: [GetRoom, RoomBookings, Colleagues]
    offers: [RequestBooking, ExtendBooking, ConfirmBooking, CancelBooking, UpdateRoom, DeleteRoom]
```

```mermaid
sequenceDiagram
    participant P as Persona
    participant A as AI
    participant S as sic
    P->>A: «metti le prenotazioni in una tabella»
    A->>S: sic design "..." (mette da parte l'interfaccia, scrive il brief)
    A->>A: cambia i file di ui/
    A->>S: sic design --check --canvas
    S-->>A: la mappa, il check dell'interfaccia e il gate passano?
    S-->>P: il canvas: ogni schermata prima e dopo
    P->>A: «sì» (oppure: «sposta RoomBookings più in alto»)
    A->>S: sic design --accept (oppure --discard)
```

Oltre alla mappa, l'interfaccia mette nella pagina pochi **segni** (`data-sic-op`,
`data-sic-input`, ...) che dicono quale form esegue quale operazione e quale campo è quale
input. Mappa e segni insieme formano il contratto `ui@0.1`.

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
  Su una specifica che non passa `sic check` nomina solo il primo errore.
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

## Cosa dà, e cosa costa

Con SicLang un agente consegna la stessa applicazione funzionante e, insieme, quello che il
codice scritto direttamente non lascia mai: le regole scritte separate dal codice, una documentazione
sempre allineata al codice perché è la stessa fonte, test che restano al progetto, e un gate che controlla il codice su ogni regola a ogni modifica. Il
gate cattura ogni regola sbagliata messa nelle specifiche (il 100%); scrivendo il codice
direttamente non resta nessun test. Le stesse regole controllano un backend in qualunque
linguaggio, e un errore in produzione porta alla riga della specifica che viola.

Oggi questo lavoro costa di più all'agente: circa 2,3 volte scrivere il codice
direttamente. Il costo è in fase di ottimizzazione ed è già sceso di circa il 15%. I numeri:
[Benchmark](benchmark.md).

## SicLang e Gherkin

SicLang scrive i suoi esempi in Gherkin, la sintassi di Cucumber e del BDD: Scenario con
Given, When e Then ([D61](decisions.md)). Agenti e team la conoscono già, e costa
all'agente meno dello YAML che ha sostituito. Quello che SicLang non prende da Cucumber sono
le step definition. In Cucumber uno step significa quello che fa la sua step definition,
codice che scrive il team: gli scenari non girano prima che quel codice esista, e
controllano solo ciò che è scritto. In SicLang gli step sono un insieme fisso, e le regole
che provano hanno un significato proprio, quello dell'interprete di riferimento:
`sic check` e `sic test` controllano la specifica prima che esista un backend, e
`sic verify` aggiunge agli esempi le sessioni casuali. I soli esempi colgono circa l'80%
delle regole sbagliate, con le sessioni casuali tutte. Il backend parla con il gate
attraverso un contratto piccolo e fisso, quindi si può riscrivere in un altro linguaggio con
la stessa specifica, mentre le step definition si riscrivono insieme al codice.

Per test di accettazione che un team legge sopra codice che ha già, Cucumber basta e costa
meno. SicLang serve quando la specifica deve essere la fonte unica che controlla da sola
qualunque backend ([D60](decisions.md)).

## Provarlo

Serve [uv](https://docs.astral.sh/uv/). Il backend della lista della spesa richiede Node
24 o più recente e npm; quello delle sale riunioni solo Python 3. `sic` si installa da
PyPI; gli esempi vengono dal [repository](https://github.com/massimilianoenea/siclang).
Gira su macOS e Linux.

```bash
uv tool install siclang
git clone https://github.com/massimilianoenea/siclang && cd siclang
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
| `sic canvas <progetto>` | scrive una pagina HTML con le schermate di ogni esempio e il nome di ogni elemento, da rivedere |
| `sic design <progetto> "<richiesta>"` | prepara una modifica all'interfaccia chiesta a parole; `--check` la prova (con `--canvas` mostra le schermate prima e dopo), `--accept` e `--discard` la concludono |
| `sic verify <progetto>` | il gate di verifica sul backend del progetto, attraverso i suoi driver |
| `sic verify <progetto> --mutants` | quanto vale il gate su questa specifica: cosa prende dei suoi mutanti, e le regole che non distingue |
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
| [Benchmark](benchmark.md) | Un agente con SicLang e senza: token, tempo, difetti |
| [Piano](plan.md) | Visione, regola, fasi completate e tappe aperte |
| [Decisioni](decisions.md) | Il registro delle decisioni (D1, D2, ...) |

Il lavoro si segue sulla [roadmap](https://github.com/users/massimilianoenea/projects/3).
`sic` e il resto del repository sono sotto
[Apache-2.0](https://github.com/massimilianoenea/siclang/blob/main/LICENSE); quello che un
progetto scrive, backend compreso, è del progetto.

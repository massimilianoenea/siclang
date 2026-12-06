# La semantica del linguaggio, per un backend — v0.1 (bozza)

Questa pagina fissa con precisione la semantica del linguaggio. La leggono quelli che
scrivono un backend (l'AI): dice cosa deve fare ogni valore, ogni errore e ogni controllo.

SicLang non genera codice (D52): il backend è codice del progetto, scritto dall'AI in
`native/<target>/` nel linguaggio e con le librerie che il progetto sceglie
([`native.md`](native.md)). Qualunque sia il linguaggio, il backend deve fare quello che
la specifica dice, con la semantica del linguaggio: gli stessi valori, gli stessi errori
con le stesse righe, lo stesso ordine dei controlli.

Scritta una volta per progetto, questa parte è di solito un piccolo modulo che non sa
niente del dominio del progetto e legge tutto dalla IR. Negli esempi è
`native/typescript/runtime.ts` (la lista della spesa) e `native/python/siclang_rt.py` (le
sale riunioni). Il resto del backend (quello che fa ogni operazione, gli store, il
trasporto, il login) lo usa.

Questa pagina è la guida che l'AI del progetto segue per scrivere quel modulo. Descrive
semantica e controlli, mai codice: come scriverlo, e con quali librerie, è una scelta del
progetto, e SicLang non fornisce un runtime da copiare o da cui dipendere. La semantica la
definisce l'interprete di riferimento ([`tools/sic_run.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_run.py),
dietro il driver in [`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)),
e `sic verify` confronta il backend con lui ([`verify.md`](verify.md)). Dove questa pagina
e l'interprete non sono d'accordo, uno dei due ha un bug: diventa una issue.

## La IR come fonte

Il runtime legge la specifica dalla IR ([`ir.md`](ir.md)), il JSON che scrive `sic ir`:
i tipi e i loro vincoli, le entità con i loro campi, stati, transizioni, chiavi `unique`
e invarianti, gli input di ogni operazione, gli errori che può dare, e la riga (`at`) di
ogni regola.

- Sotto `sic` (la build, i driver) `SIC_IR` è il percorso assoluto della IR scritta per
  quell'esecuzione. Il backend la legge, o ne tiene una copia sua: deve essere la IR
  della specifica che si sta verificando.
- In produzione anche il server ha bisogno della IR: il deploy esegue `sic ir <project>`
  (che scrive `<project>/.sic/ir.json`) prima di avviarlo, o distribuisce la copia che
  il backend tiene. Gli esempi leggono `SIC_IR` e, senza, `<project>/.sic/ir.json`.
- **Una riga della specifica non si scrive mai a mano nel backend.** Ogni `at` si legge
  dalla IR, trovato per significato: il `require` di un'operazione dal suo errore, un
  campo dal suo nome, una transizione dal suo nome. Quando la specifica cambia, le righe
  si spostano e il backend le segue senza una modifica.

## I valori

Un valore arriva dal driver o dal trasporto come JSON ([`driver.md`](driver.md#i-valori-in-json))
e si controlla in due fasi (vedi [l'ordine dei controlli](#ordine-dei-controlli)):
prima la forma, poi i vincoli e i record.

### Testo

- `trim` toglie lo spazio bianco alle due estremità, i caratteri che Unicode chiama spazio
  bianco: tab, a capo (line feed), tab verticale, avanzamento di pagina (form feed), ritorno a capo (carriage return), `U+001C`–`U+001F`,
  spazio, `U+0085`, `U+00A0`, `U+1680`, `U+2000`–`U+200A`, `U+2028`, `U+2029`, `U+202F`,
  `U+205F`, `U+3000` (lo `str.strip()` dell'interprete, in Python). `U+FEFF` (il byte
  order mark) e `U+200B` (lo spazio a larghezza zero) non sono spazio bianco. Un
  linguaggio il cui trim toglie un insieme diverso (il `trim()` di JavaScript toglie
  `U+FEFF` e tiene `U+001C`–`U+001F` e `U+0085`) non deve usarlo così com'è.
- `length` conta i **code point**, non le unità UTF-16 né i byte né quello che un
  lettore vede come un carattere: `"😀"` è lungo 1, una `e` seguita da un accento
  combinante è lunga 2. `size()` su un testo conta allo stesso modo.
- L'ordine dei testi è l'ordine dei loro code point, confrontati uno alla volta (un
  linguaggio che confronta unità UTF-16 ordina `"😀"` e `"ﬀ"` al contrario).
- `case: insensitive` cambia solo i confronti: il testo si tiene come è scritto. Due
  testi sono uguali quando è uguale il loro **minuscolo** (la mappatura minuscola
  predefinita di Unicode, come la dà lo `str.lower()` di Python, non il case folding:
  `"ß"` e `"SS"` sono diversi, `"É"` ed `"é"` sono uguali, una `"Σ"` finale diventa `"ς"`,
  `"İ"` diventa due code point), e si ordinano per i code point del loro minuscolo.
  Un confronto non distingue maiuscole e minuscole quando uno dei due lati non le
  distingue: un campo, un input o un tipo con
  nome con `case: insensitive`, o un parametro di una regola di un tipo così. Lo stesso
  vale per `startsWith`, `endsWith` e `contains`, e per le chiavi `unique`.
- Quando un valore entra in un campo o in un input: prima `trim`, poi il controllo della
  lunghezza sul testo già ripulito.

### Email

Un testo con esattamente una `@`, almeno un carattere prima e dopo, e nessuno spazio
bianco da nessuna parte (lo schema `^[^@\s]+@[^@\s]+$`, con lo spazio bianco come sopra,
applicato a tutto il testo: un a capo finale è `invalid_input`). Nient'altro si
controlla: nessuna regola sul dominio, nessuna lunghezza. Le email si
confrontano tenendo conto delle maiuscole, a meno che un tipo dica altro; l'`email` del
`User` predefinito è unica tenendo conto delle maiuscole.

### Integer

- Da -(2^53 - 1) a 2^53 - 1. In JSON un numero senza parte decimale (`5.0` vale `5`);
  tutto quello che sta fuori dall'intervallo è `invalid_input`.
- L'aritmetica è esatta: l'interprete calcola con interi di qualunque grandezza, e un
  valore si controlla solo quando si scrive in un campo o in un input, si restituisce o
  si emette. Una somma di due quantità grandi che esce dall'intervallo è `invalid_input`
  alla riga del campo in cui si scrive, e non si scrive niente. Un backend i cui numeri
  sono double deve comunque calcolare queste somme in modo esatto (o sapere che non
  possono capitare).
- `/` tra due interi tronca verso zero (`-7 / 2` vale `-3`); `%` prende il segno del
  dividendo (`-7 % 2` vale `-1`). La divisione per zero è un errore inatteso
  (`internal`).

### Decimal

Un numero in virgola mobile binary64 (IEEE 754 double), finito: quello che un numero JSON
è nella maggior parte dei linguaggi. Un `Decimal` è tale con o senza parte decimale: `5` e
`5.0` sono lo stesso `Decimal`. L'aritmetica è quella di binary64. Un `Integer` con un
`Decimal` dà un `Decimal`.

- `/` tiene la parte decimale quando almeno un lato è un `Decimal` (`5 / 2` tra due
  `Decimal` vale `2.5`); solo due `Integer` si dividono come interi. `%` prende il segno
  del dividendo, come per gli interi (`-7.5 % 2` vale `-1.5`, la `fmod` del C). La
  divisione per zero è un errore inatteso (`internal`).
- Un `Decimal` senza parte decimale va dove va un `Integer`, controllato sul valore
  (D50), da dovunque venga: un input, un campo o un calcolo (`2.5 * 2` in un campo
  `Integer` vale `5`). Uno con parte decimale lì è `invalid_input`.

### Date

Un giorno vero scritto `YYYY-MM-DD`: `2026-02-30` è `invalid_input`. `date(t)` è il
giorno dell'istante `t` nel fuso orario del manifest (`timezone`, UTC se manca, D38).

### Timestamp e Duration

- In JSON un `Timestamp` è `YYYY-MM-DDTHH:MM:SSZ` con da 0 a 3 cifre di frazione (`.1`,
  `.12`, `.123`), in UTC, e un istante vero: l'ora 24, il minuto 60, il secondo 60 o il
  30 febbraio sono `invalid_input`. Gli anni vanno da 1 a 9999. Solo quella forma: un
  offset (`+00:00`), quattro cifre di frazione, un punto senza cifre, una `z` o una `t`
  minuscole, uno spazio al posto di `T`, i secondi mancanti, un segno o cinque cifre
  nell'anno, uno spazio dopo sono tutti `invalid_input` (un parser come `Date.parse` di
  JavaScript ne accetta diversi). In uscita si scrive sempre con tre cifre di
  millisecondi. Le cifre sono solo ASCII (le cifre a larghezza piena o arabo-indiane sono
  `invalid_input`), e dopo la `Z` non viene niente, nemmeno un a capo.
- La precisione è il millisecondo. `now` è fisso per tutta la chiamata; se manca, è
  l'orologio, tagliato al millisecondo.
- In JSON una `Duration` è un numero intero di millisecondi, letto come un `Integer`
  (`5.0` vale `5`), e non più lungo dell'intervallo dall'anno 1 all'anno 9999
  (±315537897599999 ms); fuori è `invalid_input`, `at: null`. Un intervallo che la
  specifica calcola ha lo stesso limite: `days(n)`,
  `hours(n)`, `minutes(n)` oltre quel limite, e un `+` o un `-` su istanti e durate il cui
  risultato cade fuori dagli anni da 1 a 9999, sono `invalid_input` alla riga
  dell'espressione (vedi [la riga delle espressioni](#la-riga-delle-espressioni)).

### Enumerazioni, stati, riferimenti, liste

- Un'enumerazione o uno stato è uno dei suoi valori, come testo.
- Un riferimento è l'id di un record di quell'entità, che deve esistere quando il valore
  entra in un input o in un campo (altrimenti `not_found`). Gli id sono opachi: interi
  entro ±(2^53 - 1), o testi se la riga `ready` del driver lo dice (`"ids": "text"`). Un
  id intero può arrivare come un numero senza parte decimale (`3.0` è il record 3), negli
  input, nei campi e nell'utente della richiesta. Un id della forma sbagliata, o fuori
  intervallo, è `invalid_input`, non `not_found`.
- Un `many<...>` toglie le ripetizioni, tenendo la prima di ognuna.
- Una struct ha esattamente i suoi campi: una chiave che non ha è `invalid_input`; un
  campo facoltativo mancante è mancante.

## Le espressioni

- `==`, `!=` e `in` confrontano valori; due riferimenti sono uguali quando puntano allo
  stesso record; due liste quando i loro elementi sono uguali nell'ordine; due valori
  mancanti sono uguali. I testi come in [Testo](#testo).
- `&&` e `||` valutano il lato destro solo quando serve, e `? :` solo il suo ramo.
- Leggere un campo di un valore mancante, `one` che trova più di un record, o un metodo
  dei testi su un valore mancante sono errori inattesi (`internal`): i controlli del
  compilatore (E0221, E0215) li tengono fuori da una specifica valida.
- **Un'espressione che può fallire si valuta solo quando serve.** In una lettura, il
  `where` si valuta per ogni record, da sinistra a destra: `item.state == "bought" &&
  item.bought_at < now - days(7)` con un `now` nell'anno 1 fallisce solo se qualche
  record è comprato, e una lettura senza record non fallisce. Un backend che calcola un
  valore così una volta sola, prima della lettura (per passarlo a una query del database,
  per esempio), deve fallire solo quando fallirebbe l'interprete: quando qualche record
  ci arriva.

### La riga delle espressioni

Nella IR alcuni nodi delle espressioni hanno un `at` loro, la riga dell'espressione in
cui stanno: `me.<field>` (`forbidden` se chi chiama non ha un record, D39), un valore con
campi scritto nell'espressione (`invalid_input` se non sta nel suo tipo, D48), `days`,
`hours`, `minutes`, e `+` o `-` su un `Timestamp` o una `Duration` (`invalid_input`
fuori intervallo). Un errore di uno di questi nodi porta l'`at` del nodo: nel `where` di
un'attività pianificata, la riga di quel `where`.

## Letture e ordine

- `all` con `where` tiene i record per cui la condizione è vera. Senza `order_by` non
  promette nessun ordine: `sic verify` confronta la sua risposta come un insieme.
- `order_by` confronta chiave per chiave. I valori mancanti vanno **in fondo**, che la
  chiave sia ascendente o `desc`: `desc` rovescia solo l'ordine dei valori presenti
  (D53). Un database che di default fa diversamente (Postgres mette i `NULL` per primi in
  un ordine `DESC`) va istruito in modo esplicito (`NULLS LAST`).
- A chiavi uguali, viene prima il record creato prima.
- Una pagina (`page<E>`) prende i record dopo `input.after` nell'ordine della lettura (il
  record `after` non deve più rispettare il `where`), al massimo `input.limit`; `next` è
  l'ultimo restituito quando ne seguono altri, altrimenti `null`.

## Scritture e transazioni

- Ogni chiamata (operazione, query, attività pianificata, `seed`) è una transazione:
  lavora su una copia dei dati e alla fine o si scrive tutto o non si scrive niente. Una
  transazione che fallisce annulla anche gli eventi che ha emesso.
- Alla fine di una transazione si controllano le chiavi `unique` e le invarianti, solo
  quelle i cui `reads` (nella IR) comprendono un'entità che la transazione ha scritto;
  una query non scrive niente e non ne controlla nessuna. Si controllano entità per
  entità nell'ordine della IR, prima le chiavi `unique`, poi le invarianti. In una chiave
  `unique` due valori mancanti sono uguali, e un testo con `case: insensitive` si
  confronta senza distinguere maiuscole e minuscole. Due record con la stessa chiave sono
  `conflict` alla riga dello `unique`; un record che rompe un'invariante è
  `invalid_input` alla riga dell'invariante.
- Un valore scritto in un campo (`create`, `update`, il `set` di una transizione) passa
  per il suo tipo e i suoi vincoli: un errore è `invalid_input` (o `not_found` per un
  record che non esiste) alla riga del campo. Un campo non dato prende il suo `default`.
- `update` e `apply` su una lettura lavorano su ogni record che la lettura trova, letto
  una volta prima della prima modifica. In un update del `crud` cambiano il record solo
  gli input che arrivano.
- `apply` da uno stato da cui la transizione non parte è `invalid_transition` alla riga
  della transizione.
- `delete` segue `on_delete` per ogni campo che punta al record: `cascade` cancella,
  `clear` svuota, `restrict` è `restricted` alla riga di quel campo. Il record esce anche
  da ogni lista `many<...>`.
- Id: l'interprete numera tutti i record con un solo contatore, che una transazione
  fallita restituisce. Un backend numera i suoi record come vuole (D34): unici per
  entità, stabili, e casuali per un'entità `unlinkable` (D40).

## Ordine dei controlli

Quando una richiesta è sbagliata in più modi, l'errore è il primo in quest'ordine. Il
backend lo deve rispettare: `sic verify` confronta il codice e la riga.

### Una chiamata

1. La riga è un oggetto JSON (`NaN` e `Infinity` non sono JSON): altrimenti
   `invalid_input`. Una richiesta è una riga, chiusa solo da un a capo (`"\n"`):
   `U+2028` e `U+2029` possono arrivare così come sono dentro una stringa, e non chiudono
   la riga ([`driver.md`](driver.md#il-protocollo)).
2. Il tipo di richiesta: una chiave che il contratto non ha, o un nome che non è un
   testo, è `no_such_call`.
3. L'ora (`now`): `invalid_input`.
4. L'utente: `null`, l'id di un `User` che esiste (anche `3.0`), o `{"email": e}` con
   l'email di un `User` (confrontata tenendo conto delle maiuscole). Tutto il resto,
   compreso un id che non esiste, è `unauthenticated`. Un utente e un'ora fissati (`pin`) prendono il posto
   di quelli della richiesta.
5. Il nome: `no_such_call`.
6. La forma di **tutto** l'input, contro i suoi tipi in JSON: un oggetto, nessuna chiave
   sconosciuta, ogni valore obbligatorio presente, ogni valore del suo tipo JSON, interi
   nell'intervallo, valori delle enumerazioni, timestamp ben formati. Ogni errore è
   `invalid_input`.
7. Poi ogni input nell'ordine in cui l'operazione li dichiara: un valore assente prende
   il suo `default`; poi i vincoli del tipo e dell'input (`trim`, `length`, `min`,
   `max`), la forma dell'`Email`, la `Date`, e i record a cui punta (`not_found`), anche
   dentro liste e struct.
8. Il permesso: `forbidden`. Una richiesta con un input sbagliato riceve l'errore
   dell'input anche senza utente.
9. I passi, in ordine.
10. Le chiavi `unique` e le invarianti, alla fine della transazione.
11. Dopo il commit, le reazioni (vedi [Le reazioni](#le-reazioni)).

### `allowed`

L'ora, l'utente e il nome come per una chiamata; poi la forma di ogni input presente;
poi, nell'ordine dell'input, solo gli input che il permesso legge (`not_found` per un
record mancante). Con `allow: anyone` la risposta è `true`; altrimenti, senza utente, è
`false`, e anche un `me.<field>` che chi chiama non ha è `false`. Non cambia niente.

### `seed`

L'ora; l'entità (`no_such_call`); `values` un oggetto, nessun campo sconosciuto, la forma
di ogni campo; lo stato (un testo, uno stato dell'entità); poi, in una transazione, i
campi nel loro ordine con default, vincoli e record (alla riga di ogni campo); le chiavi
`unique` e le invarianti. Nessun utente: un seed non è una chiamata della specifica.

### `schedule`

L'ora, poi il nome (`no_such_call`). L'attività gira come una transazione a quell'ora,
poi le sue reazioni.

### `logic`

Il nome (`no_such_call`); l'input un oggetto; i suoi record sono record interi con il
loro id, controllati come gli input (forma, vincoli), senza cercarli nei dati: i record
del driver non si leggono né si scrivono mai. Poi `requires` (`invalid_input` alla riga
della condizione), la logica, e il suo output: record interi, ognuno un record
dell'input, non modificato.

### `together`

Una lista di richieste `call`, altrimenti `invalid_input`. Ogni chiamata passa per i suoi
controlli.

## Gli errori e la loro riga

Ogni errore che la specifica può dare ha un codice e una riga (`at`), e il backend dà la
stessa coppia dell'interprete. `detail` è testo libero: nessuno lo confronta.

| Errore | `at` |
| --- | --- |
| la riga non è JSON, l'utente non è un utente, il nome non esiste, un `seed` con uno stato che la sua entità non ha | `null` |
| `invalid_input` sulla forma dell'input: non è un oggetto, chiave sconosciuta, valore obbligatorio mancante, tipo JSON sbagliato, intero fuori intervallo, non è un valore dell'enumerazione, timestamp malformato | `null` |
| `invalid_input` su un vincolo di un input (`length`, `min`, `max`), sulla forma dell'`Email` o su una `Date` | la riga dell'input |
| `not_found`: un input punta a un record che non esiste | la riga dell'input |
| `invalid_input` o `not_found` in scrittura: un valore che non sta in un campo | la riga del campo |
| `forbidden` | la riga di `allow` (o del `require` che un'operazione del `crud` ne ricava); per `me.<field>`, la riga dell'espressione |
| un errore dichiarato (`require ... else: room_busy`) | la riga del `require` |
| `invalid_transition` | la riga della transizione |
| `conflict` | la riga della chiave `unique` violata; `null` per l'`email` del `User` predefinito |
| `invalid_input` da un'invariante | la riga dell'invariante |
| `restricted` | la riga del campo con `on_delete: restrict` che ha fermato la cancellazione |
| `invalid_input` da un nodo con un `at` suo | la riga dell'espressione ([sopra](#la-riga-delle-espressioni)) |
| `invalid_output`: un valore restituito o un campo di un evento che non sta nel suo tipo (D51) | la riga del `return`, o del campo nella dichiarazione dell'evento |
| un'integrazione fallita con `on_failure: { error: name }` | la riga dell'integrazione |
| un `requires` di una `logic` | la riga della condizione |
| un campo dichiarato di un `seed` per il `User` predefinito | `null`: i campi di `User` non hanno riga |

Un **errore inatteso** (un'eccezione, un database che se ne va) è `internal`. Il suo
`at` è la riga del passo che girava quando il backend lo sa dire, altrimenti la riga
della dichiarazione dell'operazione. Una `logic` il cui codice fallisce è `internal` alla
riga della `logic`; un risultato che rompe una garanzia è `internal` alla riga della
garanzia. `sic fix` si basa su queste due: un incidente alla riga di una `logic` o di
una delle sue garanzie è il codice della logica ([`autofix.md`](autofix.md)). `sic verify`
non si aspetta nessuna risposta `internal`.

`retry` non ha riga: lo store ha abbandonato la chiamata per un'altra e non si è scritto
niente ([`driver.md`](driver.md#errori)).

## Le reazioni

Le reazioni di una chiamata girano dopo il suo commit, nell'ordine degli eventi, ognuna
nella sua transazione, con il `now` dell'operazione. Un evento emesso da una reazione
avvia le sue reazioni dopo di lei. Una reazione che fallisce, per qualunque motivo, non
cambia la risposta dell'operazione, che è già stata scritta: un errore della specifica è
semplicemente la reazione che non avviene, un errore inatteso è un incidente se il
progetto li tiene. Quando avviarle (prima di rispondere, dopo, su una coda) è una scelta
del progetto; sotto `sic` hanno girato quando la chiamata risponde, così i dati
confrontati dopo ogni richiesta le comprendono.

## Le integrazioni

Sotto `sic` le integrazioni non sono collegate: ogni chiamata fallisce e decide
`on_failure`, come nell'interprete: `absent` dà un valore mancante, `{ error: name }`
chiude la chiamata con quell'errore alla riga dell'integrazione (`{ return: expr }`
l'interprete non lo esegue ancora, [`ir.md`](ir.md#limiti-noti)). In produzione il
collegamento del progetto chiama il servizio vero; una chiamata che fallisce, che dura
più di quanto il progetto aspetta, o il cui risultato non sta nel tipo di output
dell'azione, è un fallimento, e `on_failure` decide allo stesso modo.

## La logica libera

Una `logic` è codice che l'AI scrive nel backend, a partire dai suoi `requires` e dalle
sue `guarantees`. Il runtime controlla il suo input contro i tipi della logica, poi
`requires` (`invalid_input` alla riga della condizione), poi la esegue. Se controllare le
garanzie su ogni risultato in produzione è una scelta del backend; gli esempi lo fanno, e
una garanzia rotta è allora `internal` alla sua riga. `sic verify` controlla la logica da
sola, attraverso la richiesta `logic` del driver, su casi ricavati dalla IR, e ogni
risultato deve rispettare ogni garanzia.

## Le attività pianificate

La specifica dice quando (`cron` nella IR, nel fuso orario del manifest); lo scheduler
del progetto dice come, in `native/`. Il runtime esegue un'attività per nome, a un'ora,
in una transazione, e poi le sue reazioni.

## Chiamate contemporanee

Un backend può eseguire più chiamate insieme, ognuna nella sua transazione. Il risultato
deve essere quello di un qualche ordine delle chiamate una dopo l'altra: risposte e dati.
Una chiamata che lo store abbandona per un'altra risponde `retry` e non scrive niente.
`sic verify` manda gruppi di chiamate con `together` e controlla che un qualche ordine in
serie delle chiamate non riprovate spieghi le risposte e i dati; un backend che le esegue
una alla volta passa.

## Come lo controlla `sic verify`

Ogni punto di questa pagina si esercita attraverso il driver
([`verify.md`](verify.md)): gli esempi della specifica, i casi della logica, la semantica
del linguaggio (un elenco fisso di richieste che `sic` costruisce dalla IR su queste
regole: l'insieme del trim, le lunghezze in code point, il confronto e l'ordine senza
maiuscole, l'ordine dei testi, i timestamp accettati e rifiutati, i bordi di `Integer` e
`Duration`, gli id scritti come float, l'ordine dei controlli), e le sessioni casuali, che
mirano ai bordi della specifica (orari sopra e intorno a un confronto con `now`, somme di
interi ai capi dell'intervallo, testi che coincidono a meno delle maiuscole, record che
condividono una chiave di ordinamento).

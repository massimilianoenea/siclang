# La semantica del linguaggio, per un backend — v0.1 (bozza)

Questa pagina dice esattamente cosa deve fare un backend: cosa significano ogni valore,
ogni errore e ogni controllo. La leggono quelli che scrivono un backend, di norma l'AI.

SicLang non genera codice (D52). Il backend è codice del progetto, in `native/<target>/`,
nel linguaggio e con le librerie che il progetto sceglie ([`native.md`](native.md)). La
parte descritta qui si scrive una volta per progetto ed è di solito un piccolo modulo, che
non sa niente del dominio e legge tutto dalla IR. Negli esempi: `native/typescript/runtime.ts`
(la lista della spesa) e `native/python/siclang_rt.py` (le sale riunioni). SicLang non
fornisce nessun runtime da copiare.

La semantica la definisce l'interprete di riferimento
([`tools/sic_run.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_run.py),
dietro il driver in [`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)).
`sic verify` confronta il backend con lui ([`verify.md`](verify.md)). Se questa pagina e
l'interprete non sono d'accordo, uno dei due ha un bug: si apre una issue.

## La IR come fonte

Il backend legge la specifica dalla IR ([`ir.md`](ir.md)), il JSON che scrive `sic ir`: i
tipi e i vincoli, le entità (campi, stati, transizioni, chiavi `unique`, invarianti), gli
input e gli errori di ogni operazione, e la riga (`at`) di ogni regola.

- Sotto `sic`, `SIC_IR` è il percorso assoluto della IR scritta per quell'esecuzione. Il
  backend la legge, oppure ne tiene una copia sua, che deve essere la IR della specifica
  che si verifica.
- In produzione serve la IR anche al server. Il deploy esegue `sic ir <project>` (scrive
  `<project>/.sic/ir.json`) prima di avviarlo, oppure distribuisce la copia del backend.
  Gli esempi leggono `SIC_IR` e, se manca, `<project>/.sic/ir.json`.
- **Mai scrivere a mano nel backend una riga della specifica.** Ogni `at` si legge dalla
  IR, trovato per significato: il `require` di un'operazione dal suo errore, un campo dal
  suo nome, una transizione dal suo nome. Quando la specifica cambia, le righe si
  spostano e il backend le segue.

## I valori

Un valore arriva dal driver o dal trasporto come JSON ([`driver.md`](driver.md#i-valori-in-json)).
Si controlla in due fasi: prima la forma, poi i vincoli e i record (vedi
[l'ordine dei controlli](#ordine-dei-controlli)).

### Testo

- **`trim`** toglie lo spazio bianco alle due estremità. Per spazio bianco si intende
  quello che toglie lo `str.strip()` di Python: tab, a capo (line feed), tab verticale,
  avanzamento di pagina (form feed), ritorno a capo (carriage return), `U+001C`–`U+001F`,
  spazio, `U+0085`, `U+00A0`, `U+1680`, `U+2000`–`U+200A`, `U+2028`, `U+2029`, `U+202F`,
  `U+205F`, `U+3000`. `U+FEFF` (byte order mark) e `U+200B` (spazio a larghezza zero) non
  sono spazio bianco. Un linguaggio il cui trim è diverso (quello di JavaScript toglie
  `U+FEFF` e tiene `U+001C`–`U+001F` e `U+0085`) non deve usarlo così com'è.
- **`length`** conta i code point, non le unità UTF-16, né i byte, né quello che chi legge
  vede come un carattere: `"😀"` vale 1, una `e` con un accento combinante vale 2. `size()`
  su un testo conta allo stesso modo.
- **Ordine**: per code point, uno alla volta. Un linguaggio che confronta unità UTF-16
  ordina `"😀"` e `"ﬀ"` al contrario.
- **`case: insensitive`** cambia solo i confronti: il testo resta com'è scritto. Due testi
  sono uguali quando è uguale il loro minuscolo. Il minuscolo è la mappatura predefinita di
  Unicode, come la dà lo `str.lower()` di Python, non il case folding: `"ß"` e `"SS"` sono
  diversi, `"É"` ed `"é"` sono uguali, una `"Σ"` finale diventa `"ς"`, `"İ"` diventa due
  code point. L'ordine è quello dei code point del minuscolo.
- Un confronto non distingue le maiuscole quando uno dei due lati non le distingue: un
  campo, un input o un tipo con nome con `case: insensitive`, o un parametro di una regola
  di un tipo così. Vale anche per `startsWith`, `endsWith`, `contains` e le chiavi `unique`.
- Quando un valore entra in un campo o in un input: prima `trim`, poi il controllo della
  lunghezza sul testo già ripulito.

### Email

Un testo con esattamente una `@`, almeno un carattere per lato e nessuno spazio bianco da
nessuna parte. Lo schema è `^[^@\s]+@[^@\s]+$` su tutto il testo, con lo spazio bianco come
sopra: un a capo finale è `invalid_input`. Nient'altro si controlla (né dominio, né
lunghezza). Le email si confrontano badando alle maiuscole, salvo che un tipo dica altro.
L'`email` del `User` predefinito è unica badando alle maiuscole.

### Integer

- Intervallo: da -(2^53 - 1) a 2^53 - 1. In JSON, un numero senza parte decimale (`5.0`
  vale `5`). Fuori intervallo: `invalid_input`.
- L'aritmetica è esatta: l'interprete usa interi di qualunque grandezza. Un valore si
  controlla solo quando si scrive in un campo o in un input, si restituisce o si emette.
  Una somma di due quantità grandi che esce dall'intervallo è `invalid_input` alla riga
  del campo in cui si scrive, e non si scrive niente. Un backend con numeri double deve
  comunque fare queste somme in modo esatto, o sapere che non possono capitare.
- `/` tra interi tronca verso zero (`-7 / 2` vale `-3`). `%` prende il segno del dividendo
  (`-7 % 2` vale `-1`). La divisione per zero è un errore inatteso (`internal`).

### Decimal

Un numero in virgola mobile binary64 (double IEEE 754), finito, come un numero JSON nella
maggior parte dei linguaggi. `5` e `5.0` sono lo stesso `Decimal`. L'aritmetica è quella di
binary64. `Integer` con `Decimal` dà `Decimal`.

- `/` tiene la parte decimale se un lato è `Decimal` (`5 / 2` tra due `Decimal` vale
  `2.5`); solo due `Integer` si dividono come interi. `%` prende il segno del dividendo
  (`-7.5 % 2` vale `-1.5`, la `fmod` del C). La divisione per zero è `internal`.
- Un `Decimal` senza parte decimale va dove va un `Integer`, controllato sul valore (D50),
  da dovunque venga: input, campo o calcolo (`2.5 * 2` in un campo `Integer` vale `5`).
  Con la parte decimale, lì, è `invalid_input`.

### Date

Un giorno vero scritto `AAAA-MM-GG`; `2026-02-30` è `invalid_input`. `date(t)` è il giorno
dell'istante `t` nel fuso orario del manifest (`timezone`, UTC se manca, D38).

### Timestamp e Duration

- **`Timestamp` in JSON**: `AAAA-MM-GGTHH:MM:SSZ`, con da 0 a 3 cifre di frazione (`.1`,
  `.12`, `.123`), in UTC, un istante vero, anni da 1 a 9999. L'ora 24, il minuto 60, il
  secondo 60 e il 30 febbraio sono `invalid_input`.
- Solo questa forma. Tutti questi casi sono `invalid_input`: un offset (`+00:00`), quattro
  cifre di frazione, un punto senza cifre, una `z` o una `t` minuscole, uno spazio al posto
  di `T`, i secondi mancanti, un segno o cinque cifre nell'anno, uno spazio in fondo, cifre
  a larghezza piena o arabo-indiane, qualunque cosa dopo la `Z` (anche un a capo). Un
  parser come `Date.parse` di JavaScript ne accetta diversi.
- In uscita, sempre tre cifre di millisecondi.
- La precisione è il millisecondo. `now` è fisso per tutta la chiamata; se manca, è
  l'orologio, tagliato al millisecondo.
- **`Duration` in JSON**: un numero intero di millisecondi, letto come un `Integer` (`5.0`
  vale `5`), al massimo l'intervallo dall'anno 1 all'anno 9999 (±315537897599999 ms). Fuori:
  `invalid_input`, `at: null`.
- Un intervallo che la specifica calcola ha lo stesso limite. `days(n)`, `hours(n)`,
  `minutes(n)` oltre il limite, e un `+` o un `-` su istanti e durate che finisce fuori
  dagli anni da 1 a 9999, sono `invalid_input` alla riga dell'espressione (vedi
  [la riga delle espressioni](#la-riga-delle-espressioni)).

### Enumerazioni, stati, riferimenti, liste

- Un'enumerazione o uno stato è uno dei suoi valori, come testo.
- Un riferimento è l'id di un record di quell'entità. Il record deve esistere quando il
  valore entra in un input o in un campo (altrimenti `not_found`).
- Gli id sono opachi: interi entro ±(2^53 - 1), oppure testi se la riga `ready` del driver
  dice `"ids": "text"`. Un id intero può arrivare come numero senza parte decimale (`3.0`
  è il record 3), negli input, nei campi e nell'utente della richiesta. Un id della forma
  sbagliata o fuori intervallo è `invalid_input`, non `not_found`.
- `many<...>` toglie le ripetizioni, tenendo la prima.
- Una struct ha esattamente i suoi campi. Una chiave che non ha è `invalid_input`. Un campo
  facoltativo mancante resta mancante.

## Le espressioni

- `==`, `!=` e `in` confrontano valori. Due riferimenti sono uguali se puntano allo stesso
  record, due liste se i loro elementi sono uguali nell'ordine, due valori mancanti sono
  uguali. I testi seguono [Testo](#testo).
- `&&` e `||` valutano il lato destro solo se serve; `? :` solo il suo ramo.
- Leggere un campo di un valore mancante, un `one` che trova più record, o un metodo dei
  testi su un valore mancante sono errori inattesi (`internal`). I controlli del
  compilatore (E0221, E0215) li tengono fuori da una specifica valida.
- **Un'espressione che può fallire si valuta solo quando serve.** In una lettura, il
  `where` si valuta per ogni record, da sinistra a destra. Prendi `item.state == "bought" && item.bought_at < now - days(7)`
  con un `now` nell'anno 1: fallisce solo se qualche record è comprato, e una lettura senza
  record non fallisce. Un backend che calcola un valore così una volta sola, prima della
  lettura (per passarlo a una query del database, per esempio), deve fallire solo quando
  fallirebbe l'interprete: quando qualche record ci arriva.

### La riga delle espressioni

Alcuni nodi delle espressioni hanno un `at` loro, la riga dell'espressione in cui stanno:

- `me.<field>`: `forbidden` se chi chiama non ha un record (D39);
- un valore con campi scritto nell'espressione: `invalid_input` se non sta nel suo tipo
  (D48);
- `days`, `hours`, `minutes`, e `+` o `-` su un `Timestamp` o una `Duration`:
  `invalid_input` fuori intervallo.

Un errore di uno di questi nodi porta l'`at` del nodo. Nel `where` di un'attività
pianificata è la riga di quel `where`.

## Letture e ordine

- `all` con `where` tiene i record per cui la condizione è vera. Senza `order_by` non
  promette nessun ordine: `sic verify` ne confronta la risposta come un insieme.
- `order_by` confronta chiave per chiave. I valori mancanti vanno **in fondo**, crescente o
  `desc`: `desc` rovescia solo l'ordine dei valori presenti (D53). Un database che di
  default fa diversamente (Postgres mette i `NULL` per primi in `DESC`) va istruito
  (`NULLS LAST`).
- A chiavi uguali viene prima il record creato prima.
- Una pagina (`page<E>`) prende i record dopo `input.after` nell'ordine della lettura, al
  massimo `input.limit`. Il record `after` non deve più rispettare il `where`. `next` è
  l'ultimo record restituito se ne seguono altri, altrimenti `null`.

## Scritture e transazioni

- Ogni chiamata (operazione, query, attività pianificata, `seed`) è una transazione.
  Lavora su una copia dei dati, e alla fine o si scrive tutto o non si scrive niente. Una
  transazione che fallisce annulla anche gli eventi che ha emesso.
- Alla fine si controllano chiavi `unique` e invarianti, ma solo quelle i cui `reads` (nella
  IR) comprendono un'entità che la transazione ha scritto. Una query non ne controlla
  nessuna. Ordine: entità per entità come nella IR, prima le chiavi `unique`, poi le
  invarianti.
- In una chiave `unique` due valori mancanti sono uguali, e un testo con `case: insensitive`
  si confronta senza maiuscole. Due record con la stessa chiave: `conflict` alla riga dello
  `unique`. Un record che rompe un'invariante: `invalid_input` alla riga dell'invariante.
- Un valore scritto in un campo (`create`, `update`, il `set` di una transizione) passa per
  il suo tipo e i suoi vincoli. Un errore è `invalid_input` (o `not_found` per un record
  che non esiste) alla riga del campo. Un campo non dato prende il suo `default`.
- `update` e `apply` su una lettura lavorano su ogni record che la lettura trova, letto una
  volta prima della prima modifica. In un update del `crud` cambiano il record solo gli
  input che arrivano.
- `apply` da uno stato da cui la transizione non parte: `invalid_transition` alla riga
  della transizione.
- `delete` segue `on_delete` per ogni campo che punta al record: `cascade` cancella,
  `clear` svuota, `restrict` è `restricted` alla riga di quel campo. Il record esce anche
  da ogni lista `many<...>`.
- Id: l'interprete numera tutti i record con un solo contatore, che una transazione fallita
  restituisce. Un backend numera come vuole (D34): unici per entità, stabili, casuali per
  un'entità `unlinkable` (D40).

## Ordine dei controlli

Quando una richiesta è sbagliata in più modi, l'errore è il primo in quest'ordine. Il
backend deve rispettarlo: `sic verify` confronta il codice e la riga.

### Una chiamata

```mermaid
flowchart TB
    A["1. la riga è un oggetto JSON"] --> B["2. il tipo di richiesta"]
    B --> C["3. l'ora"]
    C --> D["4. l'utente"]
    D --> E["5. il nome"]
    E --> F["6. la forma di tutto l'input"]
    F --> G["7. ogni input in ordine:<br/>default, vincoli, record"]
    G --> H["8. il permesso"]
    H --> I["9. i passi"]
    I --> J["10. chiavi unique e invarianti"]
    J --> K["11. dopo il commit: le reazioni"]
```

1. La riga è un oggetto JSON (`NaN` e `Infinity` non sono JSON), altrimenti
   `invalid_input`. Una richiesta finisce solo a un a capo (`"\n"`); `U+2028` e `U+2029`
   possono arrivare così come sono dentro una stringa e non la chiudono
   ([`driver.md`](driver.md#il-protocollo)).
2. Il tipo di richiesta: una chiave che il contratto non ha, o un nome che non è un testo,
   è `no_such_call`.
3. L'ora (`now`): `invalid_input`.
4. L'utente: `null`, l'id di un `User` che esiste (anche `3.0`), o `{"email": e}` con
   l'email di un `User` (confrontata badando alle maiuscole). Tutto il resto, compreso un
   id che non esiste, è `unauthenticated`. Un utente e un'ora fissati (`pin`) prendono il
   posto di quelli della richiesta.
5. Il nome: `no_such_call`.
6. La forma di **tutto** l'input contro i suoi tipi JSON: un oggetto, nessuna chiave
   sconosciuta, ogni valore obbligatorio presente, ogni valore del suo tipo JSON, interi
   nell'intervallo, valori delle enumerazioni, timestamp ben formati. Ogni errore è
   `invalid_input`.
7. Ogni input, nell'ordine in cui l'operazione li dichiara: un valore assente prende il suo
   `default`; poi i vincoli del tipo e dell'input (`trim`, `length`, `min`, `max`), la
   forma dell'`Email`, la `Date`, e i record a cui punta (`not_found`), anche dentro liste e
   struct.
8. Il permesso: `forbidden`. Un input sbagliato è segnalato come errore dell'input anche
   senza utente.
9. I passi, in ordine.
10. Le chiavi `unique` e le invarianti, alla fine della transazione.
11. Dopo il commit, le reazioni (vedi [Le reazioni](#le-reazioni)).

### `allowed`

Ora, utente e nome come per una chiamata. Poi la forma di ogni input presente. Poi, nell'ordine
dell'input, solo gli input che il permesso legge (`not_found` per un record mancante). Con
`allow: anyone` la risposta è `true`. Altrimenti, senza utente, è `false`; lo è anche un
`me.<field>` che chi chiama non ha. Non cambia niente.

### `seed`

L'ora; l'entità (`no_such_call`); `values` un oggetto, senza campi sconosciuti e con la
forma di ogni campo; lo stato (un testo, uno stato dell'entità). Poi, in una transazione: i
campi in ordine, con default, vincoli e record (alla riga di ogni campo); poi le chiavi
`unique` e le invarianti. Nessun utente: un seed non è una chiamata della specifica.

### `schedule`

L'ora, poi il nome (`no_such_call`). L'attività gira come una transazione a quell'ora, poi
le sue reazioni.

### `logic`

Il nome (`no_such_call`); l'input un oggetto. I suoi record sono record interi con il loro
`id`, controllati come gli input (forma, vincoli) senza cercarli nei dati: i record del
driver non si leggono né si scrivono mai. Poi `requires` (`invalid_input` alla riga della
condizione), la logica, e il suo output: record interi, ognuno un record dell'input, non
modificato.

### `together`

Una lista di richieste `call`, altrimenti `invalid_input`. Ogni chiamata passa per i suoi
controlli.

## Gli errori e la loro riga

Ogni errore che la specifica può dare ha un codice e una riga (`at`). Il backend dà la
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

Un **errore inatteso** (un'eccezione, un database che se ne va) è `internal`. Il suo `at` è
la riga del passo che girava, se il backend lo sa dire, altrimenti la riga della
dichiarazione dell'operazione.

- Una `logic` il cui codice fallisce è `internal` alla riga della `logic`.
- Un risultato che rompe una garanzia è `internal` alla riga della garanzia.
- `sic fix` si basa su queste due: un incidente alla riga di una `logic` o di una delle sue
  garanzie è il codice della logica ([`autofix.md`](autofix.md)).
- `sic verify` non si aspetta nessuna risposta `internal`.

`retry` non ha riga: lo store ha abbandonato la chiamata per un'altra e non si è scritto
niente ([`driver.md`](driver.md#errori)).

## Le reazioni

Le reazioni di una chiamata girano dopo il suo commit, nell'ordine degli eventi, ognuna
nella sua transazione, con il `now` dell'operazione. Un evento emesso da una reazione fa
partire le sue reazioni dopo di lei.

Una reazione che fallisce, per qualunque motivo, non cambia la risposta dell'operazione,
che è già scritta. Un errore della specifica è solo la reazione che non avviene. Un errore
inatteso è un incidente, se il progetto li tiene.

Quando farle partire (prima di rispondere, dopo, su una coda) lo sceglie il progetto. Sotto
`sic` hanno già girato quando la chiamata risponde, così i dati confrontati dopo ogni
richiesta le comprendono.

## Le integrazioni

Sotto `sic` le integrazioni non sono collegate: ogni chiamata fallisce e decide
`on_failure`, come nell'interprete.

- `absent` dà un valore mancante.
- `{ error: name }` chiude la chiamata con quell'errore alla riga dell'integrazione.
- `{ return: expr }` l'interprete non lo esegue ancora ([`ir.md`](ir.md#limiti-noti)).

In produzione il collegamento del progetto chiama il servizio vero. Una chiamata che
fallisce, che dura più di quanto il progetto aspetta, o il cui risultato non sta nel tipo
di output dell'azione è un fallimento, e `on_failure` decide allo stesso modo.

## La logica libera

Una `logic` è codice che l'AI scrive nel backend, a partire dai suoi `requires` e dalle sue
`guarantees`. Il runtime controlla l'input contro i tipi della logica, poi `requires`
(`invalid_input` alla riga della condizione), poi la esegue.

Controllare le garanzie su ogni risultato in produzione lo sceglie il backend. Gli esempi lo
fanno: una garanzia rotta è allora `internal` alla sua riga. `sic verify` controlla la logica
da sola, con la richiesta `logic` del driver, su casi ricavati dalla IR. Ogni risultato deve
rispettare ogni garanzia.

## Le attività pianificate

La specifica dice quando (`cron` nella IR, nel fuso orario del manifest). Lo scheduler del
progetto dice come, in `native/`. Il runtime esegue un'attività per nome, a un'ora, in una
transazione, poi le sue reazioni.

## Chiamate contemporanee

Un backend può eseguire più chiamate insieme, ognuna nella sua transazione. Il risultato,
risposte e dati, deve essere quello di un qualche ordine delle chiamate, una dopo l'altra.
Una chiamata che lo store abbandona per un'altra risponde `retry` e non scrive niente.
`sic verify` manda gruppi di chiamate con `together` e controlla che un qualche ordine in
serie delle chiamate non riprovate spieghi risposte e dati. Un backend che le esegue una
alla volta passa.

## Come lo controlla `sic verify`

Tutto quello che sta in questa pagina si esercita attraverso il driver
([`verify.md`](verify.md)):

- gli esempi della specifica;
- i casi della logica;
- la semantica del linguaggio: un elenco fisso di richieste costruite dalla IR su queste
  regole (l'insieme del trim, le lunghezze, il confronto e l'ordine senza maiuscole, l'ordine
  dei testi, i timestamp accettati e rifiutati, i bordi di `Integer` e `Duration`, gli id
  scritti come float, l'ordine dei controlli);
- sessioni casuali mirate ai bordi della specifica: orari sul bordo di un confronto con
  `now` e intorno, somme di interi agli estremi dell'intervallo, testi che collidono per le
  maiuscole, record che hanno la stessa chiave di ordinamento.

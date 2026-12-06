# Il driver — sic-driver@0.1 (bozza)

Il backend di un progetto è codice del progetto (D52): lo scrive l'AI in `native/<target>/`,
nel linguaggio e con le librerie che il progetto sceglie ([`native.md`](native.md)).
`sic` non legge mai quel codice. Controlla il backend attraverso un **driver**: un
programma del progetto che legge una richiesta JSON per riga su stdin e risponde con una
riga JSON per richiesta. Attraverso il driver `sic verify` ([`verify.md`](verify.md)), il
gate delle schermate ([`screens.md`](screens.md)) e `sic fix` ([`autofix.md`](autofix.md))
mandano al backend le stesse richieste dell'interprete di riferimento e confrontano le
risposte e i dati. L'interprete sta dietro lo stesso contratto
([`tools/sic_reference.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_reference.py)),
e le regole del contratto stanno in un solo posto,
[`targets/driver/contract.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/driver/contract.py),
e vengono tutte dalla IR.

## Il backend in `project.yaml`

Il manifest dice come si costruisce il backend e come si avviano i suoi driver:

```yaml
backend:
  build: npm ci --prefix native/typescript --no-audit --no-fund   # optional
  drivers:
    memory: node native/typescript/driver.ts
    sqlite: node native/typescript/driver.ts --store sqlite
```

| Chiave | Cosa |
| --- | --- |
| `build` | facoltativa: un comando eseguito una volta prima che partano i driver (installare, compilare) |
| `drivers` | uno o più driver, per nome: di solito uno per ogni store che il progetto ha scelto. `sic verify` li controlla tutti; il gate delle schermate e `sic fix` usano il primo, o quello che nomina `--driver` |

Un comando è una stringa, divisa in parole come le divide una shell POSIX (virgolette e
backslash, niente pipe, variabili o glob: niente passa per una shell), oppure la lista
delle sue parole. Ogni comando gira nella cartella del progetto, con l'ambiente di `sic`
più:

| Variabile | Cosa |
| --- | --- |
| `SIC_IR` | il percorso assoluto della IR, in JSON, che `sic` ha scritto per questa esecuzione (`<project>/.sic/ir.json`): il backend ne legge le righe (`at`) e il resto della specifica, oppure ne tiene una copia sua ([`runtime.md`](runtime.md#la-ir-come-fonte)) |
| `SIC_DRIVER` | `1`, per i driver: le richieste vengono da `sic`, non da persone (gli esempi, per esempio, non tengono incidenti in questo caso) |
| `SIC_DRIVER_OUT` | per i driver: il descrittore di file su cui rispondere (vedi sotto) |

Quale linguaggio, quale runtime e quali librerie i comandi avviano è una scelta del
progetto: `sic` si limita a eseguirli. Gli esempi: la lista della spesa in TypeScript su
Node, le sale riunioni in Python con la libreria standard, senza build.

## Il protocollo

Un driver avvia il backend su uno store nuovo e vuoto del suo tipo (in memoria, un file
suo, uno schema suo in un database) e scrive come prima riga:

```json
{"ready": "sic-driver@0.1", "target": "shopping-list/typescript"}
```

`target` è testo libero, che `sic` mostra; `"ids": "text"` dice che i suoi id sono testi
(sotto). Poi risponde a ogni richiesta con una riga, in ordine, e finisce con la fine di
stdin. Una richiesta è una riga chiusa da un line feed, `"\n"`, e solo da quello: `sic`
scrive i caratteri non ASCII così come sono, quindi `U+2028` e `U+2029` possono arrivare
dentro una stringa, e un lettore che chiude la riga anche su di loro (lo fa `readline` di
Node, come `str.splitlines()` di Python) taglia la richiesta in due. Le integrazioni non sono collegate: ogni chiamata fallisce e decide `on_failure`,
come nell'interprete.

Le risposte vanno su stdout, oppure, se `SIC_DRIVER_OUT` nomina un descrittore di file,
lì: `sic` ne apre sempre uno (su macOS e Linux), così stdout resta del codice del
progetto che gira nello stesso processo, e un logger che scrive su stdout non rompe il
protocollo. Quello che il backend scrive su stdout e stderr `sic` lo mostra quando un
driver si ferma.

| Richiesta | Risposta |
| --- | --- |
| `{"call": Name, "input": v, "user": u, "now": t}` | l'output dell'operazione o della query, o `null` |
| `{"allowed": Name, "input": v, "user": u, "now": t}` | `true` o `false`: il permesso da solo, senza i passi |
| `{"seed": Entity, "values": {...}, "state": s, "now": t}` | l'id di un record scritto direttamente, come `given` negli esempi |
| `{"dump": null}` | tutti i record, per entità: `{Entity: [record, ...]}`, ogni record con il suo `id` |
| `{"schedule": Name, "now": t}` | `null`: l'attività eseguita adesso |
| `{"logic": Name, "input": v}` | l'output del blocco `logic` eseguito da solo, come lo esegue l'interprete per un esempio il cui `when` lo chiama |
| `{"together": [call, ...]}` | le risposte delle chiamate, nell'ordine delle richieste, con le chiamate eseguite insieme |
| `{"pin": {"user": u, "now": t}}`, `{"pin": null}` | da qui in poi ogni chiamata gira come quell'utente a quell'ora, chiunque la faccia (anche il trasporto del progetto); `null` toglie il fermo |
| `{"serve": {"port": n}}` | l'indirizzo su cui ascolta il trasporto del progetto, avviato sullo stesso backend |
| `{"session": {"user": record}}` | quello che serve al browser per essere quell'utente per il login del progetto ([`native.md`](native.md#gli-agganci-serve-e-session)); `no_such_call` se il progetto non l'ha |

Ogni risposta è `{"ok": valore}` oppure `{"error": codice, "detail": testo, "at": riga
o null}`.

`user` è nessuno (`null`), l'id di un `User` che esiste, oppure `{"email": e}`: il `User`
con quella email, come direbbe il login del progetto. `now` è l'orologio, se manca, o un
istante.

`allowed` valuta `permission` nella IR: l'`allow` dell'operazione e, per un'operazione
del `crud`, la regola sul record (`allow: is_member(record.household)` diventa
`is_member(input.record.household)`). Servono solo gli input che il permesso legge:
quelli si controllano come li controlla l'operazione (un record deve esistere, altrimenti
`not_found`); gli altri possono mancare, e se ci sono si controllano solo contro il loro
tipo. Un permesso che lascia passare non dice che l'operazione riuscirà: le sue altre
regole (`require`, le transizioni) un'interfaccia le legge dai dati.

`logic` esegue un blocco `logic` senza i dati: i record che prende arrivano interi
nell'input (i tipi di input della logica, con un record, `id` compreso, al posto di un
riferimento), e anche i record del suo output sono interi, ognuno un record dell'input,
invariato. Non legge e non scrive nessun record del driver. `sic verify` controlla le
garanzie della logica sulle sue risposte.

`together` esegue richieste `call` insieme, ognuna nella sua transazione. Una chiamata
può rispondere `retry` se lo store l'ha abbandonata per un'altra (non ha scritto niente).
Le risposte e i dati devono essere quelli di un qualche ordine delle chiamate non
riprovate, una dopo l'altra: un backend che le esegue una alla volta passa.

`pin`, `serve` e `session` servono al gate delle schermate ([`screens.md`](screens.md)):
il driver avvia il trasporto del progetto, scrive i record dell'esempio e fissa l'attore
e l'ora dell'esempio, così le schermate girano sul server vero del progetto qualunque
cosa dica il suo login. Un backend senza trasporto risponde `no_such_call` a `serve`, e
il gate delle schermate lo dice.

## I valori in JSON

| Tipo nella specifica | In JSON |
| --- | --- |
| `Text`, `Email`, alias di testo | stringa, così come è scritta (`case: insensitive` cambia solo i confronti) |
| `Integer` | numero senza parte decimale, entro ±(2^53 - 1) (`5.0` vale `5`) |
| `Decimal` | numero finito |
| `Boolean` | `true` o `false` |
| `Date` | `"2026-12-05"`: un giorno vero scritto `AAAA-MM-GG` |
| `Timestamp` | `"2026-12-03T10:00:00.000Z"`: in ingresso con da 0 a 3 cifre di frazione e `Z`, nient'altro (nessun offset), in uscita sempre con i millisecondi |
| `Duration` | millisecondi, un numero senza parte decimale entro ±(2^53 - 1), come un `Integer` |
| stati ed enum | stringa, uno dei valori |
| riferimento a un record | il suo id, intero, con `3.0` che vale `3` (o testo: sotto) |
| `list<...>`, `many<...>` | array |
| struct | oggetto con esattamente i suoi campi |
| `page<E>` (in uscita) | `{"items": [record], "next": id o null}` |

Un valore `null` o assente è assente: vale il default dell'input, un valore facoltativo
è `null`, uno obbligatorio è un errore. Una chiave che l'input non ha è un errore. Cosa
accetta ogni tipo, esattamente, sta in [`runtime.md`](runtime.md#i-valori): lo spazio
bianco che toglie `trim` (lo `str.strip()` di Python), le lunghezze in code point, i
testi senza maiuscole confrontati sul loro minuscolo, i testi ordinati per code point.
Alcune forme in JSON sono ancora più larghe del dovuto nell'interprete (cifre non ASCII e
un line feed finale in un timestamp o in un'email, una `Duration` più lunga degli anni da
1 a 9999): [#51](https://github.com/massimilianoenea/siclang/issues/51).

**In uscita i record sono interi.** Se l'output è un record, o una lista di record, la
risposta è `{"id", <campi>, "state"}` invece del solo id. I record sono letti dentro la
transazione dell'operazione, prima delle reazioni, e i riferimenti che contengono restano
id.

**Le query a pagine** ([`syntax.md`](syntax.md#query-a-pagine)) prendono anche `after`,
l'id dell'ultimo record della pagina prima, e `limit`. Per la pagina dopo si rimanda la
stessa chiamata con `"after": next`; quando `next` è `null` le pagine sono finite.

## Errori

I codici sono quelli della IR (ogni operazione elenca i suoi in `errors`: quelli che la
specifica dichiara, come `already_member`, e quelli del linguaggio, `forbidden`,
`not_found`, `conflict`, `invalid_transition`, `restricted`, `invalid_output`,
`internal`), più tre del driver: `invalid_input` quando un valore non è del suo tipo,
`unauthenticated` per un utente che non è un `User`, `no_such_call` per un nome o una
richiesta che il backend non ha. In più `retry`: quando lo store abbandona una chiamata
per un'altra che toccava gli stessi dati (un conflitto di serializzazione, un deadlock)
la chiamata non ha scritto niente, e se e quando eseguirla di nuovo lo decide il
chiamante: il trasporto del progetto, con la politica che sceglie.

Quale errore viene prima quando una richiesta è sbagliata in più modi, e quale riga
(`at`) porta ogni errore, è semantica del linguaggio: [`runtime.md`](runtime.md#ordine-dei-controlli).
In breve: l'ora, l'utente, il nome, la forma di tutto l'input (`at: null`), poi i
vincoli e i record di ogni input in ordine (la riga dell'input), poi il permesso
(`allow`).
`detail` è testo libero: `sic` confronta il codice e `at`.

Un errore dichiarato dalla specifica parla di alcuni input: `bad_interval` di
`starts_at` ed `ends_at`. La IR li elenca per ogni operazione in `error_fields`, così
un'interfaccia mostra il messaggio accanto ai campi giusti.

I codici di stato HTTP, i messaggi per le persone e quanto dell'errore far vedere fuori
sono scelte del trasporto del progetto.

## Il trasporto del progetto

Il progetto scrive in `native/` il suo trasporto e il suo avvio, con le librerie che
sceglie. Se vuole che il gate delle schermate giri sul suo server, il suo driver risponde
anche a `serve`: avvia il trasporto sullo stesso backend, su quella porta, e restituisce
l'indirizzo.

I due esempi hanno scelto HTTP, con le stesse rotte:

| | La lista della spesa (TypeScript) | Le sale riunioni (Python) |
| --- | --- | --- |
| Trasporto | `serve.ts`, con Hono | `serve.py`, con `http.server` |
| Avvio | `main.ts` (`npm start`) | `server.py` (`python3 native/python/server.py`) |
| Login | `authenticate.ts`, con jose (OIDC) | `authenticate.py`, un token HS256 controllato con `hmac` |
| Store | memoria, SQLite con `node:sqlite` | memoria, SQLite con `sqlite3` |

Le rotte sono `POST /operations/<Nome>`, `POST /queries/<Nome>` e `POST
/allowed/<Nome>`, con l'input nel corpo; gli errori sono `{"error", "detail"}` con uno
stato per codice. L'interfaccia è tipata da `ui/openapi.json`, che descrive queste rotte
ed è un file del progetto come loro.

## Come lo usa `sic`

`sic verify` avvia ogni driver che il manifest dichiara, manda a lui e all'interprete le
stesse richieste, e confronta ogni risposta (con la riga di ogni errore) e, dopo ogni
richiesta, tutti i dati (`dump`) ([`verify.md`](verify.md)). Il gate delle schermate e
`sic fix` fanno lo stesso su un driver.

`sic` avvia ogni driver con `SIC_DRIVER=1`. Un driver che non risponde entro
`SIC_DRIVER_TIMEOUT` secondi (120 se non è dato) viene fermato e la richiesta conta come
fallita: un backend bloccato è un errore, non un'attesa senza fine. Quando `sic` ferma
un driver, ferma anche i processi che il driver ha avviato.

Gli id sono opachi: unici per entità, stabili. Il contratto non promette che siano
consecutivi, né che vengano da un solo contatore, né che coincidano con quelli
dell'interprete: `sic` confronta a meno di una corrispondenza uno a uno tra i due. Sono
interi, oppure testo (UUID, chiavi di testo) se la riga `ready` lo dice con
`"ids": "text"`. Un id intero può arrivare scritto come un float senza parte decimale
(`3.0`), in un input, in un campo o nello `user` della richiesta: è lo stesso id. Un id
della forma giusta che il driver non ha dato è un record che non
esiste (`not_found`); un riferimento dell'altra forma è `invalid_input`.
`tests/check_backend.py` controlla `sic verify` con un driver i cui id sono testi.

## In produzione

Il driver è per `sic`, mai il server del progetto: in produzione parte il programma del
progetto (negli esempi `main.ts`, `server.py`). Quel programma ha bisogno della IR come i
driver, per leggere le righe e le regole della specifica: il deploy esegue
`sic ir <project>`, che scrive `<project>/.sic/ir.json`, prima di avviarlo, oppure il
backend porta con sé la sua copia della IR della specifica su cui è stato verificato.

## Fuori da SicLang

Il trasporto (HTTP, WebSocket, gRPC…), i codici di stato, il documento OpenAPI, il login
e le sessioni (OIDC, Better Auth, Auth.js…), CORS, i limiti sul corpo, lo scheduler, la
telemetria, gli store e il deploy non fanno parte di SicLang: le librerie affermate li
fanno già, e l'AI li collega nel progetto quando servono. SicLang chiede solo il driver;
le regole d'ingresso («entrano solo le email @azienda.it») vanno nella specifica, dove
gli esempi le provano.

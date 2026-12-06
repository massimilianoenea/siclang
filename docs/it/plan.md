# Piano di sviluppo di SicLang

*Questo file dà la visione d'insieme e le regole, e cambia solo quando cambia il piano. Le
attività, il loro stato e le cose da ricordare vivono solo su GitHub.*

## Dove si segue
- **Bacheca:** https://github.com/users/massimilianoenea/projects/3
- **Traguardi:** https://github.com/massimilianoenea/siclang/milestones
- **Decisioni prese:** [`decisions.md`](decisions.md) (D1, D2, …).

## La visione
Un'applicazione è descritta da una specifica leggibile, scritta dall'AI e riletta da uno
sviluppatore. Il codice nei linguaggi reali si genera e resta in secondo piano, come il
bytecode. SicLang vuole stare tra il vibe coding, veloce ma senza garanzie, e lo sviluppo
tradizionale, affidabile ma legato a quello che il team sa fare in un certo linguaggio.

Tre promesse:
- **La specifica è la documentazione.** Chi la legge capisce cosa fa l'applicazione senza
  aprire il codice generato.
- **Lo stack si sceglie per il progetto.** Angular o Next, Node o Rust si decidono in base
  alle esigenze, non alle competenze del team.
- **Il generato si comporta sempre allo stesso modo.** Stessa specifica, stesso codice,
  verificato prima di essere accettato.

Il determinismo non viene dal modello ma da quello che gli sta intorno: generatori a
template per tutto ciò che è meccanico, un gate che accetta solo codice verificato, un
lockfile che riusa il codice già accettato. Chi usa SicLang parla all'AI; l'AI scrive la
specifica, le schermate e il codice del progetto; `sic` controlla.

## La regola che viene prima di tutto
SicLang è un linguaggio, mai una libreria né un framework: dice *cosa* fa un'applicazione,
prova che quello che è stato costruito lo fa, e lascia totale libertà su *come*. Contiene
solo quattro cose: il linguaggio, i controlli, la traduzione meccanica e i contratti.
Tutto il resto (trasporto, login, scheduler, telemetria, temi, componenti) è codice del
progetto in `native/` e `ui/`. La regola, con i quattro controlli da fare prima di ogni
modifica, è in [`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md) (D30). Vale anche per le issue: un'attività che
non passa i controlli non si fa, si propone l'aggancio.

## Come funziona
- **Ogni cosa da fare è una issue** nella bacheca, in inglese, con "Why" e "Done when".
  Anche le cose piccole e le idee: nei documenti non si scrivono promemoria, solo il
  rimando alla issue.
- **Stati della bacheca:**
  - **Ideas:** non ancora decise, senza traguardo (etichetta "later").
  - **Todo:** decise, in un traguardo.
  - **In Progress:** ci si sta lavorando.
  - **Waiting on owner:** ferma finché il proprietario non fa o decide qualcosa (un
    account, una scelta).
  - **Done:** chiusa.
- **Priority** (High, Medium, Low) dice l'ordine dentro un traguardo; **Size** (Small,
  Medium, Large) quanto lavoro serve.
- **Etichette:** l'area (language, toolchain, pack, gate, examples, documentation), più
  "decision", "bug" e "later".
- **Traguardi in ordine.** Si lavora su un traguardo alla volta; un'attività entra in un
  traguardo solo se senza di essa il traguardo fallisce. Il resto resta tra le Ideas.
- **Niente date.** Il piano dice l'ordine, non il quando.
- **Decisioni:** si apre una issue con l'etichetta "decision" e le opzioni; si discute
  prima di scrivere codice; la scelta finisce in `decisions.md` come nuova voce Dn, che
  cita la issue.
- **Commit:** quelli che completano un'attività la chiudono con `Closes #N`; quelli
  parziali la citano con `Refs #N`.

## Le fasi concluse
Ogni fase aveva un criterio di uscita. Sono tutte concluse tra il 2 e il 5 dicembre 2026.

0. **Concetti del linguaggio.** *Criterio:* la sintassi descrive tutti i concetti e il
   progetto di prova li usa tutti. Chiusa con la sintassi v0.1 in YAML vincolato e CEL
   ([`syntax.md`](syntax.md)), lo schema JSON e i controlli di forma, nomi e tipi: la lista
   della spesa passa con zero errori e 24 errori voluti vengono tutti segnalati.
1. **Compilatore e primi due target.** *Criterio:* stessa specifica, stesso codice, in due
   linguaggi. Chiusa con la IR ([`ir.md`](ir.md)), l'interprete di riferimento, i target
   TypeScript e Rust ([`targets.md`](targets.md)), il lockfile della logica libera e le
   letture su Postgres: due build danno gli stessi byte e gli esempi passano ovunque.
2. **Gate di verifica.** *Criterio:* i due target superano gli stessi test, su due progetti.
   Chiusa con `sic verify` ([`verify.md`](verify.md)): esempi, sessioni casuali
   differenziali e basate sulle proprietà, riduzione a un esempio; le sale riunioni come
   secondo progetto; 18 alterazioni su 20 notate.
3. **Osservabilità.** *Criterio:* un errore risale alla regola che l'ha prodotto. Chiusa
   con la riga della regola in ogni errore, la source map e `sic explain`
   ([`observability.md`](observability.md)).
4. **Auto-fix.** *Criterio:* un bug di generazione si corregge da solo, il resto arriva a
   una persona con la riproduzione. Chiusa con le garanzie a runtime, gli incidenti e
   `sic fix` ([`autofix.md`](autofix.md)), con le regole di autonomia di D21.
5. **Interfaccia.** *Criterio:* una richiesta in linguaggio naturale cambia solo
   l'interfaccia, passa i controlli e non tocca la specifica. Chiusa con l'interfaccia come
   codice del progetto e il contratto leggero `ui@0.1` ([`screens.md`](screens.md)), dopo
   aver costruito e tolto un catalogo di componenti e un formato di schermate (D24).
6. **Aggiornamenti.** *Criterio:* una major raggiunta rigenerando. Chiusa con le versioni
   affiancate dei pack e `sic upgrade` a TypeScript 7 ([`upgrade.md`](upgrade.md)).
7. **Distribuzione.** *Criterio:* un progetto nuovo si costruisce su una macchina pulita
   con solo `sic` installato. Chiusa con `sic` e i pack come pacchetti Python installati da
   uv, senza un registro nostro ([`distribution.md`](distribution.md)).

**Dopo le fasi** (traguardo chiuso): il codice del progetto in `native/`
([`native.md`](native.md)), le migrazioni ([`migrations.md`](migrations.md)), le attività
pianificate con lo scheduler del progetto, l'audit della regola vincolante e le sue
correzioni, e infine il servizio e il driver `sic-driver@0.1` al posto di server e
telemetria ([`driver.md`](driver.md)): `sic` non chiama più un modello (D32, D33).

**Robustezza e regola vincolante** (concluso il 6 dicembre 2026): dalla revisione dei
vincoli che i pack e la toolchain mettevano ai progetti, il servizio regge chiamate
concorrenti con transazioni serializzabili e un codice `retry` per i conflitti, gli store
prendono le connessioni dal progetto, le reazioni non cambiano la risposta e partono
quando il progetto decide, gli incidenti leggono solo i record della richiesta, i vincoli
e le letture non scorrono tabelle intere, il gate e `sic verify` non conoscono solo i due
pack ufficiali, la toolchain non dà traceback. Lo stesso giorno la sintassi v0.1 è stata
riletta con il proprietario (D43–D48).

## I traguardi aperti
1. **Pubblicazione.** La documentazione in italiano e in inglese, con il suo sito, e il
   repository pubblico (D49, [#31](https://github.com/massimilianoenea/siclang/issues/31)); `sic` e i pack su PyPI con trusted publishing e
   le attestazioni Sigstore verificate ([#3](https://github.com/massimilianoenea/siclang/issues/3)). *Fatto quando* `uv tool install
   siclang` funziona da una macchina pulita.
2. **Terzo progetto.** Un progetto da zero, scritto dall'AI con il flusso di oggi, è già
   stato costruito due volte, su TypeScript e su Rust, e quello che gli è mancato è stato
   corretto. *Fatto quando* lo stesso esperimento, ripetuto dopo le correzioni, passa
   `sic verify` e il gate delle schermate ([#27](https://github.com/massimilianoenea/siclang/issues/27)), e si sa quanta parte di
   un'applicazione è codice del progetto ([#2](https://github.com/massimilianoenea/siclang/issues/2)).

I limiti noti del linguaggio e della toolchain (le sezioni "Limiti" dei file in `docs/`)
sono issue tra le Ideas: il terzo progetto dirà quali servono davvero.

## Rischi
| Rischio | Come si tiene sotto controllo |
| --- | --- |
| Costruire tutta la suite insieme e non arrivare a niente che funzioni | Fasi con criterio di uscita, un traguardo alla volta |
| Il modello non è deterministico | Template per tutto ciò che è meccanico, lockfile per il resto, gate su ogni frammento |
| Il gate vale quanto i suoi test | Test differenziali e basati sulle proprietà; ogni incidente diventa un esempio della specifica |
| Un auto-fix passa i test ma cambia un comportamento atteso | Autonomia solo per i bug di generazione riprodotti; la specifica la cambia solo una persona; ritorno automatico (D21) |
| Ogni target pack costa manutenzione | Un solo contratto, il driver, tra pack e controlli; pochi target, fatti bene |
| Il codice del progetto cresce e la specifica smette di essere l'unica fonte | Misurare quanta parte è codice del progetto ([#2](https://github.com/massimilianoenea/siclang/issues/2)) |
| SicLang diventa un framework | La regola vincolante e i suoi quattro controlli (D30) |
| In produzione serve ancora conoscere il linguaggio generato | La riga della specifica in ogni errore, la source map e `sic explain` |

## Precedenti
Citati a memoria dalla vecchia roadmap; contano per le lezioni, non per i dettagli.

- **COBOL e linguaggi 4GL:** cercare la leggibilità per i non tecnici porta a linguaggi
  verbosi (per questo il lettore è uno sviluppatore, D1).
- **UML eseguibile e MDA:** generare dal modello funziona per la struttura e si rompe
  sulla logica (per questo la logica libera passa da garanzie e gate).
- **JHipster (JDL) e Wasp:** ottimi sul CRUD, ma la logica su misura finisce scritta a mano
  nel generato; Wasp ha insegnato il costo di una grammatica tutta nuova (D3).
- **OpenAPI, TypeSpec, Smithy, Protobuf:** più linguaggi funzionano bene quando il dominio
  è ristretto.
- **Gherkin e BDD:** gli esempi leggibili possono essere il contratto eseguibile.
- **Haxe:** un linguaggio che compila in molti target esiste, ma resta codice.
- **GitHub Spec Kit, Kiro, Tessl:** lo sviluppo guidato dalla specifica con i modelli è la
  direzione del settore.

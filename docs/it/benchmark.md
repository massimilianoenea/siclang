# Benchmark: un agente con SicLang e senza

Cosa consegna un agente quando costruisce un'applicazione con SicLang, e quanto costa
rispetto a scrivere il codice direttamente? Questa pagina risponde con numeri misurati. Il
benchmark è uno strumento di questo repository (`tools/bench/`), non di `sic`: `sic` non
chiama mai un modello.

## In breve

Con SicLang un agente consegna la stessa applicazione funzionante e, insieme, quello che il
codice scritto direttamente non lascia mai: le regole dell'applicazione scritte una volta,
separate dal codice, e un gate che prova a ogni modifica che il codice le segue ancora
tutte.

| | Scrivere il codice direttamente | Con SicLang |
| --- | --- | --- |
| L'applicazione passa tutti i test di accettazione | sì | sì |
| Le regole sono scritte, separate dal codice | no | sì |
| La documentazione è sempre allineata al codice | no: è un testo a parte che invecchia | sì: la specifica è la documentazione, e il codice viene provato su di essa |
| Test che il progetto conserva | nessuno | gli esempi della specifica e sessioni casuali confrontate con il suo interprete di riferimento |
| Regole sbagliate catturate dai controlli | nessuna: non resta niente da eseguire | il 100% |
| Ogni modifica controllata su tutte le regole fin lì | no | sì, in automatico |
| Il backend si può riscrivere in un altro linguaggio e controllare con le stesse regole | no | sì |
| Un errore in produzione porta alla sua regola | no | sì, alla riga della specifica |
| Costo del lavoro dell'agente | 100% | circa il 230% oggi, in calo |

**Il costo, onestamente.** Scrivere la specifica ed eseguire il gate è lavoro che l'agente
fa in più rispetto al codice, quindi oggi SicLang costa di più: circa 2,3 volte per
un'applicazione intera, circa 3,6 volte per la prima costruzione (l'agente impara il
linguaggio e scrive la specifica prima del codice), circa 2 volte per ogni modifica
successiva. Il costo è in fase di ottimizzazione: è già sceso di circa il 15% dalla prima
misura, e il lavoro per abbassarlo ancora continua.

## Cosa dà SicLang per il suo prezzo

| Cosa | Quanto |
| --- | --- |
| Le regole sono controllate, non solo scritte | il gate cattura ogni regola sbagliata messa nelle specifiche scritte dall'agente (il 100% dei mutanti); le sue sessioni casuali da sole ne catturano il 92–98%, gli esempi da soli circa l'80% |
| Ogni modifica è controllata su tutte le regole fin lì | gli esempi e le sessioni casuali girano di nuovo a ogni passo, senza test da scrivere o mantenere |
| Il backend si può sostituire | la stessa specifica passa `sic verify` con backend in linguaggi diversi |
| Un difetto porta alla sua regola | ogni errore a runtime indica la riga della specifica, e `sic fix` porta un incidente a una riproduzione |
| Una fonte, tre viste | la specifica è insieme le regole, la documentazione e i test; il codice viene provato su di essa, così nessuno dei tre si allontana dagli altri; resta la stessa in qualunque linguaggio sia il codice |

Dove conta di più:

- **progetti che durano**, dove il codice scritto direttamente cresce e ogni modifica rischia
  di rompere una regola più vecchia che nessuno controlla più;
- **regole che cambiano spesso o arrivano imprecise**, dove una specifica fa chiedere
  all'agente e gli esempi fissano la risposta;
- **riscrivere o portare il backend**, dove la specifica e il gate restano e si riscrive
  solo il codice;
- **passare il progetto a un altro agente o a un altro team**, che trova le regole scritte e
  un gate che gli dice subito se ne ha rotta una.

## Come si misura

Un'applicazione viene costruita e poi cambiata con cinque richieste scritte con le parole di
una persona, ogni passo una nuova sessione di Claude Code senza interfaccia (`claude -p`).
Due progetti: un piccolo prestito di oggetti, e un'officina condivisa con molte regole che
si toccano.

- **Due modi, il resto uguale**: stesso modello, harness, linguaggio e richieste. Il modo
  *siclang* la costruisce con SicLang e la sua skill; il modo *plain* scrive il codice
  direttamente.
- **Test di accettazione nascosti**, gli stessi per entrambi e mai mostrati all'agente,
  girano dopo ogni passo su tutto quello chiesto fin lì.
- **Le misure** vengono dal resoconto dell'harness (costo, token, turni) e dal tempo reale;
  tre esecuzioni per modo, la mediana.
- **Una misura rapida** prova un cambio in pochi minuti, prima che un giro completo lo
  confermi: parte da un seme (il progetto come l'ha lasciato un agente dopo il passo 4) ed
  esegue solo il passo 5, tre volte.

```bash
python3 tools/bench/run.py --arm siclang --run 1 --out ../siclang-bench
python3 tools/bench/run.py --arm plain --run 1 --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench
python3 tools/bench/run.py --project workshop --arm plain --run 1 --model haiku --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench --project workshop
python3 tools/bench/run.py --arm siclang --run q1 --seed siclang-4 --out ../siclang-quick
```

Ogni progetto è una cartella di `tools/bench/projects/`: il suo brief, i suoi passi, i suoi
test nascosti e un'implementazione di riferimento che li passa (`tests/check_bench.py` lo
controlla). I dati grezzi di ogni giro sono in `tools/bench/results/`.

## Renderlo più economico

Dalla prima misura (circa 2,7 volte scrivere il codice direttamente) all'ultima (circa 2,3
volte), il costo di SicLang è sceso di circa il 15%:

- **una skill autosufficiente**: tutto quello che serve all'agente in due riferimenti
  compatti, senza documentazione o progetti di esempio da leggere; la lettura è scesa da un
  terzo del costo a meno di un decimo;
- **output di `sic` più corto**: una riga quando un controllo passa, i fallimenti
  raggruppati per causa;
- **scritto per un agente** (D59): niente prosa o esempi tenuti solo per le persone, e solo
  gli esempi che servono al gate, controllati con `sic verify --mutants`; specifiche più
  corte di circa il 40%, con ogni mutante ancora catturato.

Cosa non l'ha abbassato, ed è stato tolto: leggere poco alla volta (più turni, ognuno dei
quali paga di nuovo tutta la conversazione), un sottoagente per il backend (il suo avvio
annullava il risparmio), chiedere i test del progetto (circa il 15% più caro) e un backend
che valuta l'IR (più grande, e più caro da scrivere delle modifiche che risparmia). Non ha
cambiato niente di misurabile nemmeno dire all'agente di provare a mano solo quello che il
driver non raggiunge, o di cominciare una modifica con una sola lettura: l'agente ha tenuto
le sue abitudini.

## Limiti

- Due applicazioni, con regole dette con precisione, tre esecuzioni per modo: i numeri
  valgono per questi casi.
- Le sessioni girano con il Claude Code della macchina; le skill installate per l'utente
  sono visibili a entrambi i modi allo stesso modo.
- Il costo è quello che l'harness riporta per i token usati, qualunque cosa paghi il piano.
- Fai girare le esecuzioni una dopo l'altra: gli agenti avviano e fermano server, e in
  parallelo uno può fermare la sessione di un altro.

# La distribuzione: sic

Questa pagina dice come si installa `sic` e cosa installa da sé un progetto. La leggono
quelli che preparano una macchina o un deploy.

Chi usa SicLang installa solo `sic`, la toolchain. Non c'è altro da scaricare: SicLang non
genera codice e non ha pack (D52). Il backend, l'interfaccia e le loro dipendenze sono del
progetto, e si installano con gli strumenti del progetto (npm, pip, cargo…).

SicLang non ha un registro suo. Per il principio di
[`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md), versioni,
download, hash, cache e indici li gestisce già un gestore di pacchetti affermato. `sic` è
scritto in Python e gira con [uv](https://docs.astral.sh/uv/), quindi `sic` è un pacchetto
Python, e uv fa tutto il resto.

## Installare sic

```bash
uv tool install siclang
```

`sic` gira su **macOS e Linux** (anche dentro WSL), con Python 3.11 o più recente.
Windows non è supportato: i gate avviano i processi in gruppi POSIX e il driver risponde
su una pipe sua. Specifica e manifest si leggono e si scrivono sempre in UTF-8, qualunque
sia la lingua del sistema; i programmi che servono si cercano nel `PATH` e, se ne manca
uno, `sic` dice quale.

Il pacchetto `siclang` ([`pyproject.toml`](https://github.com/massimilianoenea/siclang/blob/main/pyproject.toml)) contiene i comandi, lo
schema delle dichiarazioni, l'interprete di riferimento, i prompt, il gate delle
schermate e il contratto del driver (`sic-driver@0.1`): tutto quello che è SicLang.

Il manifest dice con quale `sic` si lavora:

```yaml
toolchain: sic@0.1.0
```

Un `sic` di un'altra versione minore (finché si è a 0.x, una versione minore può cambiare
il linguaggio) si ferma e dice quale installare: `uv tool install siclang==0.2.*`.
`sic --version` dice quale si sta usando.

Il manifest ha uno schema ([`project.schema.json`](https://github.com/massimilianoenea/siclang/blob/main/docs/project.schema.json)): una chiave
sconosciuta, un comando scritto male o un file che non è YAML fermano ogni comando con
`E0270` e la riga. Un errore che non è del progetto (un programma che manca, un comando
che non finisce) esce con `sic <comando>: error: ...` e codice 1, senza traccia; con
`SIC_DEBUG=1` la traccia c'è. `sic` tiene i suoi file in `.sic/` (la IR, le
riproduzioni di fix, gli screenshot), che si tiene fuori da git da sola
(`.sic/.gitignore`).

## Cosa installa il progetto

Le dipendenze del backend sono del progetto: le installa il comando `build` del manifest
(`npm ci` nella lista della spesa), e `sic verify` lo esegue prima dei driver
([`driver.md`](driver.md#il-backend-in-projectyaml)). Quelle dell'interfaccia le installa
il suo comando `install` ([`screens.md`](screens.md)). Le loro versioni, i lockfile e gli
indici sono quelli dei gestori di pacchetti del progetto.

## La licenza

`siclang` è sotto Apache-2.0 e lo dichiara (`License-Expression`), con dentro i suoi file
di licenza. Quello che un progetto scrive (la specifica, le schermate, `native/`) è del
progetto: nessuna licenza di SicLang lo tocca. Quello che `sic` scrive nella `.sic/` del
progetto o stampa per la sua specifica è sotto 0BSD (D42 e D54 in
[`decisions.md`](decisions.md)).

## La firma

Integrità e provenienza sono quelle di PyPI e di uv: le attestazioni (Sigstore) di chi
pubblica con il trusted publishing. Oggi `siclang` non è pubblicato: verificare le
attestazioni si aggiunge quando andrà sull'indice, con gli strumenti che PyPI offre, non
con un formato nostro ([#3](https://github.com/massimilianoenea/siclang/issues/3)).

## La prova

[`tests/check_distribution.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_distribution.py) è il criterio di uscita
della fase 7. Simula una macchina pulita: una home nuova e una cache di uv nuova, e come
indice il pacchetto che [`tools/dist.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/dist.py) costruisce dal checkout,
senza pubblicare niente. Installa `sic` con `uv tool install` e lo esegue fuori dal
repository su una copia delle sale riunioni, con il suo backend in Python: il controllo,
gli esempi e `sic verify`, senza rete. Controlla anche che `siclang` dichiari la sua
licenza con i suoi due file di licenza e non contenga strumenti di test, che un manifest
con `targets:` dica cosa scrivere al suo posto, che un manifest che chiede un altro `sic`
dica quale installare, e che gli strumenti leggano e scrivano i loro file in UTF-8.

## Limiti

- Il gate delle schermate installa le sue dipendenze npm accanto a sé, dentro
  l'installazione di `sic`, al primo uso.

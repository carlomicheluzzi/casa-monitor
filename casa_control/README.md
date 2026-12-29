# Casa Control · pannello casa da 10 pollici

**0.7.27 · Rete e riconnessione**

Tocca il simbolo Wi-Fi nella barra superiore oppure **Impostazioni → Rete → Verifica connessione Internet**. Il pannello mostra indirizzo IP, risposta del router, accesso a Internet e numero di dispositivi con letture aggiornate. Se il router ignora il ping puoi comunque avere accesso a Internet.

Se il router si avvia in ritardo, il pannello controlla la rete ogni 15 secondi circa. Senza rete, con Wi-Fi attivo e disconnesso, chiede a NetworkManager di riprovare circa una volta al minuto sul profilo automatico già usato. Al primo avvio, se ci sono più profili già utilizzati e manca quello memorizzato dal pannello, si limita a cercare le reti. Se tutte le letture mancano per un minuto con IP invariato, prova a ristabilire i collegamenti locali senza ripetere i comandi.

**0.7.26 · Batterie delle valvole tado°**

In **Clima** ogni valvola riporta stanza, ultime quattro cifre del seriale e stato della batteria. Il pannello aggiorna la lettura Matter ogni 15 minuti circa. Mostra **Normale**, **Bassa** o **Critica** e aggiunge la percentuale solo se il dispositivo la trasmette. **N/D** indica una lettura assente o una valvola offline.

In home e in Clima tocca la batteria in alto a destra per vedere le valvole da ricaricare, a partire da quelle critiche. L’avviso è arancione per la carica bassa e rosso se almeno una valvola è in stato critico. Se è disponibile una percentuale, anche un valore sotto il 10% attiva l’avviso di carica bassa.

**0.7.25 · Orari delle prese**

In **Soggiorno → Luci e prese → Orari** puoi modificare accensione e spegnimento giornalieri delle Shelly Plug M Gen3. Un orario di spegnimento precedente a quello di accensione si riferisce al mattino successivo. Togli la spunta a **Programmazione attiva** e salva per sospendere gli orari senza cancellarli. Lo stato del relè resta invariato al salvataggio.

Il pannello rilegge le regole dalla presa. Gestisce una coppia esistente di regole giornaliere semplici sul canale 0. Se trova regole diverse o una modifica simultanea, segnala il problema e lascia la gestione delle regole personalizzate all’app Shelly.

**0.7.24 · Benessere ambientale**

Le schede nella home e in Stanze mostrano il comfort quando la stessa sorgente fornisce temperatura e umidità aggiornate. Le soglie iniziali sono 19–23,5 °C e 40–60% di umidità relativa, estremi inclusi. Il pannello confronta i valori mostrati con questi intervalli. Se entrambi sono fuori intervallo, la scheda evidenzia la temperatura e il dettaglio riporta entrambe le condizioni. Senza una delle due letture la scheda rimane neutra.

Apri una stanza con sensore o valvola e tocca **Benessere**. Il grafico mostra il punto misurato rispetto al riquadro di comfort. Modifica i limiti con − e + e tocca **Salva soglie**. Per ripristinarli tocca **Valori iniziali** e salva. Il pannello conserva le preferenze per stanza in `rooms.json`. La stima è locale e non interviene sul riscaldamento.

Novità **0.4.0**: [screensaver con ora, luna e previsioni di Bolzano](SCREENSAVER.md), aggiornamento meteo e cache senza Internet. Rimangono disponibili storico energetico e scenari della 0.3.0.

Novità **0.3.0**: [storico mensile, confronto annuale per zona e scenari di uscita/rientro](HISTORY-AND-SCENES.md). Nessun comando viene inviato alla casa durante i test o la pubblicazione.

Secondo progetto, branch **`codex/casa-control-10`**, distinto dal monitor energia ESP32. Interfaccia web locale con lo stesso design di CasaMonitor; servizio Python su Mac o Raspberry Pi e controller Matter.js persistente. Non cambia il firmware, gli aggiornamenti o le impostazioni del primo progetto.

## Avvio su questo Mac

Aprire **`Avvia Casa Control.command`** nella cartella principale, poi [http://127.0.0.1:8780](http://127.0.0.1:8780). Se il servizio è già in esecuzione basta aprire la pagina. Per fermarlo usare Ctrl+C nel Terminale che lo esegue. Il servizio resta sul solo loopback: altri dispositivi della rete non possono usarne le API.

```bash
.local/casa-control/venv312/bin/python3 -m casa_control.server
```

Le dipendenze sono già preparate sul Mac usato per lo sviluppo. Su un altro ambiente Python 3.12+:

```bash
python3.12 -m venv .local/casa-control/venv312
.local/casa-control/venv312/bin/python3 -m pip install -r casa_control/requirements.txt
mkdir -p .local/casa-control/matter
cp casa_control/package.json .local/casa-control/matter/package.json
cp casa_control/package-lock.json .local/casa-control/matter/package-lock.json
npm ci --prefix .local/casa-control/matter --ignore-scripts
```

Node 22 LTS o successivo compatibile con Matter.js 0.18.1. Sul Mac attuale vengono riusate le librerie già installate in `.local/tado-tools/`; il codice sorgente del nuovo servizio è interamente in `casa_control/`.

## Schermate

- **Casa:** energia totale, margine rispetto al limite, luci accese e stati mancanti, sensore ambiente del soggiorno, otto stanze. Nessuna planimetria inventata.
- **Stanze:** dettaglio con riepilogo ambiente e sezioni Luce/prese, Clima, Tapparelle. Camera piccola e bagno Gloria sono presenti anche senza dispositivi associati.
- **Clima:** sette unità Tado; sensore del soggiorno distinto dalle sei teste; regolazione in passi di 0,5 °C con conferma, modalità riscaldamento separata dal setpoint. Nessuna scrittura automatica su altre valvole della stessa stanza. Programmazioni Tado gestite nell'app Tado.
- **Energia:** due EM, quattro canali Luce/Forza, totale senza doppio conteggio, soglie, allarme visivo, audio opzionale e storico SQLite di campioni reali. I contatori cumulati non sono consumi giornalieri. I buchi nello storico non sono interpolati.
- **Dispositivi:** filtri per marca/stato, seriale e connessione, modifica locale di nome/stanza.
- **Impostazioni:** pannello, audio, soglie, standby, rete del Mac, collegamenti locali, associazione delle zone, versione e controllo di sole release del secondo progetto.

## Dati e abbinamenti privati

L'inventario viene letto da `.local/home-inventory.json`, generato dalle prove già eseguite. Associazioni specifiche del secondo progetto in `.local/casa-control/assignments.json`, zone in `rooms.json`, impostazioni in `settings.json`, storico in `history.sqlite`. Tutto `.local/` è escluso da Git e dal server web.

Credenziali riusate esclusivamente sul backend:

- BTicino: `.local/bticino/pairing.json`; ID gateway e seriali dei punti luce verificati prima di consentire scritture.
- Sonoff: `.local/sonoff/device-keys.json`; provider MIT SonoffLAN già recuperato in `.local/sonoff-tools/provider/`. La chiave è usata solo per il relativo ID. Nessun login eWeLink durante l'uso del pannello.
- Tado: `.local/tado/storage/` e `device-labels.json`; stessa fabric abbinata nei test. **Non avviare contemporaneamente gli script di pairing/lettura Tado e il controller persistente del pannello.** Gli abbinamenti sul futuro dispositivo richiedono una migrazione deliberata delle chiavi o una nuova condivisione Matter, mai un reset automatico.
- Shelly: API LAN, nessuna chiave cloud necessaria. Gli indirizzi sono risolti dal nome Bonjour del dispositivo e ricontrollati dopo un errore. Gli indirizzi già verificati si salvano in `.local/casa-control/shelly-hosts.json`, oggetto `{ "ID dispositivo": "IPv4 privata" }`. Identità EM sempre ricontrollata prima di accettare misure. Anche BTicino torna alla discovery Bonjour del gateway in caso di cambio dell'indirizzo.

Non copiare le cartelle private in un repository o in una release. Il browser riceve solo il catalogo, gli stati e un token effimero per le proprie API; non riceve chiavi HomeKit/Matter/eWeLink.

## Limiti espliciti della prima versione

- **Sonoff MINI originali:** alcuni non implementano `getState` e rispondono 404. Sul Raspberry il polling richiede esplicitamente la discovery eWeLink e registra i nuovi pacchetti TXT ricevuti dalla rete, anche quando il numero di sequenza non cambia. La ricevuta viene associata all'esatto payload letto; una rilettura della cache non rinnova la freschezza. In assenza di nuove risposte lo stato scade e la UI offre comandi espliciti Accendi/Spegni se l'endpoint HTTP risponde, senza invertire uno stato presunto. Sul Mac il fallback nativo resta basato sull'avanzamento della sequenza. Una scrittura viene dichiarata confermata solo dopo una risposta di stato oppure un nuovo annuncio coerente. Timeout/risultati ambigui non causano replay.
- **Tapparelle DUALR2:** abilitate per dispositivo tramite `.local/casa-control/shutters.json`, con i canali `up` e `down` distinti (0 e 1). Due pulsanti Alza/Abbassa: ripremere quello attivo arresta entrambi i canali. Prima di ogni avvio si rileggono gli stati dalla rete; il pannello richiede e conferma entrambi OFF, attende 600 ms e attiva una sola direzione. Errori o risposte ambigue provocano una richiesta OFF, senza ripetere l'accensione. Con stato scaduto i pulsanti inviano solo Stop. Un timer limita a 90 secondi i comandi avviati dal pannello; la chiusura del backend tenta di arrestarli. Il timer dipende dal backend e dalla rete. L'interblocco del pannello non certifica quello hardware/firmware, che non è stato verificato. Camera grande ha canali osservati; l'utente ha confermato apertura e chiusura corrette per tutte e tre le tapparelle, comprese le due del soggiorno (1 dicembre 2026). I quattro slot del payload non vengono scambiati per quattro relè fisici o per una posizione percentuale.
- **Boiler:** i due Shelly 1PM Gen4 abilitati con `boiler_control: true` in `shelly-submeters.json` si comandano dalle rispettive stanze o dagli Scenari. Casa Control verifica identità e stato del relè tramite LAN. I comandi espliciti da Raspberry sono separati dal distacco automatico del display piccolo.
- **Rete:** il pannello mostra stato/IP e apre le impostazioni del sistema: macOS sul Mac, NetworkManager sul Raspberry. La riconfigurazione avviene nella finestra del sistema operativo.
- **Standby:** oscura la pagina e intercetta il primo tap. Non spegne fisicamente la retroilluminazione del display HDMI. La pagina deve rimanere aperta per allarmi audio/browser; il monitor energia originale resta autonomo.
- **Aggiornamenti 0.2.0:** canale Raspberry dedicato, manifest firmato Ed25519, ambienti isolati per release e recupero della versione precedente se il servizio non parte. Il servizio automatico richiede una prima attivazione sul Raspberry; il vecchio pannello 0.1.0 non può attivarlo con un semplice push. Dopo l'attivazione controlla GitHub ogni cinque minuti e installa solo release promosse nel canale, aspettando le tapparelle ferme. I dati privati restano nella cartella corrente. [Attivazione e pubblicazione](PUBLISHING.md). Il collaudo fisico del primo aggiornamento/rollback resta da eseguire.
- Le due zone EM misurano gli ambienti indicati dall'utente, senza attribuzione artificiale dei watt alle singole stanze. Le associazioni salvate includono Corridoio in zona 2 e Ingresso in zona 1, confermati dall'utente; restano modificabili.

## Raspberry Pi e display definitivo

Il pannello è installato su Raspberry Pi 5 con Raspberry Pi OS 64 bit Trixie e display Waveshare HDMI 1280×800. Discovery Linux tramite zeroconf/Avahi, rete tramite NetworkManager, backend e kiosk Chromium gestiti da systemd. Il radioricevitore Tado X fa già da border router: non serve un'altra radio Thread. I collegamenti reali alla casa vanno collaudati sulla rete domestica. Istruzioni, servizi e limiti hardware in [deploy/README.md](deploy/README.md).

## Verifica

```bash
.local/casa-control/venv312/bin/python3 -m unittest discover -s tests -v
node --check casa_control/static/app.js
node --check casa_control/matter_worker.cjs
```

I test sono eseguiti con dispositivi simulati. Il collaudo LAN sul Mac verifica separatamente le letture reali. Le prove visuali esplorano schermate e bozze dei moduli senza inviare comandi a luci o riscaldamento. Stato e screenshot del collaudo in `.local/casa-control/`, esclusi da Git.

## Casa Control 0.5.0

- **Prima di uscire**, dalla Home e dagli Scenari: letture attuali di luci, setpoint e movimento tapparelle, stati mancanti ed esiti non confermati dell’ultima uscita. Le azioni mantengono anteprima e conferma; la posizione finale delle tapparelle non viene dedotta dai relè.
- **Energia → Consumi insoliti**: confronto indipendente delle due zone con almeno cinque giorni alla stessa ora, copertura minima di 45 minuti/ora, soglia relativa e scarto minimo configurabili e almeno 15 minuti consecutivi di consumo elevato. Avvisi persistenti, senza distacco automatico. I buchi nelle letture non diventano zero. La raccolta continua anche durante lo screensaver.
- **Impostazioni → Backup e accesso**: data dello snapshot cifrato, copia esterna sul Mac, verifica SQLite e stato Tailscale. L’installazione iniziale degli agenti è descritta in `deploy/README.md`. Il Mac può recuperare le copie da casa o dall’ufficio via Tailscale.
- Preferenze avvisi e nuove tabelle separate dai dati precedenti: i rollback dell’updater conservano abbinamenti e storico. Nessuna modalità notte; gli interruttori boiler/lavanderia restano da installare.

## Casa Control 0.6.0 · audit firmware dal pannello

In **Impostazioni → Firmware dispositivi**, «Esegui audit» legge le versioni BTicino via HomeKit e Tado via il controller Matter già attivo, e richiede ai due Shelly EM una verifica della versione proposta dal produttore. Gateway BTicino incluso; canali EM deduplicati. Nessun aggiornamento o comando attuatore viene inviato dall’audit.

La versione installata, il momento della lettura e l’eventuale offerta di aggiornamento sono distinti. Tado e BTicino mantengono gli aggiornamenti gestiti dal produttore. Le osservazioni Sonoff importate da eWeLink mostrano fonte e data originali: non sono un collegamento cloud persistente e il pulsante di audit locale non le rinnova. I controlli cloud richiedono il relativo account ufficiale; una lettura disponibile non equivale a firmware più recente verificato.

Per i soli Shelly EM già associati, una nuova versione stabile proposta dalla loro API abilita **Aggiorna → anteprima → conferma**. Il backend ricontrolla identità e versione, accetta una conferma monouso e invia un’unica richiesta all’URL di aggiornamento predefinito del produttore. Non accetta URL o firmware beta. Polling successivo per verificare la versione effettivamente installata; timeout ed esito incerto non causano un replay. L’operazione condivide il lock di backup e updater; dopo un riavvio si richiede una nuova verifica. Il riavvio del misuratore può creare un intervallo di dati energetici incompleti, mantenuto come tale dallo storico.

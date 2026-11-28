# Casa Control · pannello casa da 10 pollici

Secondo progetto, branch **`codex/casa-control-10`**, distinto dal monitor energia ESP32. Interfaccia web locale con lo stesso design di CasaMonitor; servizio Python sul Mac e controller Matter.js persistente. Non cambia il firmware, gli aggiornamenti o le impostazioni del primo progetto.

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

- **Sonoff MINI originali:** alcuni non implementano `getState` e rispondono 404. La connessione HTTP può essere disponibile mentre lo stato mDNS resta invariato nella cache Bonjour. Non rinnoviamo artificialmente la freschezza: lo stato diventa non aggiornato e la UI offre comandi espliciti Accendi/Spegni se l'endpoint risponde, senza invertire uno stato presunto. Una scrittura viene dichiarata confermata solo dopo una risposta di stato oppure un nuovo annuncio coerente. Timeout/risultati ambigui non causano replay.
- **Tapparelle DUALR2:** inventariate e leggibili, ma nessun comando motore finché direzione e interblocco non siano verificati. I quattro slot del payload non vengono scambiati per quattro relè fisici o per una posizione percentuale.
- **Distacco boiler/lavatrice:** non attivo; i tre Shelly 1PM non sono ancora associati al servizio. Il flag non può essere abilitato come se l'automazione fosse già operativa.
- **Rete:** su Mac i parametri Wi-Fi/Ethernet, DHCP e IP fisso appartengono a macOS. Il pannello mostra stato/IP e apre le impostazioni del sistema; non promette di riconfigurare la rete dal browser.
- **Standby:** oscura la pagina e intercetta il primo tap. Non spegne la retroilluminazione del Mac; la gestione hardware verrà implementata sul display definitivo. La pagina deve rimanere aperta per allarmi audio/browser; il monitor energia originale resta autonomo.
- **Aggiornamenti:** si controllano solo tag `casa-control-v…` del repository. Non vengono installati binari del firmware ESP32. Non è stata pubblicata alcuna release del secondo progetto.
- Le due zone EM misurano gli ambienti indicati dall'utente, senza attribuzione artificiale dei watt alle singole stanze. La zona di corridoio/ingresso resta modificabile e non viene inventata.

## Per il dispositivo definitivo

Il pannello richiede un browser touch in modalità kiosk e un computer capace di eseguire Python, Node e IPv6/Thread via LAN. Il radioricevitore Tado X fa già da border router: non serve scegliere oggi un'altra radio Thread. Il backend è separato dalla UI; prima del passaggio a Linux vanno collaudati discovery Sonoff (oggi usa Bonjour macOS), rete, gestione della retroilluminazione, avvio come servizio, aggiornamenti e recupero dopo perdita della LAN. Il display fisico, il computer e il montaggio saranno scelti dopo il collaudo sul Mac.

## Verifica

```bash
.local/casa-control/venv312/bin/python3 -m unittest discover -s tests -v
node --check casa_control/static/app.js
node --check casa_control/matter_worker.cjs
```

I test sono eseguiti con dispositivi simulati. Il collaudo LAN sul Mac verifica separatamente le letture reali. Le prove visuali esplorano schermate e bozze dei moduli senza inviare comandi a luci o riscaldamento. Stato e screenshot del collaudo in `.local/casa-control/`, esclusi da Git.

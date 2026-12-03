# Casa Control · pannello 10 pollici

Progetto distinto da CasaMonitor, branch `codex/casa-control-10`. Target iniziale: browser locale sul Mac, landscape 1280×800 e 1024×600, con adattamento a 1920×1200 e telefono. Il backend locale diventa trasferibile a un computer Linux con display touch; il modello hardware verrà scelto dopo il collaudo, senza presumere che l'ESP32 possa sostituire il controller multi-protocollo.

## Riferimento vincolante e ricerca

Dominante: dashboard CasaMonitor già approvata, `../DESIGN.md`, `../web/style.css` e fotografia IMG_3491.JPG. Preservare sfondo #0e1216, superfici #171d23, testo #f2f5f7, secondario #a6b2bd, azione #69b5ff, regolare #71e1b0, preavviso #ffcd70, allarme #ff8282. Sans di sistema, numeri tabulari, angoli 16px, controlli touch almeno 48px. Nessuna fotografia o pianta inventata: le stanze sono una mappa funzionale, non una planimetria.

Ricerca Refero effettivamente svolta: tre ricerche di stili (strumenti scuri, casa/energia, Linear), ricerca di schermate casa e di flussi temperatura. I risultati generici di flusso riguardavano editor fotografici e non sono stati usati. Letti gli stili [Linear](https://linear.app) («instruments after midnight», 3affd07f-e21e-46a4-8aee-26accba689a6), [DigitalOcean](https://digitalocean.com) («luminous systems terrain», 6e2390c7-27ac-4228-8bd5-68a2741064fe), e i dettagli della schermata [Mercury Insights](https://refero.design/pages/ada46fa4-e23c-4528-8775-8ac97d4682ea). Palette, pill da marketing, scenografie e gradienti di quelle fonti non sostituiscono il design esistente.

| Decisione | Fonte | Applicazione |
|---|---|---|
| Grafite, blu azioni, verde/ambra/rosso con testo | CasaMonitor, richiesta utente | Continuità, nessuna nuova palette |
| Navigazione laterale compatta, header e contenuto con gerarchia | Mercury Insights | Home, stanze, clima, energia, dispositivi, impostazioni |
| Superfici sobrie con bordi fini e numeri in evidenza | Linear, applicati entro i token CasaMonitor | Nessuna hero da marketing; leggibilità a distanza |
| Indicatore energetico lineare e schematico | CasaMonitor e DigitalOcean: grafica tecnica funzionale | Soglia, margine e quattro circuiti, senza doppi conteggi |
| Grande temperatura e pulsanti +/− con invio esplicito | Screenshot Tado utente; craft-details Refero | Cambiare una cifra non invia comandi finché non si conferma |
| Dati assenti distinti da spento/zero | Regole CasaMonitor | Stato attuale solo se fresco; ultimo dato consultabile |
| Collegamenti alle stanze anche senza dispositivi | Inventario utente | Camera piccola e bagno Gloria presenti, stato non disponibile |
| Stato aggiornamenti e attivazione iniziale espliciti | Richiesta ufficio/casa; pannello Impostazioni esistente e ricerca Refero sopra | Riutilizzare details-grid, blu per Controlla, testo sul canale configurato e risultato dell'ultimo controllo; nessuna nuova palette o interruttore fittizio prima dell'attivazione |
| Storico mensile con filtri e confronto | Richiesta bolletta; schermata Refero Steel usage d499ba7e-45e3-4365-be81-a2d756f9f775 riletta | Selezioni anno/mese/zona, dodici barre, CSV e qualità dei dati; colori e spaziature Casa Control, serie precedente neutra |
| Area Scenari accessibile dalla Home | Richiesta pannello sulla porta; controlli e modali già approvati | Schede con singolo obiettivo, anteprima dei dispositivi e conferma; Esco/Rientro selettivi, Stop sempre raggiungibile, boiler non associati espliciti |
| Screensaver luna e Bolzano | Foto IMG_3838.JPG dominante; Casa Control, stile Linear riletto e schermata Refero OneSoil a978a315-34a7-4da0-ac4b-57bede20f967 | Sfondo blu quasi nero, ora e disco lunare distinti, temperatura grande e tre giorni sintetici; priorità e filtri temporali del meteo da OneSoil, palette esistente, fonte e cache leggibili |

## Schermate e comportamento

- Home: totale energia, luci accese su punti luce verificati, temperatura dal sensore ambiente del soggiorno, otto stanze principali e sezione per associazioni incomplete.
- Stanze/dettaglio: luci con stato e comando confermato, dimmer, sensori e singole valvole, prese; tapparelle visibili ma comandi disabilitati fino a verificare direzione e interblocco dei DUALR2.
- Clima: sensore ambiente distinto dalle temperature delle teste; setpoint per singolo dispositivo, senza fingere di replicare le programmazioni Tado o di scrivere su tre valvole contemporaneamente.
- Energia: solo somma dei quattro canali EM, soglia e margine configurabili, andamento reale della sessione e dati incompleti espliciti. Nessuna ripartizione fittizia del consumo per stanza.
- Dispositivi: filtro marca/stanza/stato, informazioni tecniche e associazione stanza, accesso agli elementi da associare.
- Impostazioni: rete del Mac e stato LAN, soglie/audio/standby, integrazioni, inventario e versione del secondo progetto. Nessuna scrittura ai parametri di rete di macOS o al firmware del monitor originale.

## Architettura e autorizzazione

Un server aiohttp su 127.0.0.1:8780 serve solo asset consentiti e API proprie. Comandi limitati agli ID del catalogo e alle capacità dei dispositivi. Controllo Host/Origin e token per le mutazioni. Le risposte non contengono chiavi, password, codici HomeKit/Matter, indirizzi interni delle cartelle private. Il server non usa account cloud per le letture domestiche. Nessun comando automatico all'avvio, negli aggiornamenti o nei test visuali.

BTicino: HomeKit IP persistente, seriale riconfermato prima dei comandi. Sonoff: mDNS cifrato, chiave specifica per ID, scritture singolo relè e conferma tramite lettura; nessun replay automatico. Tado: processo Matter.js persistente con la fabric già abbinata, identità del nodo verificata e getters freschi; scritture termostato esplicite e validate. Shelly EM: GET /shelly e /status in LAN, identità e canali verificati, relè mai azionati.

Stati per provider indipendenti, timeout, errori ripristinabili, nessun errore sostituito con zero. Le assegnazioni del secondo progetto si salvano in `.local/casa-control/`, separatamente dalle impostazioni del monitor originale. Storico SQLite locale alimentato solo da campioni validi. Cache iniziale storica riconoscibile, mai comandi abilitati sulla sola cache.

## Verifica prevista

Test di validazione dei comandi, seriale/ID vincolati, dati scaduti, somma EM incompleta, ereditarietà stanze, isolamento settings/credenziali, API e protezione richieste. Collaudo browser in sola lettura a 1280×800, 1024×600 e 390×844; navigazione, moduli, standby/risveglio, nessuna scrittura a luci o clima per verificare la UI.

## Esito del collaudo · 28 novembre 2026

- 41 test Python passati, inclusi i test del monitor originale e 11 casi del secondo progetto. Verificate origini/token delle API, accesso ai soli asset consentiti, nessun replay dopo timeout, blocco dei comandi dei motori, validazione delle temperature, allarme mantenuto con dati mancanti, stato Sonoff vecchio distinto dalla raggiungibilità dell'endpoint e isolamento dei file del primo progetto.
- Browser Chrome: 21 combinazioni pagina/viewport (Home, Stanze, Clima, Energia, Dispositivi, Impostazioni, stanza Soggiorno a 1280×800, 1024×600 e 390×844), nessun overflow orizzontale o errore JavaScript. Home interamente nel viewport a 1280×800 e 1024×600; telefono scorrevole in verticale.
- Stanza rifinita dopo l'ispezione visiva: riepilogo ambiente e schede separate Luci/prese, Clima e Tapparelle, così le quattro unità Tado del soggiorno non creano una colonna lunga fuori dallo schermo.
- Moduli temperatura/luminosità verificati come bozze senza applicarle; preferenze non perse durante il polling e non salvate toccando il solo switch. Standby e primo tap di risveglio verificati. Zero richieste ai comandi dei dispositivi durante il collaudo browser.
- Prova LAN distinta dai test: BTicino, Sonoff, Tado e Shelly online; sette letture Tado aggiornate, quattro canali EM validi. Per i MINI Sonoff originali resta la distinzione esplicita tra stato mDNS non rinnovato e endpoint raggiungibile; non è stata mascherata con una falsa lettura fresca.
- Screenshot e report privati in `.local/casa-control/`: `home-final.png`, `room-1280.png`, `energy-1280.png`, `network-1280.png`, `browser-qa.json` e varianti tablet/telefono. Sono render della UI con dati locali reali, non prove di azionamento delle luci o del riscaldamento.
- Conferme dell'utente applicate: tre luci BTicino della camera in Camera grande; Sonoff Led in Soggiorno; Sonoff Tapparella camera in Camera grande. Corridoio e Ingresso restano senza zona elettrica inventata.

## Manutenzione e verifica prima di uscire · 0.5

Target vincolante: Casa Control esistente, senza modalità notte (esclusa dall’utente). Riletti il riferimento Linear 3affd07f-e21e-46a4-8aee-26accba689a6 e la ricerca backup Refero: Todoist ec7be6a0-0f9e-41c5-8be0-59e1ee46f874 per la collocazione nelle impostazioni; Factory 1a805882-3dae-4ef8-9b03-4b66a30f2e4f per stato e orario dell’ultima operazione. Si riprendono soltanto gerarchia e righe di stato, mantenendo colori, caratteri, superfici e controlli da 48 px del prodotto; escluse palette promozionali e illustrazioni.

Prima di uscire è una verifica aggiornata accessibile dalla Home e da Scenari: mostra luci accese e sconosciute, setpoint verificati, direzione delle tapparelle e comandi non confermati. Nessuna deduzione della posizione delle tapparelle. Le azioni passano sempre dall’anteprima Scenari esistente. Backup e collegamento privato hanno stati distinti: copia sulla SD, ricevuta sul Mac, ripristino verificato, connessione remota. Avvisi consumi nell’area Energia: apprendimento dichiarato fino a cinque giorni confrontabili; nessun distacco o comando automatico.

## Firmware nell’app Raspberry · 0.6

Target dominante: impostazioni e inventario Casa Control già approvati, palette invariata. Ricerca Refero: Square device detail f2b5bdbe-9ba4-4c91-ac9c-7176fcd26bb8 per inventario, versione e metadati; Clearful device settings 5f21300a-4266-4429-b945-cee88e4fc795 per righe leggibili con azione esplicita sul singolo dispositivo. Separare versione rilevata, data della lettura e disponibilità di aggiornamenti: una versione leggibile non prova che sia l’ultima. Il pulsante Audit verifica i canali locali supportati; i dati cloud salvati conservano fonte e data proprie. Aggiorna appare solo per i due Shelly EM di identità verificata e con release stabile proposta dal produttore, dopo anteprima e conferma; nessuna selezione globale o URL firmware libero. Audit e aggiornamento hanno progressi distinti e nessuna ripetizione automatica dopo un timeout.

## Cruscotto elettrodomestici

Target dominante: la vista Stanze di Casa Control, con gli stessi pannelli, tipografia, griglia e stati. Lightdash (Refero afd725f0-1182-48bc-be7a-7e643412f1a9) conferma l'uso di superfici distinte e colore funzionale, mantenendo la palette Casa Control. La scheda Home Connect di IFTTT (78c9dbf0-8617-4b13-8c92-e2b116f5a925) offre il riferimento puntuale per accostare servizio e capacità. La pagina usa una scheda per apparecchio, con stato in evidenza e valori disponibili accanto all'ora della lettura. Su schermi stretti le schede si impilano. I dati del ciclo compaiono solo quando applicabili, i dati salvati sono marcati e le macchine in attesa di collegamento indicano il passo mancante.

## Leggibilità dello standby sul touchscreen

La foto del Raspberry e lo standby di Casa Control costituiscono il riferimento. Da CARROT Weather (Refero a231fa2e-621b-4fc8-9615-623c6ce7ade6) riprendiamo la gerarchia di giorno, icona e temperature. Sul pannello 1280 × 800 manteniamo tre colonne e portiamo icone a 60 px, massime a 24 px e minime a 19 px. Il focus della finestra di standby si indica sottolineando il testo di risveglio quando si naviga da tastiera.

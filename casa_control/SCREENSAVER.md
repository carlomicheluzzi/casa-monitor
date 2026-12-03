# Luna e meteo di Bolzano · Casa Control 0.4.0

Lo screensaver sostituisce la vecchia schermata con sola ora e nome del pannello. Mantiene l'attesa configurata in **Impostazioni → Pannello → Standby automatico**. Si può aprire subito con l'icona della luna in alto.

Mostra ora e data in **Europe/Rome**, fase lunare con disco illustrato e percentuale illuminata, temperatura prevista per Bolzano, condizioni del cielo, minima/massima di oggi, massima probabilità di precipitazioni di oggi, vento e umidità, più i prossimi tre giorni con minime/massime e probabilità di precipitazioni. I valori mancanti sono indicati da un trattino; una probabilità zero resta zero. La temperatura esterna è una stima del modello meteorologico, non una lettura dei sensori Tado in casa.

Un tocco sullo screensaver torna al pannello senza comandare luci, valvole o tapparelle. Le indicazioni della fonte sono collegamenti espliciti, separati dal risveglio. Gli allarmi energetici continuano a riattivare il pannello. Il monitoraggio e gli scenari proseguono nel backend. Lo standby è una schermata scura: non spegne fisicamente la retroilluminazione HDMI.

## Fonte meteo e cache

Fonte: [Open-Meteo Forecast API](https://open-meteo.com/en/docs), coordinate pubbliche del centro di Bolzano **46.4983 N, 11.3548 E**, timezone Europe/Rome. La foto dell'utente è il riferimento visivo; i dati non sono presentati come bollettino della Provincia. Non vengono richiesti posizione del browser, account o chiavi API. Il browser riceve solo dati normalizzati dal backend; non contatta il provider meteo direttamente.

Il servizio usa un endpoint HTTPS fisso, timeout di dieci secondi, risposte entro 128 kB, unità e valori verificati, senza redirect. Aggiorna circa ogni trenta minuti; dopo un errore riprova dopo cinque minuti. Questo servizio non ha accesso ai comandi dei dispositivi.

Le ultime previsioni valide vengono conservate in `.local/casa-control/weather-cache.json`, escluso da Git e dai pacchetti software. Senza Internet la UI indica **Dati salvati**, con data e ora dell'ultimo download. I dati non vengono mantenuti artificialmente freschi da una nuova lettura della cache. Una temperatura riferita a più di due ore prima non viene mostrata come attuale; le previsioni salvate possono essere visualizzate fino a ventiquattro ore dal download, sempre contrassegnate come tali. I giorni già trascorsi non vengono rinominati come oggi/domani. Oltre ventiquattro ore i valori meteo sono nascosti; ora e luna restano disponibili.

I dati Open-Meteo sono distribuiti con [CC BY 4.0](https://open-meteo.com/en/licence); fonte e collegamento alla licenza sono visibili accanto alle previsioni. Le descrizioni italiane, icone e presentazione sono rielaborazioni di Casa Control.

## Luna senza Internet

Illuminazione e fase sono calcolate localmente da data e ora del Raspberry, con un adattamento delle formule geocentriche di [SunCalc v1.9.0](https://github.com/mourner/suncalc/tree/v1.9.0). La licenza BSD a due clausole e l'attribuzione sono conservate nel modulo `moon.py`, incluso nel pacchetto software. È un calcolo approssimato per la visualizzazione delle fasi, non un'efemeride di precisione; non viene stimato ripetendo soltanto un mese lunare medio. Serve l'orologio corretto del sistema, ma non una connessione Internet continua.

La fase viene distinta in otto nomi italiani: nuova, falce crescente, primo quarto, gibbosa crescente, piena, gibbosa calante, ultimo quarto e falce calante. La parte illuminata cambia lato tra crescente e calante. I test confrontano nuova, primo quarto, piena e ultimo quarto di dicembre 2026 con le [tabelle NASA GSFC](https://eclipse.gsfc.nasa.gov/phase/phases2001.html).

## Design e verifica

Riferimento principale: foto IMG_3838.JPG e design scuro Casa Control già approvato. Temperatura e simbolo meteo grandi, luna distinta, poche informazioni secondarie, nessuna animazione continua o immagine scaricata. Schermo 10 pollici orizzontale 1280×800, adattamento 1024×600 e telefono 390×844. I dati restano leggibili senza dover scorrere lo screensaver.

Test automatici per fasi, timezone, temperature negative, probabilità zero, unità errate, risposte incomplete/troppo grandi, cache corrotta/scaduta, passaggio al giorno successivo e assenza di Internet. Collaudo browser con dati meteo pubblici realmente scaricati e casi offline simulati: primo tocco solo risveglio, riattivazione per allarme, nessun comando a dispositivi reali. Il collaudo visivo sul Raspberry fisico resta da eseguire dopo l'aggiornamento.

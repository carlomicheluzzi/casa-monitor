# Casa Control · Cornice V4 · 50 mm · H2D

Due soli pezzi stampati: cornice e coperchio posteriore. Bordo frontale uniforme, fessure sopra e sotto, finestra posteriore ampia per il cavo. Il Raspberry resta montato sul display con le sue quattro viti.

## Dimensioni

| Quota | mm |
|---|---:|
| Ingombro esterno montato | **300 × 219 × 50** |
| Bordo visibile sui quattro lati | **39** |
| Apertura schermo | 222 × 141 |
| Vetro comunicato | 239 × 147 |
| Sede vetro, gioco 0,4 per lato | 239,8 × 147,8 |
| Gruppo display/Raspberry dal vetro | 30, misura utente |
| Piastra del coperchio | 3 |
| Ingombro coperchio con fermi integrati | 293,2 × 212,2 × 38,8 |
| Finestra posteriore centrale | **110 × 70**, angoli R4 |
| Interasse asole per parete | **222** |
| Centro viti parete rispetto al bordo superiore finale | 28 |

I 50 mm comprendono il coperchio a filo. Con fronte da 4 mm e guarnizione nominale da 0,8 mm, il punto posteriore del gruppo misurato arriva a circa 34,8 mm: restano **12,2 mm** fino alla superficie interna del coperchio. La finestra è un passaggio ampio ispirato alla richiesta «tipo 503», non una sede normalizzata per montare una scatola elettrica.

## Come si fissa il display

1. Appoggiare una guarnizione morbida da circa **0,8 mm** sul ripiano frontale, lungo il margine del vetro.
2. Inserire il display dal retro. La sede lo centra con 0,4 mm di gioco per lato.
3. Sul coperchio sono già stampate **quattro colonnine fermadisplay**. Applicare sulle punte quattro pattini EVA morbidi da circa **2 mm**, Ø10 mm. I contatti nominali sono a X ±112 e Y ±48 mm rispetto al centro del pannello; devono appoggiare solo su zone posteriori solide e libere, mai su PCB, componenti o connettori.
4. Il modello usa uno spessore display nominale di **5 mm**, come indicato dall’utente. Lo spazio nominale per il pattino chiuso è 1,4 mm; il pattino da 2 mm viene quindi compresso di circa 0,6 mm. Verificare a secco e adattare lo spessore morbido al display reale, senza usare le viti per flettere vetro o coperchio.

I fermi sono parte del coperchio: non occorrono traverse, staffe o clip stampate separatamente. La verifica fisica delle quattro zone di contatto resta da fare sull’hardware.

## Chiusura e alimentazione

Il coperchio si chiude con **4 viti M3 × 8 svasate**, a filo sul retro, e **4 inserti M3 corti da circa 4 mm** nella cornice. Fori inserti Ø4,2 × 5,5 mm: adattare `insert_d` al proprio inserto. Le quattro torrette della cornice forniscono la battuta del coperchio. Fronte e fianchi restano privi di viti visibili.

Le asole a fascetta integrate nel coperchio permettono di trattenere un alimentatore commerciale chiuso e di guidare il cavo. I recessi esterni profondi 1,2 mm accolgono una fascetta sottile senza aumentare lo spessore. La finestra 110 × 70 mm lascia gioco rispetto alla posizione del cavo proveniente dalla parete. Mantenere un’ansa e usare il fermacavo della presa commerciale.

Display, Raspberry, alimentatore, presa femmina e connettori vanno disposti **affiancati dove gli ingombri si sovrappongono**. Un alimentatore spesso circa 31–32 mm dietro al solo display da circa 5 mm può rientrare nella profondità; sopra al Raspberry alto 30 mm non ci rientra. Non è stato misurato l’ingombro completo dell’insieme caricatore/presa/USB-C, quindi il CAD non ne certifica l’incastro. Verificare soprattutto le curve dei cavi, i quattro fermi e l’area della ventola prima della stampa completa.

Usare alimentatore e presa commerciali chiusi, con il loro isolamento; il vano stampato non è un contenitore per giunzioni 230 V scoperte. Scollegare la spina prima di aprire il fondo. Il dimensionamento elettrico dell’Anker e la prova sotto carico restano quelli descritti nella [V3](../cornice-v3/LEGGIMI.md#alimentazione-con-lanker-indicato); la riduzione del case non aumenta la potenza disponibile. Verificare sul montaggio reale sottotensione e temperatura a coperchio chiuso.

## Parete e aria

Due asole a serratura posteriori, rinforzate a 6 mm: ingresso testa Ø9,5 mm, collo 4,5 mm, scorrimento verso il basso di 14 mm. Interasse 222 mm. I centri delle viti, a cornice appesa, sono a 39 mm dai lati e 28 mm sotto il bordo superiore. La dima SVG include un segmento da 50 mm da controllare dopo la stampa al 100%.

Usare viti con testa adatta alle asole e tasselli appropriati al peso effettivo e alla parete. Come punto iniziale lasciare circa 6,5 mm tra parete e sottotesta, poi regolare sul pezzo reale. Le asole portano la testa della vite dentro il case. Verificare il percorso dei cavi della scatola prima di forare la parete.

Le fessure basse e alte permettono il passaggio dell’aria; il coperchio aggiunge due file di fessure. Montare in orizzontale, lasciando libere griglie, ventola e bordi del caricatore. Le griglie del CAD non costituiscono un collaudo termico.

## Stampa

- **STL:** `stl/cornice.stl` e `stl/coperchio.stl`, uno per pezzo.
- **3MF H2D:** `Casa-Control-Cornice-H2D-v4.3mf`, due piatti e due oggetti, senza G-code. Cornice con fronte sul piatto; coperchio con lato parete sul piatto e colonnine verso l’alto.
- Profilo indicativo: singolo ugello 0,4 mm, PETG nero, PEI testurizzato, layer 0,20 mm, 5 pareti, 6 strati superiori/inferiori, gyroid 20%, brim 8 mm, supporti disattivati. Sincronizzare il proprio profilo H2D e la bobina e risliciare in Bambu Studio.
- Entrambi i pezzi rientrano nel volume a singolo ugello **325 × 320 × 325 mm**, incluso brim da 8 mm. Fonte: [manuale ufficiale H2D](https://hub.bblcdn.com/default/02f0b00a4c7e45168c9e40da04077ca1.pdf).
- Slicing locale indicativo: **315,23 g / 10 h 55 min** per la cornice; **182,47 g / 5 h 42 min** per il coperchio. Totale circa **498 g e 16 h 38 min**, non un tempo misurato sulla stampante.

Mesh chiuse, singolo componente connesso per STL, quote e posizionamento verificati al computer. L’accoppiamento con hardware, viti, alimentatore e parete resta da collaudare fisicamente. Le anteprime sono render del CAD; il contenuto dello schermo è illustrativo. `validation.json` documenta i controlli; `cornice.scad` conserva tutte le quote modificabili.

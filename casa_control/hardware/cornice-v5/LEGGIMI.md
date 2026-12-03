# Casa Control · Cornice V5 · 50 mm · piatto 256 × 256 mm

Due soli pezzi stampati: cornice e coperchio posteriore. Bordo frontale uniforme, fessure sopra e sotto, finestra posteriore ampia per il cavo. Il Raspberry resta montato sul display con le sue quattro viti.

## Dimensioni

| Quota | mm |
|---|---:|
| Ingombro esterno montato | **250 × 169 × 50** |
| Bordo visibile sui quattro lati | **14** |
| Apertura schermo | 222 × 141 |
| Vetro comunicato | 239 × 147 |
| Sede vetro, gioco 0,4 per lato | 239,8 × 147,8 |
| Gruppo display/Raspberry dal vetro | 30, misura utente |
| Piastra del coperchio | 3 |
| Ingombro coperchio con fermi integrati | 250 × 169 × 38,8 |
| Finestra posteriore centrale | **110 × 70**, angoli R4 |
| Interasse asole per parete | **190** |
| Centro viti parete rispetto al bordo superiore finale | 24,5 |

Il corpo è profondo 47 mm; la piastra del coperchio sovrapposta aggiunge 3 mm, per 50 mm montati. La sagoma dei due pezzi è identica, senza sporgenze oltre 250 × 169 mm. Con fronte da 4 mm e guarnizione nominale da 0,8 mm, il punto posteriore del gruppo misurato arriva a circa 34,8 mm: restano **12,2 mm** fino alla superficie interna del coperchio. La finestra è un passaggio ampio ispirato alla richiesta «tipo 503», non una sede normalizzata per montare una scatola elettrica.

## Come si fissa il display

1. Appoggiare una guarnizione morbida da circa **0,8 mm** sul ripiano frontale, lungo il margine del vetro.
2. Inserire il display dal retro. La sede lo centra con 0,4 mm di gioco per lato.
3. Sul coperchio sono già stampate **quattro colonnine fermadisplay**. Applicare sulle punte quattro pattini EVA morbidi da circa **2 mm**, Ø10 mm. I contatti nominali sono a X ±112 e Y ±48 mm rispetto al centro del pannello; devono appoggiare solo su zone posteriori solide e libere, mai su PCB, componenti o connettori.
4. Il modello usa uno spessore display nominale di **5 mm**, come indicato dall’utente. Lo spazio nominale per il pattino chiuso è 1,4 mm; il pattino da 2 mm viene quindi compresso di circa 0,6 mm. Verificare a secco e adattare lo spessore morbido al display reale, senza usare le viti per flettere vetro o coperchio.

I fermi sono parte del coperchio: non occorrono traverse, staffe o clip stampate separatamente. La verifica fisica delle quattro zone di contatto resta da fare sull’hardware.

## Chiusura e alimentazione

Il coperchio si chiude con **4 viti M3 × 8 svasate**, a filo sul retro, e **4 inserti M3 corti da circa 4 mm** nella cornice. Fori inserti Ø4,2 × 5,5 mm: adattare `insert_d` al proprio inserto. Le quattro torrette e il bordo posteriore forniscono la battuta del coperchio. I quattro fori sono a X ±120 e Y ±79,2 mm. Fronte e fianchi restano privi di viti visibili.

Le asole a fascetta integrate nel coperchio permettono di trattenere un alimentatore commerciale chiuso e di guidare il cavo. I recessi esterni profondi 1,2 mm accolgono una fascetta sottile senza aumentare lo spessore. La finestra 110 × 70 mm lascia gioco rispetto alla posizione del cavo proveniente dalla parete. Mantenere un’ansa e usare il fermacavo della presa commerciale.

Display, Raspberry, alimentatore, presa femmina e connettori vanno disposti **affiancati dove gli ingombri si sovrappongono**. Un alimentatore spesso circa 31–32 mm dietro al solo display da circa 5 mm può rientrare nella profondità; sopra al Raspberry alto 30 mm non ci rientra. Non è stato misurato l’ingombro completo dell’insieme caricatore/presa/USB-C, quindi il CAD non ne certifica l’incastro. Verificare soprattutto le curve dei cavi, i quattro fermi e l’area della ventola prima della stampa completa.

Usare alimentatore e presa commerciali chiusi, con il loro isolamento; il vano stampato non è un contenitore per giunzioni 230 V scoperte. Scollegare la spina prima di aprire il fondo. Il dimensionamento elettrico dell’Anker e la prova sotto carico restano quelli descritti nella [V3](../cornice-v3/LEGGIMI.md#alimentazione-con-lanker-indicato); la riduzione del case non aumenta la potenza disponibile. Verificare sul montaggio reale sottotensione e temperatura a coperchio chiuso.

## Parete e aria

Due asole a serratura posteriori, rinforzate a 6 mm: ingresso testa Ø9,5 mm, collo 4,5 mm, scorrimento verso il basso di 14 mm. Interasse 190 mm. I centri delle viti, a cornice appesa, sono a 30 mm dai lati e 24,5 mm sotto il bordo superiore. La dima SVG include un segmento da 50 mm da controllare dopo la stampa al 100%.

Usare viti con testa adatta alle asole e tasselli appropriati al peso effettivo e alla parete. Come punto iniziale lasciare circa 6,5 mm tra parete e sottotesta, poi regolare sul pezzo reale. Le asole portano la testa della vite dentro il case. Non usare la dima da 222 mm delle revisioni precedenti. Verificare il percorso dei cavi della scatola prima di forare la parete.

Le fessure basse e alte permettono il passaggio dell’aria; il coperchio aggiunge due file di fessure. Montare in orizzontale, lasciando libere griglie, ventola e bordi del caricatore. Le griglie del CAD non costituiscono un collaudo termico.

## Stampa su piatto 256 × 256 mm

- **STL:** `stl/cornice.stl` e `stl/coperchio.stl`, due pezzi, ciascuno su un piatto.
- **3MF geometrici:** `cornice-256mm.3mf` e `coperchio-256mm.3mf`, un oggetto per file, scala in millimetri, senza profilo stampante e senza G-code. Selezionare in Bambu Studio il proprio modello effettivo con piatto 256 × 256: non è imposto il precedente profilo H2D.
- Orientamento: cornice con fronte sul piatto, coperchio con lato parete sul piatto e fermi verso l’alto. Non scalare il modello: deve accogliere il vetro da 239 × 147 mm.
- Impostazioni di partenza: ugello 0,4 mm, PETG nero, layer 0,20 mm, 5 pareti, 6 strati superiori/inferiori, gyroid 20%, brim **massimo 2 mm**. Includendo 2 mm per lato, l’ingombro è **254 × 173 mm**. Controllare eventuali zone escluse del proprio piatto; non aumentare il brim al valore 8 mm dei vecchi progetti.
- Nessuno slicing o collaudo di stampa è dichiarato per questa revisione. Risliciare con il proprio profilo, verificando ponti delle griglie e stabilità dei fermi. Le mesh sono state verificate chiuse, prive di triangoli degeneri e con un solo componente connesso per pezzo.

Il bordo uniforme scende a 14 mm. I fissaggi sono stati riposizionati per lasciare libera la sede del vetro; non è una riduzione in scala della V4. L’interasse parete diventa 190 mm. L’apertura schermo resta 222 × 141 mm: verificarne l’allineamento con l’area attiva reale.

Il volume ridotto rende più delicata la disposizione di caricatore, presa e connettori: la loro compatibilità fisica non è stata misurata. La riduzione non permette di sovrapporre l’alimentatore al Raspberry. Prima della stampa completa verificare gli ingombri reali e i punti di contatto dei quattro pattini. L’accoppiamento fisico e la temperatura a coperchio chiuso restano da collaudare.

`cornice.scad` conserva le quote. Rigenerazione: esportare da OpenSCAD i due STL binari, eseguire `clean_mesh.py` con Blender per dissolvere gli spigoli collineari di triangolazione, quindi `build_project.py` con Python/numpy per le verifiche e i 3MF. Le anteprime derivano dagli STL effettivi; il contenuto dello schermo è illustrativo.

// Casa Control V5: profondita totale 50 mm, due soli pezzi stampati.
// Tutte le quote in mm. Hardware e ingombro alimentazione da verificare sul reale.
part="body"; // [body,back,assembly,exploded]
$fn=48;
W=250; H=169; D=50; face=4; wall=3; plate_t=3;
glass_w=239; glass_h=147; clearance=0.4;
window_w=222; window_h=141; gasket=0.8; display_t=5;
insert_d=4.2; fix_x=120; fix_y=79.2;
// Coperchio sovrapposto a filo: corpo 47 mm + piastra 3 mm = 50 mm.
plate_w=W; plate_h=H;
key_x=95; key_top_y=60; key_entry_y=key_top_y-14;
cable_w=110; cable_h=70;
// Quattro colonnine integrate nel tappo, con pattini morbidi da 2 mm.
// Appoggio nominale a z=11.2: 1.4 mm liberi sul retro display z=9.8.
pad_contact_z=face+gasket+display_t+1.4;
post_height=D-pad_contact_z;
post_x=112; post_y=48;
assert(D==50,"La profondita totale deve rimanere 50 mm");
assert((W-window_w)/2==(H-window_h)/2,"I quattro bordi visibili devono essere uguali");
assert(W+4<=256 && H+4<=256,"Fuori dal piatto 256 mm con brim 2 mm");
assert(fix_y-5.1 > glass_h/2+clearance,"Torrette dentro la sede vetro");
assert(D-plate_t-(face+gasket+30)>10,"Meno di 10 mm liberi dietro al gruppo Raspberry");

module rr(w,h,r=2){hull()for(x=[-w/2+r,w/2-r],y=[-h/2+r,h/2-r])translate([x,y])circle(r=r);}
module prism(w,h,z,r=2){linear_extrude(z)rr(w,h,r);}
module keyhole(h){
 translate([0,key_entry_y,-0.1])cylinder(d=9.5,h=h+0.2);
 translate([0,0,-0.1])linear_extrude(h+0.2)hull(){
  translate([0,key_entry_y])circle(d=4.5);
  translate([0,key_top_y])circle(d=4.5);
 }
}
module body(){
 difference(){
  union(){
   difference(){prism(W,H,face,2);translate([0,0,-0.1])prism(window_w,window_h,face+0.2,1.5);}
   translate([0,0,face-0.1])difference(){
    prism(W,H,D-plate_t-face+0.1,2);
    translate([0,0,-0.1])prism(W-2*wall,H-2*wall,D-face+0.3,1);
   }
   // Sede vetro 239.8 x 147.8; il bordo esterno resta simmetrico.
   translate([0,0,face-0.1])difference(){
    prism(glass_w+4,glass_h+4,4.1,3.8);
    translate([0,0,-0.1])prism(glass_w+2*clearance,glass_h+2*clearance,4.3,2.4);
   }
   // Quattro attacchi per il tappo: nessuna vite sul fronte o sui lati.
   for(x=[-fix_x,fix_x],y=[-fix_y,fix_y])translate([x,y,face-0.1])prism(9,10.2,D-plate_t-face+0.1,1.3);
  }
  for(x=[-fix_x,fix_x],y=[-fix_y,fix_y])translate([x,y,D-plate_t-5.5])cylinder(d=insert_d,h=5.7);
  // Ingresso sotto / uscita sopra. Ponti stampabili da 4 mm.
  for(x=[-105:10:105],y=[-H/2,H/2])translate([x,y,28])cube([4,10,24],center=true);
 }
}
module back(){
 difference(){
  union(){
   prism(plate_w,plate_h,plate_t,2);
   // Asole a serratura integrate e rinforzate a 6 mm.
   for(x=[-key_x,key_x])translate([x,(key_top_y+key_entry_y)/2,plate_t-0.1])prism(20,31,3.1,3);
   // Fermi display integrati: sostituiscono le traverse separate della V3.
   for(x=[-post_x,post_x],y=[-post_y,post_y])translate([x,y,plate_t-0.1])cylinder(d1=14,d2=10,h=post_height-plate_t+0.1);
  }
  // Finestra ampia tipo 503 per il solo cavo: non una sede elettrica normalizzata.
  translate([0,0,-0.1])prism(cable_w,cable_h,plate_t+0.2,4);
  for(x=[-key_x,key_x])translate([x,0,0])keyhole(6);
  for(x=[-fix_x,fix_x],y=[-fix_y,fix_y])translate([x,y,0]){
   translate([0,0,-0.1])cylinder(d=3.4,h=plate_t+0.2);
   translate([0,0,-0.1])cylinder(d1=7,d2=3.4,h=1.9);
  }
  // Griglia posteriore alta e bassa, lontana dalle asole strutturali.
  for(y=[-72,72],x=[-60:10:60])translate([x,y,-0.1])prism(4,16,plate_t+0.2,1.8);
  // Due passaggi a fascetta per l'alimentatore chiuso, nella fascia laterale.
  for(y=[-16,16]){
   for(x=[-108,-62])translate([x,y,-0.1])prism(3.4,14,plate_t+0.2,1.5);
   // Recesso esterno: una fascetta sottile non aggiunge spessore alla cornice.
   translate([-85,y,-0.1])prism(52,14,1.3,1);
  }
  // Punti fermacavo sotto la finestra, per un'ansa interna non in trazione.
  for(x=[-35,-27,27,35])translate([x,-44,-0.1])prism(3,10,plate_t+0.2,1);
 }
}
module assembly(explode=0){
 color([0.025,0.027,0.03])body();
 color([0.04,0.06,0.08,0.5])translate([0,0,face+gasket+explode/3])prism(glass_w,glass_h,display_t,2);
 color([0.08,0.09,0.1])translate([0,0,D+explode])rotate([0,180,0])back();
}
if(part=="body")body();else if(part=="back")back();else if(part=="assembly")assembly();else if(part=="exploded")assembly(45);

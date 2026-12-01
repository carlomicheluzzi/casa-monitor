// Casa Control / Cornice quadro V1. Quote in mm. PROTOTIPO DA VERIFICARE.
// Display: disegno ufficiale Waveshare 10_1dp-caplcd.pdf, vetro 239 x 147.
// Stampa corpo con fronte sul piatto; fondo con lato parete sul piatto.
// part: body, back, rail, fit_coupon, keyhole_coupon, assembly, exploded
part = "body"; // [body,back,rail,fit_coupon,keyhole_coupon,assembly,exploded]
$fn = 40;
W=300; H=210; D=56; face=4; wall=3;
glass_w=239; glass_h=147; clearance=0.4;
window_w=234; window_h=142;
insert_d=4.2; // Adattare al proprio inserto M3, verificare col provino!
rail_z=11.5;
plate_t=4; plate_w=W-2*wall-0.8; plate_h=H-2*wall-0.8;
fix_x=W/2-12; fix_y=H/2-13;
key_x=111; key_entry_y=53; key_top_y=67;
assert(W>=294 && W<=309 && H>=196 && H<=304,"Quote fuori dai limiti meccanici o dal piatto H2D con brim 8 mm");
assert(D>=56 && D<=80,"Verificare il nuovo spessore rispetto a display, cooler e cavi");

module rr(w,h,r=2){
    hull() for(x=[-w/2+r,w/2-r],y=[-h/2+r,h/2-r])translate([x,y])circle(r=r);
}
module prism(w,h,z,r=2){linear_extrude(z)rr(w,h,r);}
module bore(d,h,z=0){translate([0,0,z])cylinder(d=d,h=h);}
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
                prism(W,H,D-face+0.1,2);
                translate([0,0,-0.1])prism(W-2*wall,H-2*wall,D-face+0.3,1);
            }
            // Collare di centraggio: tolleranza 0.4 mm per lato.
            translate([0,0,face-0.1])difference(){
                prism(glass_w+4,glass_h+4,4.1,3.8);
                translate([0,0,-0.1])prism(glass_w+2*clearance,glass_h+2*clearance,4.3,2.4);
            }
            // Quattro torrette per le traverse fermavetro.
            for(x=[-128,128],y=[-68,68])translate([x,y,face-0.1])cylinder(d=12,h=rail_z-face+0.1);
            // Quattro blocchi solidi collegati alla parete per il fondo.
            for(x=[-fix_x,fix_x],y=[-fix_y,fix_y])translate([x,y,face-0.1])linear_extrude(D-plate_t-face+0.1)rr(24,18,3);
        }
        for(x=[-128,128],y=[-68,68])translate([x,y,rail_z-5.5])cylinder(d=insert_d,h=5.7);
        for(x=[-fix_x,fix_x],y=[-fix_y,fix_y])translate([x,y,D-plate_t-5.5])cylinder(d=insert_d,h=5.7);
        // Fessure di ventilazione inferiori e superiori; ponti di soli 4 mm.
        for(x=[-95:10:95],y=[-H/2,H/2])translate([x,y,38])cube([4,10,18],center=true);
    }
}
module back(){
    difference(){
        union(){
            prism(plate_w,plate_h,plate_t,1.5);
            // Rinforzi asole; la testa della vite passa dal foro grande in basso.
            for(x=[-key_x,key_x])translate([x,60,plate_t-0.1])prism(20,31,2.1,3);
            // Pi 5 ruotato di 90 gradi: schema fori 49 x 58 mm.
            // Vista da dietro: USB/Ethernet verso il basso, Raspberry a destra.
            for(x=[68.5,117.5],y=[-19,39])translate([x,y,plate_t-0.1])cylinder(d=9,h=8.1);
        }
        // Finestra verso scatola/presa murale: 92 x 70, vista posteriore sinistra.
        translate([-80,0,-0.1])prism(92,70,plate_t+0.2,5);
        for(x=[-key_x,key_x])translate([x,0,0])keyhole(6);
        for(x=[-fix_x,fix_x],y=[-fix_y,fix_y])translate([x,y,0]){
            bore(3.4,plate_t+0.2,-0.1);
            translate([0,0,-0.1])cylinder(d1=7,d2=3.4,h=1.9);
        }
        for(x=[68.5,117.5],y=[-19,39])translate([x,y,0]){
            bore(2.7,12.2,-0.1);
            translate([0,0,-0.1])cylinder(d1=5.6,d2=2.7,h=1.55);
        }
        for(x=[-12:10:48])translate([x,0,-0.1])prism(4,60,plate_t+0.2,1.8);
        // Micro-punti per fascette di fermacavo, lontani dalla scheda.
        for(y=[-57,57],x=[-36,-28])translate([x,y,-0.1])prism(3,8,plate_t+0.2,1);
    }
}
module rail(){
    difference(){
        prism(270,12,3,3);
        for(x=[-128,128])translate([x,0,-0.1])cylinder(d=3.4,h=3.2);
    }
}
module fit_coupon(){
    translate([-100,-54,0])intersection(){body();translate([100,54,0])cube([40,36,14]);}
}
module keyhole_coupon(){
    difference(){
        prism(36,42,6,3);
        translate([0,-60,0])keyhole(6);
    }
}
module assembly(explode=0){
    color([0.025,0.027,0.03])body();
    color([0.08,0.09,0.1,0.65])translate([0,0,4.8+explode*0.25])prism(glass_w,glass_h,4.8,2);
    for(y=[-68,68])color([0.12,0.13,0.14])translate([0,y,rail_z+explode*0.6])rail();
    color([0.09,0.1,0.11])translate([0,0,D+explode])rotate([0,180,0])back();
}
if(part=="body")body();
else if(part=="back")back();
else if(part=="rail")rail();
else if(part=="fit_coupon")fit_coupon();
else if(part=="keyhole_coupon")keyhole_coupon();
else if(part=="assembly")assembly();
else if(part=="exploded")assembly(45);

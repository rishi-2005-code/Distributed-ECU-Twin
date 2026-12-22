// NeuroTwin Industrial Intelligence • bench gateway link, mm
part="assembly";
$fn=40;
module pcbMounts(){
    for (x=[20,88], y=[14,42]) translate([x,y,0]) children();
}
module coverMounts(){
    for (x=[7,101], y=[7,49]) translate([x,y,0]) children();
}
module shell(){
    difference(){
        union(){
            difference(){
                cube([108,56,36]);
                translate([2.5,2.5,3]) cube([103,51,34]);
            }
            pcbMounts() cylinder(d=7,h=10);
            coverMounts() cylinder(d=10,h=36);
        }
        pcbMounts() translate([0,0,-1]) cylinder(d=3.4,h=12);
        coverMounts() translate([0,0,-1]) cylinder(d=3.4,h=38);
        // Open slots for low-voltage cable exits. Require separate strain relief.
        for(x=[-1,104]) translate([x,21,17]) cube([5,14,20]);
    }
}
module lid(){
    difference(){
        cube([108,56,3]);
        coverMounts() translate([0,0,-1]) cylinder(d=3.4,h=5);
    }
}
if(part=="base") shell();
if(part=="lid") lid();
if(part=="assembly"){
    color("#274355") shell();
    color("#208674") translate([16,10,10]) cube([76,36,1.6]);
    color("#c2e2db",0.45) translate([0,0,36]) lid();
}

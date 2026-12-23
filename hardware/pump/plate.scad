// Carrier dry mounting plate. M3 clearance, 8 mm stand-offs and slotted mounting ears.
$fn=48;
module pillars(d,h) {
  for (x=[4,100]) for (y=[4,51]) translate([x,y,0]) cylinder(h=h,d=d);
}
difference(){
  union() {
    translate([-10,-2,0]) cube([124,59,3]);
    pillars(7,11);
  }
  translate([0,0,-1]) pillars(3.4,14);
  for(x=[-5,109]) hull() for(y=[22,33])
    translate([x,y,-1]) cylinder(d=4.5,h=6);
}

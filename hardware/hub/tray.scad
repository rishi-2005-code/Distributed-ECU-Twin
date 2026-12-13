// Open-top passive breakout carrier, dimensions in mm. No insulation rating.
$fn=64;
module carrier() {
  difference() {
    union() {
      cube([72,36,2.5]);
      difference() {
        cube([72,36,11]);
        translate([2,2,2]) cube([68,32,10]);
      }
      for(x=[7,65], y=[7,29]) translate([x,y,2]) cylinder(h=4,d=7);
    }
    for(x=[7,65], y=[7,29]) translate([x,y,-1]) cylinder(h=8,d=3.4);
    for(x=[14,25,36,47]) translate([x-4,-1,6]) cube([8,4,6]);
  }
}
carrier();

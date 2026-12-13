// Recorder bench concept in mm. Origin at lower left, z0 plate underside.
// The electronic and motor envelopes in the assembly are for clearance review only.
part="assembly";
$fn=48;
module hole(x,y,d,h=12){
  translate([x,y,-1]) cylinder(d=d,h=h+2);
}
module lid_mounts(){
  for(x=[126,226], y=[32,108]) hole(x,y,3.4);
}
module bracket_mounts(){
  for(y=[61,79]) hole(173,y,2.6);
}
module base(){
  difference(){
    cube([240,140,4]);
    for(x=[7,233],y=[7,133]) hole(x,y,3.4);
    for(x=[20,88],y=[86,114]) hole(x,y,3.4);
    for(x=[30,69],y=[31,65]) translate([x-2.5,y-1.5,-1]) cube([5,3,6]);
    lid_mounts();
    bracket_mounts();
    hole(150,94,12);
    // Flat location for a rigid, insulated accelerometer carrier.
    for(x=[166,186]) hole(x,94,2.4);
  }
}
module riser(){
  translate([-169,-55,0]) difference(){
    translate([169,55,0]) cube([8,30,6]);
    bracket_mounts();
  }
}
module cover(){
  translate([-120,-20,0]) difference(){
    union(){
      translate([134,20,0]) cube([84,100,52]);
      for(x=[120,217]) translate([x,20,0]) cube([15,100,4]);
    }
    translate([137,23,-1]) cube([78,94,50]);
    lid_mounts();
  }
}
module preview(){
  color("#d9dee5") base();
  color("#147364") translate([16,82,12]) cube([76,36,1.6]);
  color("#23384d") translate([20,35,9]) cube([58,26,2]);
  color("#35737a") translate([163,88,8]) cube([26,12,1.6]);
  color("#657986") translate([169,55,4]) riser();
  color("#929fa7") translate([146,65,10]) cube([32,10,12]);
  color("#dfab42") translate([169,65,10]) cube([9,10,12]);
  color("#697984") translate([178,70,16]) rotate([0,90,0]) cylinder(d=3,h=9);
  color([.2,.55,.8,.18]) translate([120,20,4]) cover();
}
if(part=="base") base();
else if(part=="riser") riser();
else if(part=="cover") cover();
else if(part=="drill") projection(cut=false) base();
else if(part=="assembly") preview();
else assert(false,"Unknown part");

module test;
  reg clk=0, reset=1, sample_valid=0, ready=0;
  reg [15:0] adc=0;
  wire valid, overrun;
  wire [15:0] data;
  wire [47:0] stamp;
  acquisition dut(clk,reset,sample_valid,adc,ready,valid,overrun,data,stamp);
  always #5 clk=~clk;
  task check(input bit v,input bit o,input integer d,input integer t);
    begin
      @(negedge clk);
      if (valid!==v || overrun!==o || data!==d || stamp!==t) $fatal(1,"acquisition mismatch");
    end
  endtask
  initial begin
    check(0,0,0,0);
    reset=0; sample_valid=1; adc=7; check(1,0,7,0);
    ready=1; adc=8; check(1,0,8,1);
    sample_valid=0; ready=0; check(1,0,8,1);
    sample_valid=1; adc=9; check(1,1,8,1);
    ready=1; sample_valid=0; check(0,1,8,1);
    sample_valid=1; adc=10; check(1,1,10,5);
    reset=1; check(0,0,0,0);
    $display("PASS capture, stall, overrun, replacement, reset");
    $finish;
  end
endmodule

// Single clock, synchronous active-high reset. ADC has no back-pressure.
// Keep the pending sample stable and latch overrun if a new sample is lost.
module acquisition(
  input wire clk, reset, sample_valid,
  input wire [15:0] adc,
  input wire ready,
  output reg valid, overrun,
  output reg [15:0] data,
  output reg [47:0] stamp
);
  reg [47:0] ticks;
  always @(posedge clk) begin
    if (reset) begin
      ticks <= 0; stamp <= 0; data <= 0; overrun <= 0; valid <= 0;
    end else begin
      ticks <= ticks + 1;
      if (sample_valid && (ready || !valid)) begin
        stamp <= ticks;
        data <= adc;
        valid <= 1;
      end else if (sample_valid) overrun <= 1;
      else if (ready) valid <= 0;
    end
  end
endmodule

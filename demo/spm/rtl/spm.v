// spm: signed serial-parallel multiplier (8x8 -> 16 bit).
// Handshake: pulse start for one cycle with a/b valid; done pulses when product is valid.
module spm #(parameter WIDTH = 8) (
    input  wire                       clk,
    input  wire                       rst_n,
    input  wire                       start,
    input  wire signed [WIDTH-1:0]    a,
    input  wire signed [WIDTH-1:0]    b,
    output reg  signed [2*WIDTH-1:0]  product,
    output reg                        done,
    output reg                        busy
);
    reg  [2*WIDTH:0]   multiplicand;
    reg  [WIDTH:0]     multiplier;
    reg  [2*WIDTH:0]   accumulator;
    reg  [WIDTH:0]     count;
    reg                sign;

    wire signed [WIDTH:0] a_ext = {{1{a[WIDTH-1]}}, a};
    wire signed [WIDTH:0] b_ext = {{1{b[WIDTH-1]}}, b};
    wire [WIDTH:0] abs_a = a_ext[WIDTH] ? (~a_ext + 1'b1) : a_ext;
    wire [WIDTH:0] abs_b = b_ext[WIDTH] ? (~b_ext + 1'b1) : b_ext;
    wire signed [2*WIDTH-1:0] acc_value = accumulator[2*WIDTH-1:0];

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            product      <= {2*WIDTH{1'b0}};
            done         <= 1'b0;
            busy         <= 1'b0;
            multiplicand <= {(2*WIDTH+1){1'b0}};
            multiplier   <= {(WIDTH+1){1'b0}};
            accumulator  <= {(2*WIDTH+1){1'b0}};
            count        <= {(WIDTH+1){1'b0}};
            sign         <= 1'b0;
        end else begin
            done <= 1'b0;
            if (start && !busy) begin
                multiplicand <= {{WIDTH{1'b0}}, abs_a};
                multiplier   <= abs_b;
                accumulator  <= {(2*WIDTH+1){1'b0}};
                count        <= {(WIDTH+1){1'b0}};
                sign         <= a[WIDTH-1] ^ b[WIDTH-1];
                busy         <= 1'b1;
            end else if (busy) begin
                if (count < WIDTH) begin
                    if (multiplier[0]) begin
                        accumulator <= accumulator + multiplicand;
                    end
                    multiplier   <= multiplier >> 1;
                    multiplicand <= multiplicand << 1;
                    count        <= count + 1'b1;
                end else begin
                    product <= sign ? (~acc_value + 1'b1) : acc_value;
                    busy    <= 1'b0;
                    done    <= 1'b1;
                end
            end
        end
    end
endmodule

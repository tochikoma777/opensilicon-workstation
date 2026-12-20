module osw_fifo #(
    parameter WIDTH = 8,
    parameter DEPTH = 8,
    parameter ADDR_WIDTH = 3
) (
    input wire clk,
    input wire resetn,
    input wire push,
    input wire pop,
    input wire [WIDTH-1:0] din,
    output wire [WIDTH-1:0] dout,
    output reg [ADDR_WIDTH:0] count,
    output wire full,
    output wire empty
);
    localparam [ADDR_WIDTH:0] DEPTH_VALUE = DEPTH;
    localparam [ADDR_WIDTH:0] COUNT_ONE = {{ADDR_WIDTH{1'b0}}, 1'b1};
    localparam [ADDR_WIDTH-1:0] PTR_ONE = {{(ADDR_WIDTH-1){1'b0}}, 1'b1};

    reg [WIDTH-1:0] memory [0:DEPTH-1];
    reg [ADDR_WIDTH-1:0] write_ptr;
    reg [ADDR_WIDTH-1:0] read_ptr;

    wire do_push = push && !full;
    wire do_pop = pop && !empty;

    assign dout = memory[read_ptr];
    assign full = (count == DEPTH_VALUE);
    assign empty = (count == 0);

    always @(posedge clk) begin
        if (!resetn) begin
            write_ptr <= 0;
            read_ptr <= 0;
            count <= 0;
        end else begin
            if (do_push) begin
                memory[write_ptr] <= din;
                write_ptr <= write_ptr + PTR_ONE;
            end
            if (do_pop) begin
                read_ptr <= read_ptr + PTR_ONE;
            end
            case ({do_push, do_pop})
                2'b10: count <= count + COUNT_ONE;
                2'b01: count <= count - COUNT_ONE;
                default: count <= count;
            endcase
        end
    end
endmodule

module uart_top (
    input wire clk,
    input wire resetn,
    input wire psel,
    input wire penable,
    input wire pwrite,
    input wire [5:0] paddr,
    input wire [31:0] pwdata,
    output reg [31:0] prdata,
    output wire pready,
    output wire pslverr,
    input wire rx,
    output wire tx
);
    localparam [3:0] ADDR_CTRL = 4'd0;
    localparam [3:0] ADDR_STATUS = 4'd1;
    localparam [3:0] ADDR_BAUD = 4'd2;
    localparam [3:0] ADDR_TXDATA = 4'd3;
    localparam [3:0] ADDR_RXDATA = 4'd4;
    localparam [3:0] ADDR_FIFO_LEVEL = 4'd5;

    reg [1:0] ctrl_reg;
    reg [15:0] baud_reg;

    wire [3:0] word_addr = paddr[5:2];
    wire apb_write = psel && penable && pwrite;
    wire apb_read = psel && penable && !pwrite;

    wire [15:0] baud_div = (baud_reg == 16'd0) ? 16'd434 : baud_reg;
    wire [7:0] tx_fifo_data;
    wire [7:0] rx_fifo_data;
    wire [3:0] tx_count;
    wire [3:0] rx_count;
    wire tx_full;
    wire tx_empty;
    wire rx_full;
    wire rx_empty;
    wire tx_busy;
    wire rx_valid;
    wire [7:0] rx_data;

    wire tx_start = ctrl_reg[0] && !tx_empty && !tx_busy;
    wire tx_push = apb_write && (word_addr == ADDR_TXDATA);
    wire rx_push = rx_valid && ctrl_reg[1] && !rx_full;
    wire rx_pop = apb_read && (word_addr == ADDR_RXDATA) && !rx_empty;

    assign pready = 1'b1;
    assign pslverr = 1'b0;

    osw_fifo #(
        .WIDTH(8),
        .DEPTH(8),
        .ADDR_WIDTH(3)
    ) tx_fifo (
        .clk(clk),
        .resetn(resetn),
        .push(tx_push),
        .pop(tx_start),
        .din(pwdata[7:0]),
        .dout(tx_fifo_data),
        .count(tx_count),
        .full(tx_full),
        .empty(tx_empty)
    );

    osw_uart_tx tx_engine (
        .clk(clk),
        .resetn(resetn),
        .start(tx_start),
        .data(tx_fifo_data),
        .baud_div(baud_div),
        .busy(tx_busy),
        .tx(tx)
    );

    wire rx_pin = ctrl_reg[1] ? rx : 1'b1;

    osw_uart_rx rx_engine (
        .clk(clk),
        .resetn(resetn),
        .rx(rx_pin),
        .baud_div(baud_div),
        .rx_valid(rx_valid),
        .rx_data(rx_data)
    );

    osw_fifo #(
        .WIDTH(8),
        .DEPTH(8),
        .ADDR_WIDTH(3)
    ) rx_fifo (
        .clk(clk),
        .resetn(resetn),
        .push(rx_push),
        .pop(rx_pop),
        .din(rx_data),
        .dout(rx_fifo_data),
        .count(rx_count),
        .full(rx_full),
        .empty(rx_empty)
    );

    always @(posedge clk) begin
        if (!resetn) begin
            ctrl_reg <= 2'b00;
            baud_reg <= 16'd434;
        end else if (apb_write) begin
            case (word_addr)
                ADDR_CTRL: ctrl_reg <= pwdata[1:0];
                ADDR_BAUD: baud_reg <= pwdata[15:0];
                default: ;
            endcase
        end
    end

    always @(*) begin
        prdata = 32'h0000_0000;
        case (word_addr)
            ADDR_CTRL: prdata = {30'd0, ctrl_reg};
            ADDR_STATUS: prdata = {27'd0, tx_busy, rx_full, rx_empty, tx_full, tx_empty};
            ADDR_BAUD: prdata = {16'd0, baud_reg};
            ADDR_TXDATA: prdata = 32'h0000_0000;
            ADDR_RXDATA: prdata = {24'd0, rx_fifo_data};
            ADDR_FIFO_LEVEL: prdata = {24'd0, rx_count, tx_count};
            default: prdata = 32'h0000_0000;
        endcase
    end

    wire _unused_ok = &{1'b0, pwdata[31:16], paddr[1:0]};
endmodule

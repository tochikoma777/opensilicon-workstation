module osw_uart_rx (
    input wire clk,
    input wire resetn,
    input wire rx,
    input wire [15:0] baud_div,
    output reg rx_valid,
    output reg [7:0] rx_data
);
    localparam [1:0] STATE_IDLE = 2'd0;
    localparam [1:0] STATE_START = 2'd1;
    localparam [1:0] STATE_DATA = 2'd2;
    localparam [1:0] STATE_STOP = 2'd3;

    reg rx_meta;
    reg rx_sync;
    reg [1:0] state;
    reg [15:0] div_count;
    reg [2:0] bit_index;
    reg [7:0] shift_reg;

    wire [15:0] eff_div = (baud_div == 16'd0) ? 16'd1 : baud_div;
    wire [15:0] full_reload = eff_div - 16'd1;
    wire [15:0] half_reload = eff_div >> 1;

    always @(posedge clk) begin
        if (!resetn) begin
            rx_meta <= 1'b1;
            rx_sync <= 1'b1;
            state <= STATE_IDLE;
            div_count <= 16'd0;
            bit_index <= 3'd0;
            shift_reg <= 8'd0;
            rx_valid <= 1'b0;
            rx_data <= 8'd0;
        end else begin
            rx_meta <= rx;
            rx_sync <= rx_meta;
            rx_valid <= 1'b0;
            case (state)
                STATE_IDLE: begin
                    if (!rx_sync) begin
                        state <= STATE_START;
                        div_count <= half_reload;
                    end
                end
                STATE_START: begin
                    if (div_count == 16'd0) begin
                        if (!rx_sync) begin
                            state <= STATE_DATA;
                            div_count <= full_reload;
                            bit_index <= 3'd0;
                        end else begin
                            state <= STATE_IDLE;
                        end
                    end else begin
                        div_count <= div_count - 16'd1;
                    end
                end
                STATE_DATA: begin
                    if (div_count == 16'd0) begin
                        shift_reg[bit_index] <= rx_sync;
                        if (bit_index == 3'd7) begin
                            state <= STATE_STOP;
                            div_count <= full_reload;
                        end else begin
                            bit_index <= bit_index + 3'd1;
                            div_count <= full_reload;
                        end
                    end else begin
                        div_count <= div_count - 16'd1;
                    end
                end
                STATE_STOP: begin
                    if (div_count == 16'd0) begin
                        if (rx_sync) begin
                            rx_data <= shift_reg;
                            rx_valid <= 1'b1;
                        end
                        state <= STATE_IDLE;
                    end else begin
                        div_count <= div_count - 16'd1;
                    end
                end
                default: state <= STATE_IDLE;
            endcase
        end
    end
endmodule

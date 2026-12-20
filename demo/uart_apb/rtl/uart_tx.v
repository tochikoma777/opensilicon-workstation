module osw_uart_tx (
    input wire clk,
    input wire resetn,
    input wire start,
    input wire [7:0] data,
    input wire [15:0] baud_div,
    output reg busy,
    output wire tx
);
    reg [15:0] div_count;
    reg [3:0] bit_index;
    reg [9:0] shift_reg;

    wire [15:0] eff_div = (baud_div == 16'd0) ? 16'd1 : baud_div;
    wire [15:0] baud_reload = eff_div - 16'd1;

    assign tx = busy ? shift_reg[0] : 1'b1;

    always @(posedge clk) begin
        if (!resetn) begin
            busy <= 1'b0;
            div_count <= 16'd0;
            bit_index <= 4'd0;
            shift_reg <= 10'h3ff;
        end else if (!busy) begin
            if (start) begin
                shift_reg <= {1'b1, data, 1'b0};
                bit_index <= 4'd0;
                div_count <= baud_reload;
                busy <= 1'b1;
            end
        end else begin
            if (div_count == 16'd0) begin
                div_count <= baud_reload;
                if (bit_index == 4'd9) begin
                    busy <= 1'b0;
                end else begin
                    shift_reg <= {1'b0, shift_reg[9:1]};
                    bit_index <= bit_index + 4'd1;
                end
            end else begin
                div_count <= div_count - 16'd1;
            end
        end
    end
endmodule

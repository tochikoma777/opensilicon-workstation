`timescale 1ns/1ps
module tb_uart;
    reg clk = 1'b0;
    always #10 clk = ~clk;

    reg resetn = 1'b0;
    reg psel = 1'b0;
    reg penable = 1'b0;
    reg pwrite = 1'b0;
    reg [5:0] paddr = 6'd0;
    reg [31:0] pwdata = 32'd0;
    wire [31:0] prdata;
    wire pready;
    wire pslverr;
    wire tx;
    wire rx = tx;

    uart_top dut (
        .clk(clk),
        .resetn(resetn),
        .psel(psel),
        .penable(penable),
        .pwrite(pwrite),
        .paddr(paddr),
        .pwdata(pwdata),
        .prdata(prdata),
        .pready(pready),
        .pslverr(pslverr),
        .rx(rx),
        .tx(tx)
    );

    integer errors = 0;
    reg [31:0] read_value;

    task apb_write;
        input [5:0] addr;
        input [31:0] value;
        begin
            @(negedge clk);
            psel = 1'b1;
            penable = 1'b0;
            pwrite = 1'b1;
            paddr = addr;
            pwdata = value;
            @(negedge clk);
            penable = 1'b1;
            @(negedge clk);
            psel = 1'b0;
            penable = 1'b0;
            pwrite = 1'b0;
        end
    endtask

    task apb_read;
        input [5:0] addr;
        output [31:0] value;
        begin
            @(negedge clk);
            psel = 1'b1;
            penable = 1'b0;
            pwrite = 1'b0;
            paddr = addr;
            @(negedge clk);
            penable = 1'b1;
            @(posedge clk);
            value = prdata;
            @(negedge clk);
            psel = 1'b0;
            penable = 1'b0;
        end
    endtask

    task expect_value;
        input [31:0] actual;
        input [31:0] expected;
        input [8*32-1:0] label;
        begin
            if (actual !== expected) begin
                $display("FAIL %0s expected=%0d actual=%0d", label, expected, actual);
                errors = errors + 1;
            end else begin
                $display("PASS %0s value=%0d", label, actual);
            end
        end
    endtask

    initial begin
        $dumpfile("/work/sim/tb_uart.vcd");
        $dumpvars(0, dut);
        repeat (5) @(negedge clk);
        resetn = 1'b1;
        repeat (5) @(negedge clk);

        if (pready !== 1'b1 || pslverr !== 1'b0) begin
            $display("FAIL APB control signals");
            errors = errors + 1;
        end

        apb_read(6'h08, read_value);
        expect_value(read_value, 32'd434, "BAUD reset value");

        apb_write(6'h08, 32'd434);
        apb_read(6'h08, read_value);
        expect_value(read_value, 32'd434, "BAUD readback");

        apb_write(6'h00, 32'd3);
        apb_read(6'h00, read_value);
        expect_value(read_value, 32'd3, "CTRL readback");

        apb_read(6'h04, read_value);
        expect_value(read_value & 32'h5, 32'h5, "STATUS tx_empty/rx_empty");

        apb_write(6'h0C, 32'h0000_0055);
        repeat (12000) @(posedge clk);

        apb_read(6'h14, read_value);
        expect_value(read_value[3:0], 32'd0, "TX FIFO drained");
        expect_value(read_value[7:4], 32'd1, "RX FIFO has byte");

        apb_read(6'h10, read_value);
        expect_value(read_value[7:0], 32'h55, "UART loopback data");

        apb_read(6'h14, read_value);
        expect_value(read_value[7:4], 32'd0, "RX FIFO popped");

        apb_read(6'h04, read_value);
        expect_value(read_value & 32'h5, 32'h5, "STATUS after transfer");

        apb_write(6'h00, 32'd0);
        apb_read(6'h00, read_value);
        expect_value(read_value, 32'd0, "CTRL disabled");

        if (errors == 0) begin
            $display("SIM PASS errors=0");
        end else begin
            $display("SIM FAIL errors=%0d", errors);
            $fatal(1);
        end
        $finish;
    end
endmodule

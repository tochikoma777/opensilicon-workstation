`timescale 1ns/1ps
module tb_spm;
    reg clk = 0;
    reg rst_n = 0;
    reg start = 0;
    reg signed [7:0] a = 0;
    reg signed [7:0] b = 0;
    wire signed [15:0] product;
    wire done;
    wire busy;
    integer errors = 0;
    integer i;

    spm #(.WIDTH(8)) dut (
        .clk(clk), .rst_n(rst_n), .start(start),
        .a(a), .b(b), .product(product), .done(done), .busy(busy)
    );

    always #5 clk = ~clk;

    task automatic check_mul(input signed [7:0] x, input signed [7:0] y);
    integer exp;
    begin
        exp = x * y;
        @(negedge clk);
        a = x; b = y; start = 1;
        @(negedge clk);
        start = 0;
        wait (done === 1'b1);
        if (product !== exp[15:0]) begin
            $display("FAIL %0d * %0d = %0d expected %0d", x, y, product, exp);
            errors = errors + 1;
        end
        @(negedge clk);
    end
    endtask

    initial begin
        rst_n = 0;
        repeat (3) @(negedge clk);
        rst_n = 1;
        check_mul(8'sd3, 8'sd5);
        check_mul(-8'sd3, 8'sd5);
        check_mul(8'sd3, -8'sd5);
        check_mul(-8'sd3, -8'sd5);
        check_mul(8'sd127, 8'sd127);
        check_mul(-8'sd128, 8'sd127);
        check_mul(8'sd0, -8'sd128);
        check_mul(-8'sd128, -8'sd128);
        for (i = 0; i < 16; i = i + 1) begin
            check_mul($signed(i - 8), $signed(8'((i * 7) % 16 - 8)));
        end
        if (errors == 0) $display("SIM PASS errors=0");
        else $display("SIM FAIL errors=%0d", errors);
        $finish;
    end
endmodule

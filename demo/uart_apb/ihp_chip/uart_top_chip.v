// Generated full-chip pad wrapper for IHP SG13G2 (uart_apb).
`default_nettype none
module uart_top_chip (
`ifdef USE_POWER_PINS
    inout wire IOVDD,
    inout wire IOVSS,
    inout wire VDD,
    inout wire VSS,
`endif
    inout wire clk_PAD,
    inout wire rst_n_PAD,
    inout wire psel_PAD,
    inout wire penable_PAD,
    inout wire pwrite_PAD,
    inout wire [5:0] paddr_PAD,
    inout wire [31:0] pwdata_PAD,
    inout wire rx_PAD,
    inout wire [31:0] prdata_PAD,
    inout wire pready_PAD,
    inout wire pslverr_PAD,
    inout wire tx_PAD
);
    wire clk_PAD2CORE;
    wire resetn_PAD2CORE;
    wire psel_PAD2CORE;
    wire penable_PAD2CORE;
    wire pwrite_PAD2CORE;
    wire paddr_0_PAD2CORE;
    wire paddr_1_PAD2CORE;
    wire paddr_2_PAD2CORE;
    wire paddr_3_PAD2CORE;
    wire paddr_4_PAD2CORE;
    wire paddr_5_PAD2CORE;
    wire pwdata_0_PAD2CORE;
    wire pwdata_1_PAD2CORE;
    wire pwdata_2_PAD2CORE;
    wire pwdata_3_PAD2CORE;
    wire pwdata_4_PAD2CORE;
    wire pwdata_5_PAD2CORE;
    wire pwdata_6_PAD2CORE;
    wire pwdata_7_PAD2CORE;
    wire pwdata_8_PAD2CORE;
    wire pwdata_9_PAD2CORE;
    wire pwdata_10_PAD2CORE;
    wire pwdata_11_PAD2CORE;
    wire pwdata_12_PAD2CORE;
    wire pwdata_13_PAD2CORE;
    wire pwdata_14_PAD2CORE;
    wire pwdata_15_PAD2CORE;
    wire pwdata_16_PAD2CORE;
    wire pwdata_17_PAD2CORE;
    wire pwdata_18_PAD2CORE;
    wire pwdata_19_PAD2CORE;
    wire pwdata_20_PAD2CORE;
    wire pwdata_21_PAD2CORE;
    wire pwdata_22_PAD2CORE;
    wire pwdata_23_PAD2CORE;
    wire pwdata_24_PAD2CORE;
    wire pwdata_25_PAD2CORE;
    wire pwdata_26_PAD2CORE;
    wire pwdata_27_PAD2CORE;
    wire pwdata_28_PAD2CORE;
    wire pwdata_29_PAD2CORE;
    wire pwdata_30_PAD2CORE;
    wire pwdata_31_PAD2CORE;
    wire rx_PAD2CORE;
    wire prdata_0_CORE2PAD;
    wire prdata_1_CORE2PAD;
    wire prdata_2_CORE2PAD;
    wire prdata_3_CORE2PAD;
    wire prdata_4_CORE2PAD;
    wire prdata_5_CORE2PAD;
    wire prdata_6_CORE2PAD;
    wire prdata_7_CORE2PAD;
    wire prdata_8_CORE2PAD;
    wire prdata_9_CORE2PAD;
    wire prdata_10_CORE2PAD;
    wire prdata_11_CORE2PAD;
    wire prdata_12_CORE2PAD;
    wire prdata_13_CORE2PAD;
    wire prdata_14_CORE2PAD;
    wire prdata_15_CORE2PAD;
    wire prdata_16_CORE2PAD;
    wire prdata_17_CORE2PAD;
    wire prdata_18_CORE2PAD;
    wire prdata_19_CORE2PAD;
    wire prdata_20_CORE2PAD;
    wire prdata_21_CORE2PAD;
    wire prdata_22_CORE2PAD;
    wire prdata_23_CORE2PAD;
    wire prdata_24_CORE2PAD;
    wire prdata_25_CORE2PAD;
    wire prdata_26_CORE2PAD;
    wire prdata_27_CORE2PAD;
    wire prdata_28_CORE2PAD;
    wire prdata_29_CORE2PAD;
    wire prdata_30_CORE2PAD;
    wire prdata_31_CORE2PAD;
    wire pready_CORE2PAD;
    wire pslverr_CORE2PAD;
    wire tx_CORE2PAD;

    (* keep *) sg13g2_IOPadIOVdd iovdd_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS)
        `endif
    );
    (* keep *) sg13g2_IOPadIOVss iovss_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS)
        `endif
    );
    (* keep *) sg13g2_IOPadVdd vdd_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS)
        `endif
    );
    (* keep *) sg13g2_IOPadVss vss_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS)
        `endif
    );
    (* keep *) sg13g2_IOPadIn clk_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (clk_PAD2CORE),
        .pad (clk_PAD)
    );
    (* keep *) sg13g2_IOPadIn rst_n_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (resetn_PAD2CORE),
        .pad (rst_n_PAD)
    );
    (* keep *) sg13g2_IOPadIn psel_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (psel_PAD2CORE),
        .pad (psel_PAD)
    );
    (* keep *) sg13g2_IOPadIn penable_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (penable_PAD2CORE),
        .pad (penable_PAD)
    );
    (* keep *) sg13g2_IOPadIn pwrite_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwrite_PAD2CORE),
        .pad (pwrite_PAD)
    );
    (* keep *) sg13g2_IOPadIn paddr0_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (paddr_0_PAD2CORE),
        .pad (paddr_PAD[0])
    );
    (* keep *) sg13g2_IOPadIn paddr1_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (paddr_1_PAD2CORE),
        .pad (paddr_PAD[1])
    );
    (* keep *) sg13g2_IOPadIn paddr2_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (paddr_2_PAD2CORE),
        .pad (paddr_PAD[2])
    );
    (* keep *) sg13g2_IOPadIn paddr3_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (paddr_3_PAD2CORE),
        .pad (paddr_PAD[3])
    );
    (* keep *) sg13g2_IOPadIn paddr4_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (paddr_4_PAD2CORE),
        .pad (paddr_PAD[4])
    );
    (* keep *) sg13g2_IOPadIn paddr5_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (paddr_5_PAD2CORE),
        .pad (paddr_PAD[5])
    );
    (* keep *) sg13g2_IOPadIn pwdata0_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_0_PAD2CORE),
        .pad (pwdata_PAD[0])
    );
    (* keep *) sg13g2_IOPadIn pwdata1_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_1_PAD2CORE),
        .pad (pwdata_PAD[1])
    );
    (* keep *) sg13g2_IOPadIn pwdata2_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_2_PAD2CORE),
        .pad (pwdata_PAD[2])
    );
    (* keep *) sg13g2_IOPadIn pwdata3_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_3_PAD2CORE),
        .pad (pwdata_PAD[3])
    );
    (* keep *) sg13g2_IOPadIn pwdata4_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_4_PAD2CORE),
        .pad (pwdata_PAD[4])
    );
    (* keep *) sg13g2_IOPadIn pwdata5_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_5_PAD2CORE),
        .pad (pwdata_PAD[5])
    );
    (* keep *) sg13g2_IOPadIn pwdata6_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_6_PAD2CORE),
        .pad (pwdata_PAD[6])
    );
    (* keep *) sg13g2_IOPadIn pwdata7_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_7_PAD2CORE),
        .pad (pwdata_PAD[7])
    );
    (* keep *) sg13g2_IOPadIn pwdata8_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_8_PAD2CORE),
        .pad (pwdata_PAD[8])
    );
    (* keep *) sg13g2_IOPadIn pwdata9_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_9_PAD2CORE),
        .pad (pwdata_PAD[9])
    );
    (* keep *) sg13g2_IOPadIn pwdata10_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_10_PAD2CORE),
        .pad (pwdata_PAD[10])
    );
    (* keep *) sg13g2_IOPadIn pwdata11_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_11_PAD2CORE),
        .pad (pwdata_PAD[11])
    );
    (* keep *) sg13g2_IOPadIn pwdata12_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_12_PAD2CORE),
        .pad (pwdata_PAD[12])
    );
    (* keep *) sg13g2_IOPadIn pwdata13_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_13_PAD2CORE),
        .pad (pwdata_PAD[13])
    );
    (* keep *) sg13g2_IOPadIn pwdata14_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_14_PAD2CORE),
        .pad (pwdata_PAD[14])
    );
    (* keep *) sg13g2_IOPadIn pwdata15_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_15_PAD2CORE),
        .pad (pwdata_PAD[15])
    );
    (* keep *) sg13g2_IOPadIn pwdata16_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_16_PAD2CORE),
        .pad (pwdata_PAD[16])
    );
    (* keep *) sg13g2_IOPadIn pwdata17_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_17_PAD2CORE),
        .pad (pwdata_PAD[17])
    );
    (* keep *) sg13g2_IOPadIn pwdata18_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_18_PAD2CORE),
        .pad (pwdata_PAD[18])
    );
    (* keep *) sg13g2_IOPadIn pwdata19_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_19_PAD2CORE),
        .pad (pwdata_PAD[19])
    );
    (* keep *) sg13g2_IOPadIn pwdata20_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_20_PAD2CORE),
        .pad (pwdata_PAD[20])
    );
    (* keep *) sg13g2_IOPadIn pwdata21_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_21_PAD2CORE),
        .pad (pwdata_PAD[21])
    );
    (* keep *) sg13g2_IOPadIn pwdata22_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_22_PAD2CORE),
        .pad (pwdata_PAD[22])
    );
    (* keep *) sg13g2_IOPadIn pwdata23_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_23_PAD2CORE),
        .pad (pwdata_PAD[23])
    );
    (* keep *) sg13g2_IOPadIn pwdata24_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_24_PAD2CORE),
        .pad (pwdata_PAD[24])
    );
    (* keep *) sg13g2_IOPadIn pwdata25_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_25_PAD2CORE),
        .pad (pwdata_PAD[25])
    );
    (* keep *) sg13g2_IOPadIn pwdata26_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_26_PAD2CORE),
        .pad (pwdata_PAD[26])
    );
    (* keep *) sg13g2_IOPadIn pwdata27_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_27_PAD2CORE),
        .pad (pwdata_PAD[27])
    );
    (* keep *) sg13g2_IOPadIn pwdata28_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_28_PAD2CORE),
        .pad (pwdata_PAD[28])
    );
    (* keep *) sg13g2_IOPadIn pwdata29_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_29_PAD2CORE),
        .pad (pwdata_PAD[29])
    );
    (* keep *) sg13g2_IOPadIn pwdata30_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_30_PAD2CORE),
        .pad (pwdata_PAD[30])
    );
    (* keep *) sg13g2_IOPadIn pwdata31_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (pwdata_31_PAD2CORE),
        .pad (pwdata_PAD[31])
    );
    (* keep *) sg13g2_IOPadIn rx_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .p2c (rx_PAD2CORE),
        .pad (rx_PAD)
    );
    (* keep *) sg13g2_IOPadOut4mA prdata0_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_0_CORE2PAD),
        .pad (prdata_PAD[0])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata1_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_1_CORE2PAD),
        .pad (prdata_PAD[1])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata2_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_2_CORE2PAD),
        .pad (prdata_PAD[2])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata3_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_3_CORE2PAD),
        .pad (prdata_PAD[3])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata4_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_4_CORE2PAD),
        .pad (prdata_PAD[4])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata5_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_5_CORE2PAD),
        .pad (prdata_PAD[5])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata6_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_6_CORE2PAD),
        .pad (prdata_PAD[6])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata7_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_7_CORE2PAD),
        .pad (prdata_PAD[7])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata8_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_8_CORE2PAD),
        .pad (prdata_PAD[8])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata9_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_9_CORE2PAD),
        .pad (prdata_PAD[9])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata10_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_10_CORE2PAD),
        .pad (prdata_PAD[10])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata11_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_11_CORE2PAD),
        .pad (prdata_PAD[11])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata12_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_12_CORE2PAD),
        .pad (prdata_PAD[12])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata13_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_13_CORE2PAD),
        .pad (prdata_PAD[13])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata14_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_14_CORE2PAD),
        .pad (prdata_PAD[14])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata15_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_15_CORE2PAD),
        .pad (prdata_PAD[15])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata16_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_16_CORE2PAD),
        .pad (prdata_PAD[16])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata17_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_17_CORE2PAD),
        .pad (prdata_PAD[17])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata18_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_18_CORE2PAD),
        .pad (prdata_PAD[18])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata19_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_19_CORE2PAD),
        .pad (prdata_PAD[19])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata20_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_20_CORE2PAD),
        .pad (prdata_PAD[20])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata21_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_21_CORE2PAD),
        .pad (prdata_PAD[21])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata22_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_22_CORE2PAD),
        .pad (prdata_PAD[22])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata23_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_23_CORE2PAD),
        .pad (prdata_PAD[23])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata24_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_24_CORE2PAD),
        .pad (prdata_PAD[24])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata25_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_25_CORE2PAD),
        .pad (prdata_PAD[25])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata26_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_26_CORE2PAD),
        .pad (prdata_PAD[26])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata27_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_27_CORE2PAD),
        .pad (prdata_PAD[27])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata28_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_28_CORE2PAD),
        .pad (prdata_PAD[28])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata29_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_29_CORE2PAD),
        .pad (prdata_PAD[29])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata30_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_30_CORE2PAD),
        .pad (prdata_PAD[30])
    );
    (* keep *) sg13g2_IOPadOut4mA prdata31_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (prdata_31_CORE2PAD),
        .pad (prdata_PAD[31])
    );
    (* keep *) sg13g2_IOPadOut4mA pready_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (pready_CORE2PAD),
        .pad (pready_PAD)
    );
    (* keep *) sg13g2_IOPadOut4mA pslverr_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (pslverr_CORE2PAD),
        .pad (pslverr_PAD)
    );
    (* keep *) sg13g2_IOPadOut4mA tx_pad (
        `ifdef USE_POWER_PINS
        .iovdd (IOVDD), .iovss (IOVSS), .vdd (VDD), .vss (VSS),
        `endif
        .c2p (tx_CORE2PAD),
        .pad (tx_PAD)
    );

    (* keep *) uart_top u_core (
        .clk (clk_PAD2CORE),
        .resetn (resetn_PAD2CORE),
        .psel (psel_PAD2CORE),
        .penable (penable_PAD2CORE),
        .pwrite (pwrite_PAD2CORE),
        .paddr ({paddr_5_PAD2CORE, paddr_4_PAD2CORE, paddr_3_PAD2CORE, paddr_2_PAD2CORE, paddr_1_PAD2CORE, paddr_0_PAD2CORE}),
        .pwdata ({pwdata_31_PAD2CORE, pwdata_30_PAD2CORE, pwdata_29_PAD2CORE, pwdata_28_PAD2CORE, pwdata_27_PAD2CORE, pwdata_26_PAD2CORE, pwdata_25_PAD2CORE, pwdata_24_PAD2CORE, pwdata_23_PAD2CORE, pwdata_22_PAD2CORE, pwdata_21_PAD2CORE, pwdata_20_PAD2CORE, pwdata_19_PAD2CORE, pwdata_18_PAD2CORE, pwdata_17_PAD2CORE, pwdata_16_PAD2CORE, pwdata_15_PAD2CORE, pwdata_14_PAD2CORE, pwdata_13_PAD2CORE, pwdata_12_PAD2CORE, pwdata_11_PAD2CORE, pwdata_10_PAD2CORE, pwdata_9_PAD2CORE, pwdata_8_PAD2CORE, pwdata_7_PAD2CORE, pwdata_6_PAD2CORE, pwdata_5_PAD2CORE, pwdata_4_PAD2CORE, pwdata_3_PAD2CORE, pwdata_2_PAD2CORE, pwdata_1_PAD2CORE, pwdata_0_PAD2CORE}),
        .prdata ({prdata_31_CORE2PAD, prdata_30_CORE2PAD, prdata_29_CORE2PAD, prdata_28_CORE2PAD, prdata_27_CORE2PAD, prdata_26_CORE2PAD, prdata_25_CORE2PAD, prdata_24_CORE2PAD, prdata_23_CORE2PAD, prdata_22_CORE2PAD, prdata_21_CORE2PAD, prdata_20_CORE2PAD, prdata_19_CORE2PAD, prdata_18_CORE2PAD, prdata_17_CORE2PAD, prdata_16_CORE2PAD, prdata_15_CORE2PAD, prdata_14_CORE2PAD, prdata_13_CORE2PAD, prdata_12_CORE2PAD, prdata_11_CORE2PAD, prdata_10_CORE2PAD, prdata_9_CORE2PAD, prdata_8_CORE2PAD, prdata_7_CORE2PAD, prdata_6_CORE2PAD, prdata_5_CORE2PAD, prdata_4_CORE2PAD, prdata_3_CORE2PAD, prdata_2_CORE2PAD, prdata_1_CORE2PAD, prdata_0_CORE2PAD}),
        .pready (pready_CORE2PAD),
        .pslverr (pslverr_CORE2PAD),
        .rx (rx_PAD2CORE),
        .tx (tx_CORE2PAD)
    );
endmodule
`default_nettype wire

// Synthesis blackbox stubs for the sky130_fd_io pad macros used by the
// Sky130A full-chip wrapper.  The physical LEF/GDS data comes from the locked
// Sky130A PDK; these stubs keep the pad instances as blackboxes for Yosys.
`default_nettype none
(* blackbox *)
module sky130_ef_io__gpiov2_pad (
    input OUT, input OE_N, input HLD_H_N, input ENABLE_H, input ENABLE_INP_H,
    input ENABLE_VDDA_H, input ENABLE_VDDIO, input ENABLE_VSWITCH_H,
    input INP_DIS, input IB_MODE_SEL, input VTRIP_SEL, input SLOW,
    input HLD_OVR, input ANALOG_EN, input ANALOG_SEL, input ANALOG_POL,
    input [2:0] DM,
    output IN, output IN_H, output TIE_HI_ESD, output TIE_LO_ESD,
    inout PAD, inout PAD_A_NOESD_H, inout PAD_A_ESD_0_H, inout PAD_A_ESD_1_H,
    inout AMUXBUS_A, inout AMUXBUS_B, inout VDDIO, inout VDDIO_Q, inout VDDA,
    inout VCCD, inout VSWITCH, inout VCCHIB, inout VSSA, inout VSSD,
    inout VSSIO_Q, inout VSSIO
);
endmodule

(* blackbox *)
module sky130_ef_io__vccd_lvc_pad (
    inout AMUXBUS_A, inout AMUXBUS_B, inout DRN_LVC1, inout DRN_LVC2,
    inout SRC_BDY_LVC1, inout SRC_BDY_LVC2, inout BDY2_B2B, inout VSSA,
    inout VDDA, inout VSWITCH, inout VDDIO_Q, inout VCCHIB, inout VDDIO,
    inout VCCD, inout VCCD_PAD, inout VSSIO, inout VSSD, inout VSSIO_Q
);
endmodule

(* blackbox *)
module sky130_ef_io__vssd_lvc_pad (
    inout AMUXBUS_A, inout AMUXBUS_B, inout DRN_LVC1, inout DRN_LVC2,
    inout SRC_BDY_LVC1, inout SRC_BDY_LVC2, inout BDY2_B2B, inout VSSA,
    inout VDDA, inout VSWITCH, inout VDDIO_Q, inout VCCHIB, inout VDDIO,
    inout VCCD, inout VSSIO, inout VSSD, inout VSSD_PAD, inout VSSIO_Q
);
endmodule

(* blackbox *)
module sky130_ef_io__vddio_lvc_pad (
    inout AMUXBUS_A, inout AMUXBUS_B, inout DRN_LVC1, inout DRN_LVC2,
    inout SRC_BDY_LVC1, inout SRC_BDY_LVC2, inout BDY2_B2B, inout VSSA,
    inout VDDA, inout VSWITCH, inout VDDIO_Q, inout VCCHIB, inout VDDIO,
    inout VDDIO_PAD, inout VCCD, inout VSSIO, inout VSSD, inout VSSIO_Q
);
endmodule

(* blackbox *)
module sky130_ef_io__vssio_lvc_pad (
    inout AMUXBUS_A, inout AMUXBUS_B, inout DRN_LVC1, inout DRN_LVC2,
    inout SRC_BDY_LVC1, inout SRC_BDY_LVC2, inout BDY2_B2B, inout VSSA,
    inout VDDA, inout VSWITCH, inout VDDIO_Q, inout VCCHIB, inout VDDIO,
    inout VCCD, inout VSSIO, inout VSSIO_PAD, inout VSSD, inout VSSIO_Q
);
endmodule
`default_nettype wire

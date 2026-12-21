current_design $::env(DESIGN_NAME)
set_units -time ns
create_clock [get_pins clk_pad/p2c] -name clk_PAD -period $::env(CLOCK_PERIOD)
set_propagated_clock [all_clocks]
set_input_delay 4.0 -clock clk_PAD [get_ports {rst_n_PAD psel_PAD penable_PAD pwrite_PAD paddr_PAD[*] pwdata_PAD[*] rx_PAD}]
set_output_delay 4.0 -clock clk_PAD [get_ports {prdata_PAD[*] pready_PAD pslverr_PAD tx_PAD}]
set_load [expr $::env(OUTPUT_CAP_LOAD) / 1000.0] [all_outputs]
set_clock_uncertainty $::env(CLOCK_UNCERTAINTY_CONSTRAINT) [all_clocks]
set_clock_transition $::env(CLOCK_TRANSITION_CONSTRAINT) [all_clocks]
set_timing_derate -early [expr 1-[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]
set_timing_derate -late [expr 1+[expr $::env(TIME_DERATING_CONSTRAINT) / 100]]

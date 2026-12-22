# spm（Signed Serial-Parallel Multiplier）

- 8×8 有符号整数乘法器（16 位有符号结果），`start/done/busy` 握手。
- 用途：V9 `spm × 3 PDK` 交叉签核自验的固定输入设计（SKY130A / GF180MCU / IHP SG13G2）。
- 本设计为本项目自建自验样例，不引用外部“三 PDK 全清”既成结论。
- 测试：`iverilog -g2012 -o sim/tb_spm.vvp tb/tb_spm.v rtl/spm.v && vvp sim/tb_spm.vvp`，期望 `SIM PASS errors=0`。

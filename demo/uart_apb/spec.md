# uart_apb M0 手工规格

来源：主依据 `原始需求-版本2.md` §7.3。M0 不使用 Agent 生成或改写本规格与参考 RTL。

## 固定接口与行为

- 顶层：`uart_top`，APB 从设备接口（`psel/penable/pwrite/paddr/pwdata/prdata/pready/pslverr`）+ UART RX/TX。
- 模块分解：`osw_fifo`（`rtl/fifo.v`）、`osw_uart_tx`（`rtl/uart_tx.v`）、`osw_uart_rx`（`rtl/uart_rx.v`）、`uart_top`（`rtl/uart_top.v`，内含寄存器块/地址译码）。
- 时钟：50 MHz（周期 20 ns）；串口格式：8N1；目标波特率：115200。
- 默认波特率分频值：434。
- APB 为 32-bit 字访问、`pready=1`、`pslverr=0`，`paddr[5:2]` 选寄存器。

## 寄存器映射（字偏移）

| 偏移 | 名称 | 读 | 写 | 复位值 |
|---|---|---|---|---|
| `0x00` | `CTRL` | `[0]` TX enable，`[1]` RX enable | 写 `[1:0]` | `2'b00` |
| `0x04` | `STATUS` | `[0]` tx_empty，`[1]` tx_full，`[2]` rx_empty，`[3]` rx_full，`[4]` tx_busy | — | 读态 |
| `0x08` | `BAUD` | `[15:0]` 波特分频；0 按 434 处理 | 写 `[15:0]` | `16'd434` |
| `0x0C` | `TXDATA` | 0 | 写 `[7:0]` 推入 TX FIFO（满则忽略） | — |
| `0x10` | `RXDATA` | `[7:0]` 读取并弹出 RX FIFO（空则不复位） | — | — |
| `0x14` | `FIFO_LEVEL` | `[3:0]` tx_count，`[7:4]` rx_count | — | 0 |

TX FIFO 与 RX FIFO 深度均为 8、宽度 8 bit。TX 在 `CTRL[0]=1` 且 FIFO 非空时发送起始位、8 数据位（LSB first）、停止位；RX 以 2FF 同步器去亚稳态，在起始位中点确认并在每位中点采样，停止位有效后推入 RX FIFO。

必测边界：复位、APB 读写、FIFO 空/满与溢出、RX/TX 回环及波特率配置。

## 参考实现与流程输入

- RTL：`rtl/fifo.v`、`rtl/uart_tx.v`、`rtl/uart_rx.v`、`rtl/uart_top.v`。
- LibreLane 配置：`config.yaml`（SKY130A、`sky130_fd_sc_hd`、20 ns 时钟、Classic flow）。

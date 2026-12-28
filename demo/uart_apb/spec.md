# uart_apb M0 手工规格

来源：主依据 `原始需求-版本2.md` §7.3。本规格为 `demo/uart_apb` 的派生/演示规格，不改写原始需求只读件；M0 不使用 Agent 生成或改写参考 RTL。本版按真实 `SpecReview` 发现的歧义与缺项补齐了可判定行为。

## 固定接口与行为

- 顶层：`uart_top`，完整端口：
  - 时钟/复位：`clk`、`resetn`（同步低有效）
  - APB 从设备：`psel`、`penable`、`pwrite`、`paddr[5:0]`、`pwdata[31:0]`、`prdata[31:0]`（输出）、`pready`（输出）、`pslverr`（输出）
  - UART：`rx`（输入）、`tx`（输出）
- 模块分解：`osw_fifo`（`rtl/fifo.v`）、`osw_uart_tx`（`rtl/uart_tx.v`）、`osw_uart_rx`（`rtl/uart_rx.v`）、`uart_top`（`rtl/uart_top.v`，内含寄存器块/地址译码）。
- 时钟：50 MHz（周期 20 ns）；串口格式：8N1（空闲高电平；1 个起始位=0，8 个数据位 LSB first，1 个停止位=1）；目标波特率：115200。
- 波特率分频语义：`BAUD` 表示每 bit 的时钟周期数（16-bit 无符号）。有效分频值 `eff_div = (BAUD == 0) ? 434 : BAUD`。50 MHz / 434 ≈ 115207.4 baud（相对 115200 约 +0.006%）；50 MHz / 115200 = 434.027…，默认取整为 434。
- 复位：`resetn` 同步低有效——仅在 `posedge clk` 采样；时钟沿 `resetn=0` 时进入复位状态，下一个 `resetn=1` 的时钟沿后正常工作。
- APB 为 32-bit 字访问、`pready=1`、`pslverr=0`，`word_addr=paddr[5:2]` 选寄存器。

### 复位值（`resetn=0` 的时钟沿之后）

| 项 | 复位值 |
|---|---|
| `CTRL` | `2'b00`（TX/RX 均禁用） |
| `BAUD` | `16'd434`（读回 434） |
| `STATUS` | `32'h0000_0005`（`tx_empty=1`、`rx_empty=1`，`tx_full=0`、`rx_full=0`、`tx_busy=0`） |
| `TXDATA` | 读恒为 0 |
| `RXDATA` | RX FIFO 为空，空读返回存储未初始化值（不确定，不保证为 0） |
| `FIFO_LEVEL` | `32'h0000_0000`（tx_count=0、rx_count=0） |
| TX FIFO / RX FIFO | `count=0`、读写指针归零；存储阵列不复位 |
| TX 引擎 | `busy=0`，`tx` 输出空闲高电平 1 |
| RX 引擎 | `state=IDLE`、`rx_valid=0`、同步器 `rx_meta=1`、`rx_sync=1`、`rx_data=0` |
| `pready` / `pslverr` | 组合恒为 `1` / `0`（与复位无关） |

## 寄存器映射（32-bit 字偏移）

| 偏移 | 名称 | 读 | 写 | 复位值 / 读回 |
|---|---|---|---|---|
| `0x00` | `CTRL` | `[1:0]={rx_enable, tx_enable}`，`[31:2]=0` | 写 `pwdata[1:0]`，高位忽略 | `2'b00` |
| `0x04` | `STATUS` | `[0]` tx_empty，`[1]` tx_full，`[2]` rx_empty，`[3]` rx_full，`[4]` tx_busy；`[31:5]=0` | 写忽略（只读） | `32'h0000_0005` |
| `0x08` | `BAUD` | `[15:0]` 波特分频，`[31:16]=0` | 写 `pwdata[15:0]` | `16'd434`；写 0 后读回 0 |
| `0x0C` | `TXDATA` | 读恒为 `32'h0000_0000` | 写 `pwdata[7:0]` 推入 TX FIFO；满则忽略 | 无（读 0） |
| `0x10` | `RXDATA` | `[7:0]` 为 RX FIFO 队首，`[31:8]=0`；非空读取并弹出一项；空读不弹出、指针与计数不变，返回值不确定（见复位值） | 写忽略（只读） | 空时不确定 |
| `0x14` | `FIFO_LEVEL` | `[3:0]` tx_count，`[7:4]` rx_count，`[31:8]=0` | 写忽略（只读） | `32'h0000_0000` |

### APB 访问协议边界

- `pready` 恒为 `1`，`pslverr` 恒为 `0`；单周期完成，不产生错误响应。
- 地址译码使用 `word_addr = paddr[5:2]`；`paddr[1:0]` 被忽略（按字对齐）。
- 写操作在 `psel=1 && penable=1 && pwrite=1` 的 `posedge clk` 生效（`pwdata[31:16]` 不使用）；setup 阶段（`psel=1, penable=0`）与空闲态不产生写副作用。
- 读数据 `prdata` 由 `word_addr` 组合给出，在访问阶段（`psel=1, penable=1, pwrite=0`）有效；读取 `RXDATA` 的弹出副作用仅在访问阶段的 `posedge clk` 发生，且仅在 `!rx_empty` 时弹出。
- 未映射字偏移（`word_addr` 为 `6..15`）读返回 `32'h0000_0000`，写忽略，`pslverr` 仍为 0，无任何副作用。
- 对只读寄存器（`STATUS`、`RXDATA`、`FIFO_LEVEL`）的写被忽略；读 `CTRL`/`STATUS`/`BAUD`/`TXDATA`/`FIFO_LEVEL` 无副作用（`RXDATA` 非空读会弹出）。
- 寄存器位宽：`CTRL[1:0]`（bit0=TX enable，bit1=RX enable）、`BAUD[15:0]`、`TXDATA[7:0]`、`RXDATA[7:0]`、`STATUS[4:0]`、`FIFO_LEVEL[3:0]/[7:4]`。

### TX 行为

- 发送条件：`CTRL[0]=1 && !tx_empty && !tx_busy` 时，在时钟上升沿从 TX FIFO 弹出队首字节并启动一帧（10 bit：起始位 0 + 8 数据位 LSB first + 停止位 1）。
- 每 bit 持续 `eff_div` 个时钟周期；停止位发送完成后 `tx_busy` 拉低，`tx` 回到空闲高电平（非发送时 `tx=1`）。
- 帧一旦启动必须完整发送 10 bit；帧中途清零 `CTRL[0]` 不中止当前帧，只阻止后续帧启动；已入 FIFO 的未发送字节保留，重新置 `CTRL[0]=1` 后继续发送。
- 连续发送：前帧 `tx_busy` 拉低后的下一拍才允许启动下一帧，因此相邻帧之间至少间隔 1 个空闲高电平时钟周期（停止位延长 1 拍）。
- `STATUS.tx_busy` 仅表示移位发送进行中（起始位到停止位完成），不含「FIFO 非空待发送」；`tx_empty`/`tx_full` 由 TX FIFO 计数（0/8）决定。
- `TXDATA` 写入在 TX FIFO 满（count=8）时被忽略：不改变 count、写指针与 FIFO 内容。

### RX 行为

- 仅当 `CTRL[1]=1` 时接收；`CTRL[1]=0` 时接收端输入被强制为高电平（1），不会检测起始位。
- `rx` 先经 2FF 同步器（`rx_meta` → `rx_sync`，复位为 1）；同步后的 `rx_sync` 为低电平（0）时在 IDLE 检测起始位。
- 不使用过采样（无 16x），直接用 `eff_div` 做位定时：起始位检测后等待半个位周期（`eff_div >> 1` 计数）确认 `rx_sync` 仍为 0，否则判定伪起始并回 IDLE；确认后按每 `eff_div` 个周期在每位中点采样：8 个数据位 LSB first 采样入 `shift_reg[0..7]`，随后在停止位中点采样 `rx_sync`。
- 停止位采样为 1 时接收成功，输出一次单周期 `rx_valid` 脉冲，并在 `CTRL[1]=1 && !rx_full` 时推入 RX FIFO；停止位采样为 0 或 RX FIFO 满时该字节被丢弃，不产生状态标志。无论成功或丢弃，采样后状态机回到 IDLE，可检测下一帧起始位。
- 无帧错误/噪声/溢出状态位：`STATUS` 仅定义 `[4:0]` 五位，不包含错误标志；无多数表决/噪声滤波（每 bit 仅中点单次采样）。

### FIFO 行为（TX/RX 共用 `osw_fifo`）

- TX FIFO 与 RX FIFO 深度均为 8、宽度 8 bit，`count` 为 4 bit（0..8），计数在 push/pop 生效的时钟上升沿更新。
- `push` 在满（`count==8`）时被忽略（不改 count/写指针/内容）；`pop` 在空（`count==0`）时被忽略（不改 count/读指针）。
- 同一拍同时 push 和 pop 且 FIFO 非满非空时：读写指针都前进、count 保持不变；`dout` 在弹出前给出当前队首。满时 push 被忽略故净为 pop（count-1）；空时 pop 被忽略故净为 push（count+1）。
- RX 推入条件为 `rx_valid && CTRL[1] && !rx_full`；RX FIFO 满时新到达字节直接丢弃（无溢出标志）。
- `RXDATA` 空读不弹出、不改变 count/读指针；`FIFO_LEVEL` 实时反映 `tx_count` 与 `rx_count`。

必测边界：复位、APB 读写（含未映射地址、只读寄存器写、BAUD 写 0 读回）、FIFO 空/满与溢出、同时读写、RX 空读、TX/RX 回环及波特率配置、CTRL 中途关闭后的 TX 帧完成行为。

## 参考实现与流程输入

- RTL：`rtl/fifo.v`、`rtl/uart_tx.v`、`rtl/uart_rx.v`、`rtl/uart_top.v`。
- LibreLane 配置：`config.yaml`（SKY130A、`sky130_fd_sc_hd`、20 ns 时钟、Classic flow）。

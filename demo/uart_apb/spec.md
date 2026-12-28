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
- 位定时计数器口径：TX/RX 的每 bit 时长均为 `eff_div` 个时钟。TX 位计数器在启动或 bit 切换时载入 `eff_div - 1`，倒数到 0 的时钟沿切换（每 bit 恰 `eff_div` 拍）。RX 起始位确认计数器载入 `half_reload = eff_div >> 1`（向下取整），数据/停止位计数器载入 `full_reload = eff_div - 1`，均在倒数到 0 的时钟沿采样（载入值 N 后经过 N+1 拍采样，相邻数据位采样间隔 `eff_div` 拍）。`BAUD` 允许写 1/2 等小分频（`eff_div >= 1`）：`eff_div=1` 时 `half_reload=0`、`full_reload=0`，起始位确认在检测后 1 拍、之后每 1 拍采样；`eff_div=2` 时 `half_reload=1`。上述极小分频下计数器无下溢、RTL 行为按该公式确定，但不代表可用的实际串口波特率。
- `BAUD` 由组合逻辑实时映射为 `eff_div` 供 TX/RX 定时使用；若在一帧进行中改写 `BAUD`，当前正在倒数的分频计数器保持原值减到 0，随后下一次重装（下一位或下一状态）改用新 `eff_div`（不回溯改写已载入的计数器，不锁存整帧旧分频）。
- 复位：`resetn` 同步低有效——仅在 `posedge clk` 采样；时钟沿 `resetn=0` 时进入复位状态，下一个 `resetn=1` 的时钟沿后正常工作。
- APB 为 32-bit 字访问、`pready=1`、`pslverr=0`，`word_addr=paddr[5:2]` 选寄存器。

### 复位值（`resetn=0` 的时钟沿之后）

| 项 | 复位值 |
|---|---|
| `CTRL` | `2'b00`（TX/RX 均禁用） |
| `BAUD` | `16'd434`（读回 434） |
| `STATUS` | `32'h0000_0005`（`tx_empty=1`、`rx_empty=1`，`tx_full=0`、`rx_full=0`、`tx_busy=0`） |
| `TXDATA` | 读恒为 0 |
| `RXDATA` | RX FIFO 为空；空读 `[31:8]` 恒为 0，`[7:0]` 返回存储未初始化值（不确定，不保证为 0） |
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
| `0x10` | `RXDATA` | `[31:8]` 恒为 0，`[7:0]` 为 RX FIFO 队首；非空读取并弹出一项；空读不弹出、指针与计数不变，`[7:0]` 为未初始化存储值（不确定，不保证为 0） | 写忽略（只读） | 空时 `[31:8]=0`、`[7:0]` 不确定 |
| `0x14` | `FIFO_LEVEL` | `[3:0]` tx_count，`[7:4]` rx_count，`[31:8]=0` | 写忽略（只读） | `32'h0000_0000` |

### APB 访问协议边界

- `pready` 恒为 `1`，`pslverr` 恒为 `0`；单周期完成，不产生错误响应。
- 地址译码使用 `word_addr = paddr[5:2]`；`paddr[1:0]` 被忽略（按字对齐）。
- 写操作在 `psel=1 && penable=1 && pwrite=1` 的 `posedge clk` 生效（`pwdata[31:16]` 不使用）；setup 阶段（`psel=1, penable=0`）与空闲态不产生写副作用。
- 读数据 `prdata` 为纯组合输出，始终按当前 `paddr[5:2]` 译码（与 `psel/penable/pwrite` 无关）：未映射偏移恒为 0；`RXDATA` 始终为当前 RX FIFO 队首低 8 位（空时为不确定存储值）；访问阶段、setup 阶段、空闲阶段与写访问期间均保持该组合值，写操作不影响读译码。在访问阶段（`psel=1, penable=1, pwrite=0`）`prdata` 被采样；读取 `RXDATA` 的弹出副作用仅在访问阶段的 `posedge clk` 发生，且仅在 `!rx_empty` 时弹出。
- 未映射字偏移（`word_addr` 为 `6..15`）读返回 `32'h0000_0000`，写忽略，`pslverr` 仍为 0，无任何副作用。
- 对只读寄存器（`STATUS`、`RXDATA`、`FIFO_LEVEL`）的写被忽略；读 `CTRL`/`STATUS`/`BAUD`/`TXDATA`/`FIFO_LEVEL` 无副作用（`RXDATA` 非空读会弹出）。
- 寄存器位宽：`CTRL[1:0]`（bit0=TX enable，bit1=RX enable）、`BAUD[15:0]`、`TXDATA[7:0]`、`RXDATA[7:0]`、`STATUS[4:0]`、`FIFO_LEVEL[3:0]/[7:4]`。

### TX 行为

- 发送条件：`CTRL[0]=1 && !tx_empty && !tx_busy` 时，在时钟上升沿从 TX FIFO 弹出队首字节并启动一帧（10 bit：起始位 0 + 8 数据位 LSB first + 停止位 1）。
- 时序对齐：APB 写 `TXDATA` 的访问阶段时钟沿将字节推入 TX FIFO；若 TX 空闲且 `CTRL[0]=1`，则下一时钟沿 `tx_start` 成立（弹出 FIFO、载入移位寄存器、`tx_busy` 置 1、`tx` 立即输出起始位 0）——`tx_busy` 置 1、FIFO 弹出与起始位输出发生在同一时钟沿。停止位结束时 `tx_busy` 拉低与 `tx` 回到空闲高电平也在同一时钟沿。
- 每 bit 持续 `eff_div` 个时钟周期；停止位发送完成后 `tx_busy` 拉低，`tx` 回到空闲高电平（非发送时 `tx=1`）。
- 帧一旦启动必须完整发送 10 bit；帧中途清零 `CTRL[0]` 不中止当前帧，只阻止后续帧启动；已入 FIFO 的未发送字节保留，重新置 `CTRL[0]=1` 后继续发送。
- 连续发送：前帧 `tx_busy` 拉低后的下一拍才允许启动下一帧，因此相邻帧之间至少间隔 1 个空闲高电平时钟周期（停止位延长 1 拍）。
- `STATUS.tx_busy` 仅表示移位发送进行中（起始位到停止位完成），不含「FIFO 非空待发送」；`tx_empty`/`tx_full` 由 TX FIFO 计数（0/8）决定。
- `TXDATA` 写入在 TX FIFO 满（count=8）时被忽略：不改变 count、写指针与 FIFO 内容。

### RX 行为

- 仅当 `CTRL[1]=1` 时接收；`CTRL[1]=0` 时接收端输入被强制为高电平（1），不会检测起始位。
- `rx` 先经 2FF 同步器（`rx_meta` → `rx_sync`，复位为 1）；强制高电平施加在 2FF 同步器之前（`CTRL[1]=0` 时送入 `rx_meta` 的输入被置 1，`rx_meta` 下一拍变 1、`rx_sync` 再下一拍变 1；重新置 1 后同样需 2 拍同步延迟才反映 `rx`）。同步后的 `rx_sync` 为低电平（0）时在 IDLE 检测起始位。
- 不使用过采样（无 16x），直接用 `eff_div` 做位定时：起始位检测到 `rx_sync=0` 后，起始位确认计数器载入 `half_reload=eff_div>>1`，经过 `(eff_div>>1)+1` 个时钟周期在确认采样沿检查 `rx_sync`（偶数分频时比理论半位多 1 拍，奇数分频时为 (eff_div+1)/2 拍）；若 `rx_sync` 仍为 0 则进入 DATA，否则判伪起始回 IDLE。确认后按每 `eff_div` 个周期在每位中点采样：8 个数据位 LSB first 采样入 `shift_reg[0..7]`，随后在停止位中点采样 `rx_sync`。
- 停止位采样为 1 时内部 `rx_valid` 输出单周期脉冲（`rx_valid` 为模块内部信号，非顶层端口；即使 RX FIFO 满也仍产生该脉冲）；顶层仅在 `CTRL[1]=1 && !rx_full` 时把 `rx_data` 推入 RX FIFO，否则丢弃（无状态标志）。停止位采样为 0 时不产生 `rx_valid`。无论成功或丢弃，采样后状态机回到 IDLE，可检测下一帧起始位。
- 时序对齐：停止位中点采样为 1 的时钟沿更新 `rx_data` 并置起单周期 `rx_valid`；顶层在紧接着的下一个时钟沿（`rx_valid=1` 的那一拍）执行 RX FIFO 写入，同时 `rx_valid` 复位为 0；即 RX FIFO 计数在停止位采样沿之后 1 个时钟周期更新。
- 若在一次 RX 帧进行中清零 `CTRL[1]`：接收端输入立刻被强制为高电平 1（经 2FF 同步后使 `rx_sync` 趋于 1），不会检测新起始位。若清零发生在起始位确认采样沿之前且该沿 `rx_sync` 已为 1，则按伪起始回 IDLE（不进入 DATA）；若已进入 DATA/STOP（或确认沿仍采样到 0 而进入 DATA），RX 状态机不中止而继续按分频计数到停止位采样（后续位被采为 1，停止位判为有效并产生内部 `rx_valid`），但顶层推入条件含 `CTRL[1]`，故该帧不进入 RX FIFO（丢弃、无标志）；状态机回到 IDLE。重新置 `CTRL[1]=1` 后可接收新帧。
- 若帧进行中清零 `CTRL[1]` 后又在该帧结束前重新置 1：RX 状态机全程不中止，清零期间输入被强制为 1，重新置 1 后经 2FF 同步延迟 2 拍恢复反映 `rx`，且不重启当前帧；停止位采样为 1 且该时刻 `CTRL[1]=1` 且 `!rx_full` 时按前述规则推入，否则丢弃。
- 无帧错误/噪声/溢出状态位：`STATUS` 仅定义 `[4:0]` 五位，不包含错误标志；无多数表决/噪声滤波（每 bit 仅中点单次采样）。

### FIFO 行为（TX/RX 共用 `osw_fifo`）

- TX FIFO 与 RX FIFO 深度均为 8、宽度 8 bit，`count` 为 4 bit（0..8），计数在 push/pop 生效的时钟上升沿更新。
- `push` 在满（`count==8`）时被忽略（不改 count/写指针/内容）；`pop` 在空（`count==0`）时被忽略（不改 count/读指针）。
- 同一拍同时 push 和 pop 且 FIFO 非满非空时：读写指针都前进、count 保持不变；`dout` 在弹出前给出当前队首。满时 push 被忽略故净为 pop（count-1）；空时 pop 被忽略故净为 push（count+1）。
- RX 推入条件为 `rx_valid && CTRL[1] && !rx_full`；RX FIFO 满时新到达字节直接丢弃（无溢出标志）。
- `RXDATA` 空读不弹出、不改变 count/读指针；空读时 `[31:8]=0` 恒成立、`[7:0]` 为 don't-care（仿真可为 X 或任意值）：验收断言应忽略低 8 位（或仅校验 `[31:8]=0` 与无弹出/计数不变），不要求确定值。`FIFO_LEVEL` 实时反映 `tx_count` 与 `rx_count`。

必测边界：复位、APB 读写（含未映射地址、只读寄存器写、BAUD 写 0 读回）、FIFO 空/满与溢出、同时读写、RX 空读、TX/RX 回环及波特率配置、CTRL 中途关闭后的 TX 帧完成行为。

## 参考实现与流程输入

- RTL：`rtl/fifo.v`、`rtl/uart_tx.v`、`rtl/uart_rx.v`、`rtl/uart_top.v`。
- LibreLane 配置：`config.yaml`（SKY130A、`sky130_fd_sc_hd`、20 ns 时钟、Classic flow）。

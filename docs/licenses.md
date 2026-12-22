# 许可证与版本锁台账

> **文件名**：licenses.md（固定，不带版本号）
> **当前版本**：v0.4 · **对应 tag**：`v0.5.0-m4` · **生成日期**：2026-12-22
> **维护方**：Agent · **上游文档**：`docs/设计方案.md` §8 · `原始需求-版本2.md` §5
> **标注约定**：已定 · 待实测 · 已否决 · `—` 空态
> **本文档唯一回答的问题**：本项目实际启用/锁定/测试的依赖用了什么版本、什么许可证、证据在哪

工程实践口径，非法律意见。项目本体为 Apache-2.0（仓库根 `LICENSE`）。许可证白名单与机器检查见 `ci/license_whitelist.yaml`、`ci/license_check.py`。

## 1. 里程碑锁定（M0 实测）

| 组件 | 锁定值 | 官方来源 | 许可证 | LICENSE / 版本证据 |
|---|---|---|---|---|
| LibreLane | `3.0.17`，commit `64ef80802d3d189b476636d2a6b17888c03304ee` | `https://github.com/librelane/librelane` tag `3.0.17` | Apache-2.0 | 仓库 `License`（commit 内 blob `d645695673349e3947e8e5ae42332d0ac3164cd7`，SHA-256 `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30`，2026-12-20 读取）；GitHub API license 字段 `apache-2.0` |
| LibreLane 镜像 | tag `3.0.17`；index digest `sha256:24640bd645ae992fa22d4a3e18fde10d728763c78fb140184f9975aa6c7d3e5e`；linux/amd64 digest `sha256:167734dabec865e037755eb8af8d86970938c8e21e22e47eb99ac794cc13164e` | `ghcr.io/librelane/librelane:3.0.17` | 同镜像内组件 | GHCR registry manifest 实测（HTTP 200，`docker-content-digest`，linux/amd64 platform digest）；`adapters/librelane/adapter.yaml` 锁定 amd64 digest |
| Sky130A PDK | volare digest `8afc8346a57fe1ab7934ba5a6056ea8b43078e71`（2025.07.14） | `https://github.com/chipfoundry/volare/releases/tag/sky130-8afc8346a57fe1ab7934ba5a6056ea8b43078e71`；源码 open_pdks commit `8afc8346a57fe1ab7934ba5a6056ea8b43078e71` | Apache-2.0 | `open_pdks` 该 commit `LICENSE` blob `d645695673349e3947e8e5ae42332d0ac3164cd7`，SHA-256 `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30`；GitHub 源 URL `https://raw.githubusercontent.com/fossi-foundation/open-pdks/8afc8346a57fe1ab7934ba5a6056ea8b43078e71/LICENSE`；未重分发，`pdk/` 忽略入库 |
| volare | `0.20.6` | PyPI / `https://github.com/chipfoundry/volare` | Apache-2.0 | pip 元数据 `License-Expression: Apache-2.0`；GitHub API license `apache-2.0`；本地启用结果 `volare output` = `sky130 v8afc8346a57fe1ab7934ba5a6056ea8b43078e71` |
| LibreLane 工具版本清单 | asset `tool_versions.txt` SHA-256 `41ade13f64bd921504ac7c94ee85ae03f378852d9fad74714de9b5266bc9d503` | LibreLane `3.0.17` release asset | — | 记录 nix-eda/nixpkgs、iverilog、klayout、magic、netgen、openroad、opensta、verilator、yosys 等固定版本/commit |

### Sky130 PDK 归档校验

`python -m ci.fetch_pdk --pdk-root pdk` 按 GitHub release asset `digest` 字段逐个校验后解包，2026-12-20 实跑完成 7/7：

| 资产 | SHA-256 |
|---|---|
| `common.tar.zst` | `ef8f48d8bfda17087fbae77a458fdee0fe5a0f0af714d96aff730467858724e2` |
| `sky130_fd_io.tar.zst` | `7e0e617ddce036b088711c8795d5e93696a1162ae0b4655eef0a9af62de7004c` |
| `sky130_fd_pr.tar.zst` | `2f6524e790e4cbbcc09918c505eeb7b7fc0f7f87bf8b12c493b4367fca45dbf5` |
| `sky130_fd_sc_hd.tar.zst` | `c23904a5adb6f4a416591121122dbca83d826b748aca2267526691743972523a` |
| `sky130_fd_sc_hvl.tar.zst` | `90f00f8ce4e744bc3af42659dde692b00ae842201fef3d828066a22fbaba6454` |
| `sky130_ml_xx_hd.tar.zst` | `5a516082056ec3761059720f18e4e5524fce4b42ab460dab8c0cc63c617c24bd` |
| `sky130_sram_macros.tar.zst` | `4f722a4b55999aba9f51dc61adaa8da1f89ff10b0cddeb186775b0a3007cd6f7` |

解包后大小约 2.2 GB，位于本地 `pdk/`（`.gitignore` 排除）；`pdk/sky130A` 指向 `volare/sky130/versions/8afc.../sky130A`。

## 2. LibreLane 内固定工具与 copyleft 源码

版本值来自 LibreLane `3.0.17` 的 `tool_versions.txt` 实测下载。源码提供与补丁说明见 `deploy/copyleft_sources.yaml`。

| 工具 | 版本 / commit | 许可证 | 源码 / 证据 |
|---|---|---|---|
| Yosys | `0.62` | ISC | `https://github.com/YosysHQ/yosys/tree/0.62` |
| OpenROAD（含 TritonRoute/CTS） | `dcf36133a369abc8f3c5e5738cd4d82e4903c0e0` +1 patch | BSD-3-Clause | `https://github.com/The-OpenROAD-Project/OpenROAD/tree/dcf36133a369abc8f3c5e5738cd4d82e4903c0e0` |
| OpenSTA | `857316ff001b2a8dbbdc5996944d08a6d38c87ab` +2 patches | GPL-3.0-only（另商业双许可） | `https://github.com/parallaxsw/OpenSTA/tree/857316ff001b2a8dbbdc5996944d08a6d38c87ab`；copyleft 承重件，独立进程 |
| KLayout | `0.30.7` +2 patches | GPL-2.0-only（含插件例外） | `https://github.com/KLayout/klayout/tree/v0.30.7`；copyleft 承重件，独立进程 |
| Magic | `8.3.623` +1 patch | UC Berkeley 风格宽松许可，SPDX `NOASSERTION`（白名单标签 `LicenseRef-Magic-Permissive`） | `https://github.com/RTimothyEdwards/magic/tree/8.3.623` |
| Netgen | `1.5.316` | MIT | `https://github.com/RTimothyEdwards/netgen/tree/1.5.316` |
| Verilator | `v5.044` | LGPL-3.0-only 或 Artistic-2.0 双许可 | `https://github.com/verilator/verilator/tree/v5.044`；copyleft 承重件，独立进程 |
| iverilog | `db82380cecf9943fcc397818e6899b7146442127` | GPL-2.0-or-later | `https://github.com/steveicarus/iverilog/tree/db82380cecf9943fcc397818e6899b7146442127`；copyleft 承重件，独立进程 |
| Python（镜像内） | `3.13.9` +3 patches | PSF-2.0 | LibreLane `tool_versions.txt` |
| nix-eda / nixpkgs | `8f990fb77529c09e540e453cd836af9930ec58db` / `b3aad468604d3e488d627c0b43984eb60e75e782` | 见上游 | LibreLane `tool_versions.txt` |

镜像内嵌 GPL/LGPL 二进制不随本仓库分发；`deploy/copyleft_sources.yaml` 给出每个承重件的固定版本、上游源码地址与 LibreLane 固定 commit 的构建配方；修改任何 copyleft 工具时补丁必须随仓库公开并更新该清单。

## 3. Python 依赖（venv 实测，精确锁定）

`requirements.lock.txt` 保存完整锁定清单；`python -m ci.license_check --json` 实测检查 `python=33 / node=70 / eda=13`，0 违规。

| 包 | 版本 | 许可证 | 证据 |
|---|---|---|---|
| jsonschema | 4.25.1 | MIT | 安装元数据与 `dist-info/licenses/COPYING` |
| PyYAML | 6.0.2 | MIT | 安装元数据与 `dist-info/LICENSE` |
| fastapi | 0.116.1 | MIT | classifier MIT + `dist-info/licenses/LICENSE` |
| uvicorn | 0.35.0 | BSD-3-Clause | 元数据 + `dist-info/licenses/LICENSE.md` |
| httpx | 0.28.1 | BSD-3-Clause | 元数据 + `dist-info/licenses/LICENSE.md` |
| volare | 0.20.6 | Apache-2.0 | 元数据 `License-Expression` + GitHub API |
| zstandard | 0.26.0 | BSD-3-Clause | 元数据 + `dist-info/licenses/LICENSE` |
| pytest | 9.2.0 | MIT | 元数据 + `dist-info/licenses/LICENSE` |
| coverage | 7.18.0 | Apache-2.0 | 元数据 `License: Apache-2.0` + `dist-info/licenses/LICENSE.txt` |
| pydantic / pydantic-core | 2.14.4 / 2.50.5 | MIT | 元数据与随包 LICENSE |
| starlette | 0.47.3 | BSD-3-Clause | 元数据与随包 LICENSE |
| anyio / attrs / referencing / rpds-py | 4.16.0 / 26.1.0 / 0.37.0 / 2026.9.1 | MIT | 元数据与随包 LICENSE |
| jsonschema-specifications | 2025.9.1 | MIT | 元数据与随包 LICENSE |
| certifi | 2026.11.20 | MPL-2.0 | 元数据 + `dist-info/licenses/LICENSE` |
| click / httpcore / idna | 8.5.1 / 1.0.9 / 3.22 | BSD-3-Clause | 元数据与随包 LICENSE |
| h11 / annotated-types / typing-inspection | 0.16.0 / 0.8.0 / 0.4.5 | MIT | 元数据与随包 LICENSE |
| typing-extensions | 4.16.0 | PSF-2.0 | 元数据 + `dist-info/licenses/LICENSE` |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | 元数据表达式 + 双 LICENSE |
| pcpp | 1.30 | BSD-3-Clause | `LICENSE.txt` 三条款文本（元数据简写仅 `BSD`，白名单显式覆盖） |
| pluggy / iniconfig / mdurl / markdown-it-py / rich | 1.7.0 / 2.3.1 / 0.1.2 / 4.4.0 / 13.9.4 | MIT | 元数据与随包 LICENSE |
| Pygments | 2.21.0 | BSD-2-Clause | 元数据 + `dist-info/licenses/LICENSE` |

## 4. 前端依赖（`web/frontend` 实测）

`web/frontend/package-lock.json` 锁定 67 个包的版本；白名单检查遍历所有已安装包的 `package.json`。

直接依赖：React `18.3.1`（MIT）、react-dom `18.3.1`（MIT）、TypeScript `5.7.3`（Apache-2.0）、Vite `6.0.7`（MIT）、@vitejs/plugin-react `4.3.4`（MIT）、@types/react `18.3.18`（MIT）、@types/react-dom `18.3.5`（MIT）。

传递依赖许可证分布：MIT（Babel/ESBuild/Rollup/PostCSS/React 工具链等）、ISC（electron-to-chromium、lru-cache、picocolors、semver、yallist）、Apache-2.0（baseline-browser-mapping）、BSD-3-Clause（source-map-js）、CC-BY-4.0（caniuse-lite）。逐包版本与 `license` 字段可通过 `node_modules/*/package.json` 复核；不在白名单的许可证会使 `ci/license_check.py` 非零退出。

## 5. 空态与未获得

- `—`：IHP SG13G2、GF180MCU（M3/候选）；LLM 运行时依赖（M1 评测后定）；SBOM 发布文件（release 阶段生成）。
- 未获得 + 原因：镜像内每个系统包/子组件的逐文件 LICENSE 拷贝未逐项归档（原因：M0 以固定镜像 digest + `tool_versions.txt` + `deploy/copyleft_sources.yaml` 上游源码索引为准；发布前与 release SBOM 一并逐项核对）。
- 未获得 + 原因：第三方工具源代码的完整本地副本未入库（原因：GPL/LGPL 源码获取方式与固定版本已列入 `deploy/copyleft_sources.yaml`，避免将大体积源码重复纳入仓库）。

## 6. M3 SBOM 与合规矩阵（2026-12-21）

- `python -m ci.sbom` 生成 `evidence/m3/sbom.json`（osw-sbom 1.0；120 个组件，许可检查 `pass`）与 `evidence/m3/compliance-matrix.json`：四个 copyleft 承重件（OpenSTA/KLayout/iverilog/Verilator）的固定版本、上游源码地址与补丁说明齐备；E3 级许可断言明确排除出 SBOM 确定字段；四种「免费」分别声明（工具链/PDK/LLM 零费用零外联，流片通道明确不是免费）。
- IHP SG13G2：`pdk_configs/ihp_sg13g2/pdk.yaml` 已实测锁定 commit/volare digest `c4b8b4e5e7a05f375cca3815d51b3a37721fbf5c`（与 LibreLane 3.0.17 `pdk_hashes.yaml` 对齐；来源 `https://github.com/IHP-GmbH/IHP-Open-PDK`，tar.gz 346 MB，解压 ihp-sg13g2 约 322 MB 本地 `pdk/` 不入库；LICENSE Apache-2.0；子模块 pycell4klayout-api `4c463c43...`、pypreprocessor `cf1ff9ba...` 补全以支持 KLayout PCell/sealring）。`signoff_deck_inventory()` 本地实测 drc/lvs/lyp/lef/io_ring/seal_ring 齐备。
- M3 离线证据包：`ci/offline_bundle.py` 对真实 M0 证据包打包并断网校验 SHA-256 与自包含 HTML（`evidence/m3/offline-verification.json` status=pass）；OSW 应用镜像基础镜像 digest 仍 `未获得 + 原因：未发布镜像/未探测`。

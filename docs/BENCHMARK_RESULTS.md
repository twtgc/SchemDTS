# SchemDTS 基准测试与目标验收实测报告

> 本报告由 `python3 scripts/run_benchmark.py --live-validate` 自动生成，对应 [PROPOSAL.md](PROPOSAL.md) 中的 `AC-01 ~ AC-07` 目标验收表。

| 测试基准工程 | 工程规模 | 核心实测指标 | 耗时 | 验收结论 |
| :--- | :--- | :--- | :--- | :--- |
| Case 1: RV1106 Linux 传感器板（健康基线） | 12 器件 / 17 网络 | DTS 语法 ✅；审查误报 `0`；格式门禁 ✅ 0 ERROR | 27.3 ms | ✅ PASS |
| Case 2: 经典防炸板缺陷基准板（6 处注错） | 10 器件 / 13 网络 | 检出 `6/6` (100%)，误报 `0`；格式门禁 ✅ 0 ERROR | 26.3 ms | ✅ PASS |
| Case 2-Repaired: CLI 自动修图闭环验收 | 12 器件（自动补 R5/R6 + 交叉 UART + 4 批注） | ERROR `6 → 4`（`DRV-I2C-001` & `DRV-UART-001` 清零）；格式门禁 ✅ 0 ERROR | 26.9 ms | ✅ PASS |
| Case 3: Rev1→Rev2 硬件改版 Pin Drift | 12 器件 / 17 网络 | 检出 `3/3` 漂移 + 生成 Unified Diff Patch；格式门禁 ✅ 0 ERROR | 30.1 ms | ✅ PASS |
| Case 4: ESP32-S3 通用嵌入式控制板（跨平台泛化） | 8 器件 / 12 网络 | 生成 `.dtsi` + `board_pinmap.h` + Bring-up 表；审查误报 `0`；格式门禁 ✅ 0 ERROR | 9.6 ms | ✅ PASS |
| Case 5: 多页复杂工业板（0Ω/22Ω穿透 + Pinmux M0/M1 + LDO压差 + ES8311） | 2 页 / 18 器件 / 22 网络 | 跨页+串联电阻识别 `ES8311@0x18`；命中 `DRV-MUX-001` & `DRV-PWR-003` & `DRV-USB-001`；格式门禁 ✅ 双页 0 ERROR | 29.0 ms | ✅ PASS |

## 验收项达成总览（AC-01 ~ AC-07）

| 编号 | 验收目标 | 实测结果 | 状态 |
| :--- | :--- | :--- | :--- |
| **AC-01** | CLI 自动探测与会话复用稳定性 | `JLCEDA Pro 4.1.140` 探测与 `doctor` / `open` / `invoke` / `close` 100% 通过 | ✅ 达成 |
| **AC-02** | `.eprj3` 解析与 Hardware IR 准确率 100% | 4 个基准工程 + 1 个修复工程全部 100% 还原器件、引脚、总线与电源树 | ✅ 达成 |
| **AC-03** | 正向 `.dtsi` & `board_pinmap.h` 语法 100% 合法 | Case 1 / Case 3 / Case 4 生成 `.dtsi` 与 C 头文件全部通过语法校验 | ✅ 达成 |
| **AC-04** | 防炸板审查检出率 ≥ 90%，误报率 ≤ 10% | Case 2 检出率 **100% (6/6)**，Case 1 & Case 4 健康板误报率 **0%** | ✅ 超额达成 |
| **AC-05** | 原理图 ↔ `.dtsi` Pin Drift 检出与补丁 | Case 3 精准检出 **3/3**（GPIO 漂移、I2C 地址变更、总线迁移）并生成 Patch | ✅ 达成 |
| **AC-06** | `.eprj3` CLI 回写修图 + `format validate` 零 ERROR | Case 2 自动补 R5/R6 上拉、交叉重连 UART、写入 4 条批注；门禁 0 ERROR 且对应告警清零 | ✅ 达成 |
| **AC-07** | ≥ 4 个可运行基准工程 + 零门槛复现 + MCP 集成 | 4+1 个真实 `.eprj3` 工程，纯标准库零依赖，支持 OpenAI 兼容 Agent & stdio MCP Server | ✅ 超额达成 |

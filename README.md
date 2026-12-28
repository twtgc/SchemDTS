# SchemDTS — 嘉立创 EDA 原理图 ↔ Linux/Android 设备树（DTS）软硬协同 Agent

[![SchemDTS CI](https://github.com/twtgc/SchemDTS/actions/workflows/ci.yml/badge.svg)](https://github.com/twtgc/SchemDTS/actions/workflows/ci.yml)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **#嘉立创EDA AI生态热身赛** ｜ **AI Agent 赛道**参赛作品

**SchemDTS** 是一款面向嵌入式与安卓/Linux 驱动开发的软硬协同 AI Agent 与工具链。
它基于 **嘉立创 EDA 专业版 CLI（`lceda-pro`）** 与 **`.eprj3` 文件夹型文本工程**，打通「**读取真实 `.eprj3` 原理图 → 驱动级防炸板审查 & 软硬 Pin Drift 比对 → CLI Source API 回写自动修图 + `format validate` 门禁 → 一键生成 `.dtsi` / `board_pinmap.h` / Bring-up 核对表**」全链路工程闭环。

---

## 一眼看懂核心实测成果

> 全部结果均可通过 `python3 scripts/run_benchmark.py --live-validate` 与 `PYTHONPATH=src python3 -m unittest discover -s tests -v` 一键复现（零第三方强依赖，Python 3.9+ 开箱即用）。

| 验收维度 | 实测基准工程 | 实测成绩 | 耗时 |
| :--- | :--- | :--- | :--- |
| **正向生成（Linux/Android SoC）** | Case 1: `RV1106` 传感器底板（12 器件 / 17 网络） | 自动提取级联电源树、`GT911`/`ICM-42688-P`/`BH1750` 地址与真实 `RK_PA*` GPIO；DTS 语法 **100% 合法**、误报 **0** | 27.8 ms |
| **驱动级「防炸板」审查（ERC++）** | Case 2: 6 类经典注错板（缺上拉/地址冲突/3.3V-1.8V 混接/UART 未交叉/RST 悬空/无源电源轨） | **6/6 (100%) 精准检出**，健康板误报 **0%** | 28.2 ms |
| **CLI 真机回写自动修图闭环** | Case 2 → `case2_buggy_bringup_board_repaired` | CLI 自动补放 `R5/R6` 4.7kΩ 上拉、拆线交叉重连 `CH340C` UART、落图 4 条审查批注；`LCEDA-Pro format validate` **0 ERROR**，二次复检对应告警清零 | 真机闭环 ✅ |
| **硬件改版 Pin Drift 检测** | Case 3: Rev1 → Rev2 改版板对比 V1 `.dtsi` | **3/3 (100%)** 抓出 GPIO 漂移、I2C 地址变更与总线迁移，自动产出 Unified Diff `.patch` | 28.7 ms |
| **跨平台 MCU 泛化验证** | Case 4: `ESP32-S3-WROOM-1` 控制板 | 同时输出 `.dtsi` + 固件可直接 `#include` 的 **`board_pinmap.h`** + Bring-up 清单，误报 **0** | 9.6 ms |
| **多页工业级复杂板盲测（王牌 1+3）** | Case 5: 双页 `RV1106` + `ES8311`（串联 0Ω/22Ω + 非常规网名 + Pinmux M0/M1 冲突 + LDO 压差） | 跨页穿透 0Ω/22Ω 精准发现 `ES8311@0x18`；命中 **`DRV-MUX-001`**、**`DRV-PWR-003`**、**`DRV-PWR-004`**、**`DRV-USB-001`**；双页格式门禁 **0 ERROR** | 29.0 ms |
| **真机 ADB 验证 & AI 生态** | `bringup_verify.sh` + Agent + MCP | 一键生成 POSIX 合法的 Android/Linux **`bringup_verify.sh`**（自动查 Regulator 电压 / `i2cdetect` / `/proc/interrupts`）；27/27 测试通过 | 27/27 测试通过 |

---

## 系统架构（确定性图论/DTS 引擎 + LLM 语义推理双轮驱动）

```text
嘉立创 EDA 专业版 (.eprj3 / lceda-pro CLI)
        │  ① 纯本地 V3 记录流解析 (毫秒级) + CLI Source API 活体连接
        ▼
  [ Hardware IR ]  主控 Pinmux/GPIO · 级联电源树 · I2C/SPI/UART 拓扑 · 上拉/地址推算
        │
        ├──▶ ② 正向生成：Linux/Android .dtsi + MCU board_pinmap.h + Bring-up 清单
        ├──▶ ③ 驱动级审查 (ERC++)：7 条硬核规则 + LLM 未知芯片语义推断
        ├──▶ ④ 软硬比对 (Pin Drift)：新版 .eprj3 vs 基线 .dtsi → 影响报告 & .patch
        ├──▶ ⑤ 回写闭环：CLI Source API 自动补电阻/交叉串口/打批注 → format validate → 二次复检
        └──▶ ⑥ AI 协议层：OpenAI 兼容 Tool-Calling Agent (`schemdts agent`) & stdio MCP (`schemdts mcp`)
```

---

## 快速复现（30 秒跑通）

### 环境要求
- **Python 3.9+**（纯标准库核心，无需 `pip install` 任何重型依赖）
- **嘉立创 EDA 专业版桌面客户端** `v4.1.70+`（实测 `v4.1.140`；仅 `doctor` / `validate` / `repair` 需调用本机客户端，其余解析/生成/审查/比对/MCP 均可纯离线运行）

### 一键体验全部功能

```bash
# 方式 A：一键运行完整端到端演示（离线预演 / 加 --live 跑真机 CLI 修图与格式门禁）
bash scripts/demo_showcase.sh
bash scripts/demo_showcase.sh --live

# 方式 B：一键跑遍 4+1 个基准工程验收总表 + 23 项单元测试
python3 scripts/run_benchmark.py --live-validate
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

### 常用子命令速查

```bash
# 1. 检查本机嘉立创 EDA 专业版 CLI 与桥接状态
PYTHONPATH=src python3 -m schemdts doctor

# 2. 解析 .eprj3 工程导出 Hardware IR JSON
PYTHONPATH=src python3 -m schemdts inspect benchmarks/case1_android_sensor_board

# 3. 正向生成 Linux/Android .dtsi、C board_pinmap.h、Bring-up 清单与 ADB 真机自检脚本
PYTHONPATH=src python3 -m schemdts generate benchmarks/case1_android_sensor_board \
  --out-dts benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi \
  --out-checklist benchmarks/case1_android_sensor_board/generated/BRINGUP_CHECKLIST.md \
  --out-adb-script benchmarks/case1_android_sensor_board/generated/bringup_verify.sh

# 4. 运行驱动级「防炸板」审查（ERC++）
PYTHONPATH=src python3 -m schemdts review benchmarks/case2_buggy_bringup_board

# 5. CLI 自动回写修图闭环（非破坏性克隆 + Source API 修图 + format validate + 二次复检）
PYTHONPATH=src python3 -m schemdts repair benchmarks/case2_buggy_bringup_board \
  --out-project /tmp/case2_repaired

# 6. 比对改版原理图 vs 现有 .dtsi，检测 Pin Drift 并输出补丁
PYTHONPATH=src python3 -m schemdts diff benchmarks/case3_rev2_pin_drift \
  --dts benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi \
  --out-patch /tmp/rev1_to_rev2.patch

# 7. 运行 AI Tool-Calling Agent（配置 SCHEMDTS_LLM_API_KEY 开启大模型；无 Key 自动降级）
PYTHONPATH=src python3 -m schemdts agent benchmarks/case3_rev2_pin_drift \
  --dts benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi \
  --goal "审查工程、对比改版漂移并生成最新设备树"

# 8. 启动标准 stdio MCP Server（接入 Claude Code / Cursor / Antigravity）
PYTHONPATH=src python3 -m schemdts mcp
```

---

## 赛事提交材料与文档索引

- **立项与验收**：[立项方案与目标验收表（AC-01 ~ AC-07）](docs/PROPOSAL.md) ｜ [**全量基准实测报告**](docs/BENCHMARK_RESULTS.md)
- **接入与演示**：[MCP Server 与 LLM 配置指南](docs/MCP_SETUP.md) ｜ [3 分钟演示视频分镜脚本](docs/DEMO_VIDEO_SCRIPT.md) ｜ [一键演示脚本](scripts/demo_showcase.sh)
- **4+1 个真实 `.eprj3` 基准工程与实测产物**：
  - **Case 1（RV1106 Linux 传感器板）**：[工程](benchmarks/case1_android_sensor_board/case1_android_sensor_board.eprj3) ｜ [`.dtsi`](benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi) ｜ [Bring-up 清单](benchmarks/case1_android_sensor_board/generated/BRINGUP_CHECKLIST.md)
  - **Case 2（防炸板注错板 & CLI 修复闭环）**：[原工程](benchmarks/case2_buggy_bringup_board/case2_buggy_bringup_board.eprj3) ｜ [修复后工程](benchmarks/case2_buggy_bringup_board_repaired/case2_buggy_bringup_board_repaired.eprj3) ｜ [审查报告](benchmarks/case2_buggy_bringup_board/generated/REVIEW_REPORT.md) ｜ [修图闭环验证](benchmarks/case2_buggy_bringup_board/generated/REPAIR_VERIFICATION.md)
  - **Case 3（Rev2 硬件改版 Pin Drift）**：[工程](benchmarks/case3_rev2_pin_drift/case3_rev2_pin_drift.eprj3) ｜ [漂移报告](benchmarks/case3_rev2_pin_drift/generated/PIN_DRIFT_REPORT.md) ｜ [`.patch`](benchmarks/case3_rev2_pin_drift/generated/rev1_to_rev2.patch)
  - **Case 4（ESP32-S3 跨平台泛化板）**：[工程](benchmarks/case4_esp32s3_control_board/case4_esp32s3_control_board.eprj3) ｜ [`board_pinmap.h`](benchmarks/case4_esp32s3_control_board/generated/board_pinmap.h) ｜ [`.dtsi`](benchmarks/case4_esp32s3_control_board/generated/esp32s3-control-board.dtsi)
  - **Case 5（双页复杂工业板：0Ω/22Ω穿透 + Pinmux M0/M1 + LDO 压差 + ES8311）**：[工程](benchmarks/case5_complex_multipage_board/case5_complex_multipage_board.eprj3) ｜ [审查报告](benchmarks/case5_complex_multipage_board/generated/REVIEW_REPORT.md) ｜ [`.dtsi`](benchmarks/case5_complex_multipage_board/generated/rv1106-audio-sensor-multipage.dtsi) ｜ [ADB 真机自检脚本](benchmarks/case5_complex_multipage_board/generated/bringup_verify.sh)

---

## 里程碑达成记录

- [x] **M1**：立项设计、`lceda-pro` CLI 跨平台封装层、端到端通信与格式校验冒烟测试
- [x] **M2**：真实 `.eprj3` 基准工程 Case 1、V3 记录流解析器、Hardware IR 硬件图模型、`.dtsi` 与 Bring-up 清单生成器
- [x] **M3**：嵌入式驱动级防炸板规则引擎（`reviewer.py`）+ 原理图↔`.dtsi` 双向 Pin Drift 检测与 Patch 生成（`drift_checker.py`）+ Case 2 / Case 3 基准工程
- [x] **M4**：`lceda-pro` CLI Source API 自动修图执行器（`repairer.py`）+ OpenAI 兼容 Tool-Calling Agent（`agent.py`）+ 修复闭环实机验证
- [x] **M5**：Case 4 `ESP32-S3` 跨平台基准板 + C `board_pinmap.h` 生成 + 零依赖 stdio MCP Server（`schemdts mcp`）+ 一键全量 Benchmark 实测报告
- [x] **M6**：GitHub Actions CI、MIT License、MCP/LLM 配置手册、3 分钟演示分镜脚本与一键端到端演示脚本

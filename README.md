# SchemDTS — 嘉立创 EDA 原理图 ↔ Linux/Android 设备树（DTS）软硬协同 Agent

> **#嘉立创EDA AI生态热身赛** ｜ AI Agent 赛道参赛作品

**SchemDTS** 是一款面向嵌入式与安卓/Linux 驱动开发的软硬协同 AI Agent 与工程工具链。
它以 **嘉立创 EDA 专业版 CLI（`lceda-pro`）** 与 **`.eprj3` 文件夹型文本工程** 为底座，打通「**硬件原理图 ↔ Linux/Android 设备树（`.dtsi`）与 Bring-up 核查 ↔ CLI 回写自动修图**」全链路闭环。

## 解决什么核心痛点？

在嵌入式与手机驱动开发中，最耗时间、最容易导致“板子点不亮/烧 IO”的问题集中在软硬件交界处：

1. **Bring-up 抄图低效易错**：新板子回板后，驱动工程师需人工翻阅原理图整理 I2C/SPI/UART/GPIO 拓扑、电源树（Regulator）与 `pinctrl`，手写 `.dtsi`。
2. **改版引发 Pin Drift（引脚漂移）**：硬件改版更换了 GPIO、总线或供电轨，软件 `.dtsi` 漏改导致设备无法探测或时序错乱。
3. **传统 ERC 查不出“驱动级硬伤”**：例如 I2C 缺上拉或上拉接错电源域、同总线 I2C 从设备地址冲突、1.8V/3.3V 跨电压域直连、UART TX/RX 未交叉、Reset/INT 缺上下拉等。

## 核心架构（确定性引擎 + LLM Agent 双轮驱动）

```text
嘉立创 EDA 专业版 (.eprj3 / lceda-pro CLI)
        │  ① 读取网表 / 解析 .eprj3 记录流
        ▼
  [ Hardware IR ]  主控 / 外设 / 总线(I2C/SPI/UART) / 电源树 / 电压域图模型
        │
        ├──▶ ② 正向生成：Linux/Android .dtsi + Bring-up 点亮核对表
        ├──▶ ③ 驱动级审查 (ERC++)：规则引擎 + LLM 芯片语义/Datasheet 校验
        ├──▶ ④ 软硬比对 (Pin Drift)：原理图 vs 已有 .dtsi 差异报告 & Patch
        └──▶ ⑤ 回写闭环：lceda-pro CLI Source API 自动修图 + format validate 复检
```

## 环境要求

- **嘉立创 EDA 专业版桌面客户端** `v4.1.70+`（推荐 `v4.1.140+`），支持国内版 `LCEDA-Pro` 与国际版 `EasyEDA-Pro`
- **Python 3.9+**（核心引擎与 CLI 采用零第三方强依赖设计，开箱即用）
- 可选：`dtc`（Device Tree Compiler，用于对生成的 `.dtsi` 进行真机编译级语法验证）
- 可选：任意 OpenAI 兼容 API Key（用于启用 LLM 芯片语义解析与自然语言改版；无 Key 时确定性引擎仍可完整运行）

## 快速开始

```bash
# 1. 运行 CLI 健康检查（自动探测本机嘉立创 EDA 专业版与桥接服务）
PYTHONPATH=src python3 -m schemdts doctor

# 2. 解析 .eprj3 工程并导出 Hardware IR JSON
PYTHONPATH=src python3 -m schemdts inspect benchmarks/case1_android_sensor_board

# 3. 一键生成 Linux/Android .dtsi 与 Bring-up 点亮核对表
PYTHONPATH=src python3 -m schemdts generate benchmarks/case1_android_sensor_board \
  --out-dts benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi \
  --out-checklist benchmarks/case1_android_sensor_board/generated/BRINGUP_CHECKLIST.md

# 4. 运行驱动级「防炸板」审查（ERC++）
PYTHONPATH=src python3 -m schemdts review benchmarks/case2_buggy_bringup_board \
  --out benchmarks/case2_buggy_bringup_board/generated/REVIEW_REPORT.md

# 5. 比对改版原理图 vs 现有 .dtsi，检测 Pin Drift 并生成 unified diff Patch
PYTHONPATH=src python3 -m schemdts diff benchmarks/case3_rev2_pin_drift \
  --dts benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi \
  --out-report benchmarks/case3_rev2_pin_drift/generated/PIN_DRIFT_REPORT.md \
  --out-patch benchmarks/case3_rev2_pin_drift/generated/rev1_to_rev2.patch

# 6. 一键自动修图闭环（CLI 回写补上拉 / 交叉 UART / 落图批注 + format validate + 二次复检）
PYTHONPATH=src python3 -m schemdts repair benchmarks/case2_buggy_bringup_board \
  --out-project benchmarks/case2_buggy_bringup_board_repaired \
  --out-report benchmarks/case2_buggy_bringup_board/generated/REPAIR_VERIFICATION.md

# 7. 运行软硬协同 AI Agent（支持 OpenAI/DeepSeek/Qwen 等兼容 API，无 Key 时自动降级确定性流水线）
PYTHONPATH=src python3 -m schemdts agent benchmarks/case3_rev2_pin_drift \
  --dts benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi \
  --goal "审查工程、对比改版漂移并生成最新设备树"

# 8. 为 MCU / RTOS 工程同时生成 C 头文件 board_pinmap.h（Case 4 ESP32-S3 示例）
PYTHONPATH=src python3 -m schemdts generate benchmarks/case4_esp32s3_control_board \
  --out-dts benchmarks/case4_esp32s3_control_board/generated/esp32s3-control-board.dtsi \
  --out-header benchmarks/case4_esp32s3_control_board/generated/board_pinmap.h \
  --out-checklist benchmarks/case4_esp32s3_control_board/generated/BRINGUP_CHECKLIST.md

# 9. 启动零依赖 stdio MCP Server（可直接接入 Claude Code / Cursor / Antigravity）
PYTHONPATH=src python3 -m schemdts mcp

# 10. 一键运行全部 4+1 个基准工程验收评测（加 --live-validate 启用真机 LCEDA 格式门禁）
python3 scripts/run_benchmark.py --live-validate

# 11. 运行全部单元测试（23 项）
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 项目文档与样例产物

- [立项方案与目标验收表](docs/PROPOSAL.md)
- [**全量基准测试与目标验收实测报告（AC-01 ~ AC-07 全通过）**](docs/BENCHMARK_RESULTS.md)
- **Case 1（RV1106 健康板）**：[生成的 `.dtsi`](benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi) ｜ [Bring-up 点亮核对表](benchmarks/case1_android_sensor_board/generated/BRINGUP_CHECKLIST.md)
- **Case 2（缺陷注入基准板）**：[审查报告（6/6 检出）](benchmarks/case2_buggy_bringup_board/generated/REVIEW_REPORT.md) ｜ [CLI 自动修图闭环验证报告](benchmarks/case2_buggy_bringup_board/generated/REPAIR_VERIFICATION.md)
- **Case 3（Rev2 硬件改版）**：[Pin Drift 影响报告](benchmarks/case3_rev2_pin_drift/generated/PIN_DRIFT_REPORT.md) ｜ [`.dtsi` 补丁文件](benchmarks/case3_rev2_pin_drift/generated/rev1_to_rev2.patch)
- **Case 4（ESP32-S3 跨平台泛化板）**：[生成的 `board_pinmap.h`](benchmarks/case4_esp32s3_control_board/generated/board_pinmap.h) ｜ [生成的 `.dtsi`](benchmarks/case4_esp32s3_control_board/generated/esp32s3-control-board.dtsi)

## 开发路线图

- [x] **M1（Week 1）**：立项设计、`lceda-pro` CLI 跨平台封装层、端到端通信与格式校验冒烟测试
- [x] **M2（Week 2）**：真实 `.eprj3` 基准工程 Case 1、V3 记录流解析器、Hardware IR 硬件图模型、`.dtsi` 与 Bring-up 清单生成器
- [x] **M3（Week 3）**：嵌入式驱动级防炸板规则引擎（`reviewer.py`）+ 原理图↔`.dtsi` 双向 Pin Drift 检测与 Patch 生成（`drift_checker.py`）+ Case 2 / Case 3 基准工程
- [x] **M4（Week 4）**：`lceda-pro` CLI Source API 自动修图执行器（`repairer.py`）+ OpenAI 兼容 Tool-Calling Agent（`agent.py`）+ 修复闭环实机验证
- [x] **M5（Week 5）**：Case 4 `ESP32-S3` 跨平台基准板 + C `board_pinmap.h` 生成 + 零依赖 stdio MCP Server（`schemdts mcp`）+ 一键全量 Benchmark 实测报告
- [ ] **M6（Week 6）**：端到端演示视频脚本与录制、最终打磨与提交发布

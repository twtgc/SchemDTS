# SchemDTS 立项方案与目标验收表

> **赛事**：嘉立创「AI 驱动硬件开发——工具生态热身赛」（`#嘉立创EDA AI生态热身赛`）
> **拟报赛道**：AI Agent 赛道
> **项目名称**：SchemDTS — 嘉立创 EDA 原理图 ↔ Linux/Android 设备树（DTS）软硬协同 Agent

---

## 1. 项目背景与核心痛点

在嵌入式系统与安卓/Linux 手机/终端研发流程中，硬件设计（嘉立创 EDA 原理图）与底层软件（Linux Device Tree / 驱动配置 / Bring-up）之间长期存在信息断层：

1. **Bring-up 人工抄图耗时且易错**：拿到原理图后，驱动工程师需人工核对每一个 I2C/SPI/UART/GPIO 外设连接、供电轨（Regulator）及电平域，手工编写 `.dtsi` 与点亮核对表。
2. **改版引发 Pin Drift（软硬脱节）**：硬件改版调整了 GPIO 引脚、I2C 通道或供电轨，软件 `.dtsi` 未同步更新，导致板卡 Bring-up 失败、通信 NACK 甚至 IO 过压损坏。
3. **传统 ERC 盲区（驱动级“炸板坑”）**：传统电气规则检查难以发现依赖协议与芯片语义的错误，如：I2C 缺上拉电阻或上拉错接电压域、同 I2C 总线从设备地址冲突、1.8V/3.3V 跨电压域直连、UART TX/RX 未交叉、Reset/INT 引脚缺默认上下拉或极性反转等。

## 2. 解决方案与系统架构

**SchemDTS** 基于嘉立创 EDA 专业版 CLI（`lceda-pro` / `easyeda-pro`）与 `.eprj3` 文本工程格式，采用「**确定性硬件图论/DTS 引擎 + LLM 语义推理与 Agent 编排**」混合架构，实现真正回到 `.eprj3` 真实工程的闭环：

1. **EDA 接入与解析层（`eda_client` + `eprj3_parser`）**：
   - 自动发现本机嘉立创 EDA 专业版 CLI，复用会话（`--session`），支持通过 `SCH_Netlist` / `SCH_Source*` API 读取工程，同时支持直接解析 `.eprj3` V3 日志记录流（`||` 双 JSON 最终一致性还原）。
2. **硬件中间表示层（`Hardware IR`）**：
   - 将原始器件、引脚、导线、网络标签抽像为统一的工程图模型：主控（SoC/MCU）、外设器件、总线拓扑（I2C/SPI/UART/USB）、GPIO 映射与电源树（Power Tree / Voltage Domains）。
3. **正向生成引擎（`dts_generator`）**：
   - 从 Hardware IR 自动生成结构清晰的 Linux/Android `.dtsi`（`pinctrl`、`i2c/spi/uart` 节点、`regulator` 电源树、`gpios` 绑定）与 Markdown 版《Bring-up 点亮核对表》，支持语法校验（并在安装 `dtc` 时自动执行编译校验）。
4. **驱动级审查与软硬比对引擎（`reviewer` + `drift_checker`）**：
   - **规则引擎 + LLM 语义推理**：检测 6+ 类嵌入式高频硬件/驱动缺陷，给出器件/引脚级精确证据链；
   - **Pin Drift 检测**：对比 `.eprj3` 工程与既有 `.dtsi`，输出软硬差异清单并自动生成 `.dtsi` 补丁（Patch）。
5. **EDA 回写修复执行器（`eda_repairer`）**：
   - 通过 `lceda-pro` CLI Source API（`SCH_SourcePrimitiveComponent` / `SCH_SourcePrimitiveWire` 等）直接回写 `.eprj3` 工程：自动补齐缺失的 I2C 上拉电阻、修正错接网络标签、对需人工确认的风险添加原理图审查标注；
   - 写后强制执行 `waitForPersistReady` + `waitForAllDocsConsistent` + `lceda-pro format validate`，保证修改后的工程 100% 结构合法、可直接在客户端打开与同步。

---

## 3. 目标验收表（Acceptance Criteria）

| 编号 | 验收维度 | 量化验收目标 | 验证方式 |
| :--- | :--- | :--- | :--- |
| **AC-01** | CLI 接入与会话稳定性 | 自动探测本机 `LCEDA-Pro` / `EasyEDA-Pro`，`doctor` 连接成功率 100%，支持复用现有会话与安全关闭新建会话 | `schemdts doctor` / `pytest` 集成测试 |
| **AC-02** | `.eprj3` 解析与 Hardware IR 准确度 | 在 4 个真实测试工程上准确提取器件、引脚、网络、I2C/SPI/UART 总线与电源树，核心连接提取准确率 **100%** | 单元测试对比人工标注真值（Ground Truth） |
| **AC-03** | 正向 `.dtsi` 生成质量 | 为测试工程自动生成合法 `.dtsi` 与 Bring-up 核对表，生成文件语法校验通过率 **100%**，外设节点与引脚映射准确率 **≥ 95%** | 内置 DTS 校验器 + `dtc` 编译验证 |
| **AC-04** | 驱动级“防炸板”审查检出率 | 在预埋 10+ 处经典缺陷（I2C 缺上拉/错电压域、地址冲突、1.8V/3.3V 混接、TX/RX 反接、Reset/INT 异常）的基准工程中，缺陷检出率 **≥ 90%**，误报率 **≤ 10%** | 自动化 Benchmark 评测脚本 |
| **AC-05** | 原理图 ↔ `.dtsi` Pin Drift 检出与补丁 | 在模拟硬件改版（更换 GPIO、换 I2C 通道、改电源轨）后，100% 检出漂移项并自动产出可应用的 `.dtsi` Patch | 改版回归测试用例 |
| **AC-06** | `.eprj3` 回写修复与格式门禁闭环 | 对可自动修复缺陷（补上拉、修网络标签、打审查标注），CLI 回写成功率 **100%**，回写后 `lceda-pro format validate` 零 ERROR，且再次审查对应告警清零 | 端到端闭环脚本 + 嘉立创 EDA 实机录屏 |
| **AC-07** | 泛化性与开箱复现能力 | 提供 **至少 4 个** 可运行 `.eprj3` 测试工程；无 API Key 时确定性引擎完整可运行，配置 OpenAI 兼容 Key 后自动开启 LLM 芯片语义与自然语言改版 | 新环境一键复现脚本验证 |

---

## 4. 基准测试工程规划（≥ 4 个真实案例）

1. **Case 1 — Android/Linux SoC 传感器与外设扩展板（主推核心案例）**：
   - 包含 I2C 触控/IMU/环境光传感器、音频 Codec、PMIC 多路电源轨（1.8V / 3.3V）、UART 调试口、SPI Flash，演示完整 `.dtsi` 生成与 Bring-up 清单。
2. **Case 2 — “经典防炸板”缺陷注入基准板（审查与自动修复闭环案例）**：
   - 在真实拓扑中注入典型驱动坑：I2C 缺上拉、I2C 上拉错接 3.3V 到 1.8V 器件、同 I2C 总线地址冲突、UART TX-TX 直连、Reset 脚悬空，演示一键检测 + CLI 自动修图 + `format validate` 复检清零。
3. **Case 3 — 硬件 V1 → V2 改版 Pin Drift 回归案例**：
   - 配套 V1 工程的 `.dtsi` 文件与改版后的 V2 `.eprj3` 工程，演示自动识别引脚漂移与一键生成 `.dtsi` Patch。
4. **Case 4 — ESP32 / STM32 通用嵌入式控制板（泛化能力验证）**：
   - 验证框架不仅适用于安卓/Linux SoC，也能无缝扩展到通用 MCU 工程（生成 `pinmap.h` + Bring-up 清单 + 外设电路体检）。

---

## 5. 开发排期（2026-12-27 ～ 2027-02-12）

- **Week 1（12/27 – 01/03）**：立项报名、公开仓库初始化、`lceda-pro` CLI 封装、真实 `.eprj3` 读写冒烟验证
- **Week 2（01/04 – 01/10）**：`.eprj3` V3 日志记录流解析器、Hardware IR 图模型、`.dtsi` 解析器与生成器
- **Week 3（01/11 – 01/17）**：驱动级防炸板规则引擎（6+ 规则）、Pin Drift 双向比对与 Patch 生成
- **Week 4（01/18 – 01/24）**：CLI 自动修图执行器 + LLM Agent（芯片语义/Datasheet 推理 + 自然语言联动改版）
- **Week 5（01/25 – 01/31）**：构建 4 个真实 `.eprj3` 测试工程与自动化 Benchmark 评测报告
- **Week 6（02/01 – 02/10）**：文档打磨、实机端到端演示视频录制、全量复现测试与提前提交

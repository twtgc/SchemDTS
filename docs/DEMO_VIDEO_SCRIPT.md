# SchemDTS 演示视频分镜脚本（3 分钟冲奖版）

> **视频标题建议**：`SchemDTS：当安卓驱动工程师用 AI Agent 打通嘉立创 EDA 原理图与 Linux 设备树 #嘉立创EDA AI生态热身赛`
> **推荐录屏布局**：1080p 横屏，**左侧 55% 终端窗口（放大字体至 15~16pt）** + **右侧 45% 嘉立创 EDA 专业版窗口**。

---

## 录制前 1 分钟准备

1. 启动嘉立创 EDA 专业版桌面客户端（`v4.1.140+`），确保 `PYTHONPATH=src python3 -m schemdts doctor` 返回 `ok: true`。
2. 提前在嘉立创 EDA 右侧窗口打开 `benchmarks/case2_buggy_bringup_board/case2_buggy_bringup_board.eprj3`，把视角缩放到能看到 `U1 (RV1106)`、`U2 (GT911)`、`U3/U8 (ICM-42688-P)` 和 `U9 (CH340C)`。
3. 终端进入仓库根目录 `/Users/gc/work/lceda`，准备好一键演示脚本：
   - 完整真机演示（含真实 CLI 自动修图与格式门禁）：`bash scripts/demo_showcase.sh --live`
   - 纯离线快速预演：`bash scripts/demo_showcase.sh`

---

## 分镜脚本与旁白词（总时长约 2 分 50 秒）

### Scene 1：痛点开场 + CLI 桥接健康检查（0:00 – 0:25）
- **画面**：终端运行 `PYTHONPATH=src python3 -m schemdts doctor`，打印 `JLCEDA Pro 4.1.140` 与 `connected: true`。
- **旁白**：
  > “大家好，我是一名做安卓手机驱动的嵌入式工程师。日常 Bring-up 最痛苦的三件事：拿到原理图手抄 Linux 设备树 `.dtsi` 费时易错；硬件改版挪了个 GPIO 或 I2C 地址，驱动漏改直接点不亮；传统 ERC 查不出跨电压域灌电流、I2C 缺上拉、地址冲突、UART 未交叉这些真正导致炸板的坑。为此，我基于嘉立创 EDA 专业版 CLI 和 `.eprj3` 工程，开发了软硬协同 AI Agent —— **SchemDTS**。”

### Scene 2：正向生成 — 真实 RV1106 原理图 → `.dtsi` + Bring-up 清单（0:25 – 0:55）
- **画面**：展示 Case 1（`RV1106` + `GT911` 触控 + `ICM-42688-P` 6轴 IMU + `BH1750` 光感 + `W25Q64` Flash + 5V→3.3V→1.8V 级联电源树）；终端跑 `schemdts generate`，滚动展示生成的 `.dtsi` 和 Bring-up 表。
- **重点特写**：圈出自动识别的 `vin-supply` 电源树级联、`AP_SDO/AP_AD0=GND` 自动推导出的 `reg = <0x68>`、以及从 RV1106 焊球自动解码出的 `reset-gpios = <&gpio0 RK_PA3 GPIO_ACTIVE_LOW>`。
- **旁白**：
  > “只需要 27 毫秒，SchemDTS 就能直接解析真实 `.eprj3` 原理图，自动还原电源树级联、总线拓扑、芯片地址和真实 SoC GPIO 编号，一键产出通过语法校验的 `.dtsi` 设备树和驱动 Bring-up 核对表。”

### Scene 3：防炸板审查 + 真机 CLI 回写自动修图闭环（0:55 – 1:50）★ 全片最高潮
- **画面**：
  1. 终端对 Case 2（埋入 6 个经典驱动坑）执行 `schemdts review`，6/6 精准命中，零误报；
  2. 紧接着执行 `schemdts repair`（真机调用 `lceda-pro` Source API）；
  3. 切换右侧嘉立创 EDA 窗口打开修复后的 `case2_buggy_bringup_board_repaired.eprj3`，放大特写：
     - 右侧空白处**自动补齐的 `R5` / `R6` 两颗 4.7kΩ 基础库电阻**并连好 `I2C1_SCL`/`I2C1_SDA` 与 `VDD_1V8`；
     - `U9 (CH340C)` 引脚上**自动拆线并交叉重连好的 `UART0_RX`/`UART0_TX`**；
     - `U2 (GT911)` 和 `U8 (ICM-42688-P)` 上方**自动落图的 4 条红色/醒目工程审查批注**；
  4. 回到终端展示 **`LCEDA-Pro format validate: ✅ 通过 (0 ERROR)`** 以及二次审查 `ERROR 6 → 4`（`DRV-I2C-001` 与 `DRV-UART-001` 真实清零）。
- **旁白**：
  > “SchemDTS 不只是口头提建议。它通过嘉立创 EDA CLI Source API 直接回写工程：自动放电阻补齐 I2C1 上拉、自动拆线交叉修复反接串口、给跨电压域和地址冲突等架构风险在芯片旁打好工程批注，最后过官方 `format validate` 门禁并二次复检清零，真正做到读图、推理、修图、校验的工程闭环。”

### Scene 4：硬件改版 Pin Drift 检出 + 自动生成 `.dtsi` Patch（1:50 – 2:20）
- **画面**：终端对 Case 3（Rev2 改版板）对比 Case 1 的 V1 `.dtsi` 执行 `schemdts diff`，展示精准检出的 3 处漂移（`GT911` 复位脚 `GPIO0_A3 → GPIO1_A2`、`ICM-42688-P` 地址 `0x68 → 0x69`、`BH1750` 从 `&i2c3` 迁移到 `&i2c1`）和自动输出的标准 unified diff `.patch`。
- **旁白**：
  > “硬件改版最怕软硬脱节。把新版 `.eprj3` 和旧版 `.dtsi` 交给 `schemdts diff`，30 毫秒内抓出全部引脚漂移、地址变更与总线迁移，直接吐出驱动工程师能一键合入的 Patch。”

### Scene 5：跨平台泛化（ESP32-S3）+ MCP/LLM Agent + 全量验收总表（2:20 – 2:50）
- **画面**：终端运行 `schemdts generate` 展示 Case 4 `ESP32-S3` 自动生成的 C 头文件 `board_pinmap.h`，接着执行 `python3 scripts/run_benchmark.py --live-validate` 展示 5 个工程全部 `✅ PASS` 与 23 项单元测试全绿，最后展示 GitHub 公开仓库地址 `github.com/twtgc/SchemDTS`。
- **旁白**：
  > “除了 Linux/Android SoC，SchemDTS 还支持 ESP32 等通用 MCU 自动生成 `board_pinmap.h`，并内置 OpenAI 兼容 Tool-Calling Agent 与零依赖 stdio MCP Server。全部 4+1 个真实 `.eprj3` 基准工程均已开源、零第三方依赖、一键可复现。感谢评审老师观看！”

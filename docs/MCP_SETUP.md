# MCP Server 与大模型（LLM Agent）接入指南

SchemDTS 核心完全基于 Python 3.9+ 标准库实现，**零第三方强制依赖**，同时提供 **OpenAI 兼容 Tool-Calling Agent** 与 **标准 stdio MCP Server** 两种 AI 接入形态。

---

## 1. 接入大模型启用 Tool-Calling Agent（`schemdts agent`）

通过环境变量配置任意 OpenAI 兼容服务（DeepSeek / 通义千问 / Claude 中转 / OpenAI / 本地 Ollama）：

### DeepSeek 示例
```bash
export SCHEMDTS_LLM_API_KEY="sk-your-deepseek-key"
export SCHEMDTS_LLM_BASE_URL="https://api.deepseek.com/v1"
export SCHEMDTS_LLM_MODEL="deepseek-chat"

PYTHONPATH=src python3 -m schemdts agent benchmarks/case2_buggy_bringup_board \
  --out-project /tmp/case2_ai_fixed \
  --goal "审查这个原理图的所有驱动级风险，自动修复能通过 CLI 解决的问题，并输出修复前后对比和最新设备树"
```

### 通义千问（DashScope OpenAI 兼容模式）示例
```bash
export SCHEMDTS_LLM_API_KEY="sk-your-dashscope-key"
export SCHEMDTS_LLM_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"
export SCHEMDTS_LLM_MODEL="qwen-plus"
```

### 本地 Ollama 示例
```bash
export SCHEMDTS_LLM_API_KEY="ollama"
export SCHEMDTS_LLM_BASE_URL="http://127.0.0.1:11434/v1"
export SCHEMDTS_LLM_MODEL="qwen2.5:14b"
```

> **无 API Key 降级保护**：若未配置任何 Key，`schemdts agent` 会自动切入确定性软硬协同流水线，确保评委在离线/无 Key 环境下仍可 100% 复现核心功能。

---

## 2. 作为 MCP Server 接入 Claude Code / Cursor / Antigravity

SchemDTS 内置标准 JSON-RPC 2.0 over stdio MCP 服务（`schemdts mcp`），暴露以下 5 个工具：
- `schemdts_inspect` — 解析 `.eprj3` 提取 Hardware IR
- `schemdts_review` — 驱动级防炸板审查（ERC++）
- `schemdts_generate` — 生成 `.dtsi`、`board_pinmap.h` 与 Bring-up 清单
- `schemdts_diff` — 原理图 ↔ `.dtsi` Pin Drift 检出与补丁
- `schemdts_repair` — 嘉立创 CLI Source API 自动修图 + `format validate` 闭环

在 MCP 配置文件中添加以下条目即可使用（将 `/Users/gc/work/lceda` 替换为你本机克隆路径）：

```json
{
  "mcpServers": {
    "schemdts": {
      "command": "python3",
      "args": ["-m", "schemdts", "mcp"],
      "env": {
        "PYTHONPATH": "/Users/gc/work/lceda/src"
      }
    }
  }
}
```

# 本地部署与命令行参数

## 1. 环境准备

需要以下环境：

- Python 3.9+
- Node.js 21+
- Chrome，并已登录 [闲鱼网页版](https://www.goofish.com/)
- OpenCLI Browser Bridge 和 Chrome 扩展
- 阿里云 DashScope API Key

项目仅使用 Python 标准库，仓库内无需执行 `pip install` 或 `npm install`。

安装 OpenCLI CLI（已安装 OpenCLIApp 时可跳过）：

```bash
npm install -g @jackwener/opencli
```

打开 OpenCLIApp，在 Chrome 扩展中连接当前浏览器配置，然后检查状态：

```bash
unset OPENCLI_DAEMON_PORT
opencli doctor
```

输出中的 Daemon、Extension 和 Connectivity 都应为 `OK`。

## 2. 配置

从仓库根目录创建本地配置：

```bash
cp ./xianyu-image-workflow/config.example.json \
  ./xianyu-image-workflow/config.local.json
```

编辑 `config.local.json`，至少设置 DashScope API Key：

```json
{
  "qwen": {
    "apiKey": "sk-your-dashscope-api-key",
    "model": "qwen3.7-plus",
    "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "timeoutMs": 60000
  },
  "search": {
    "queryCount": 4,
    "perQuery": 8,
    "limit": 30,
    "continueOnError": false
  },
  "validation": {
    "model": "qwen3.7-plus",
    "batchSize": 5,
    "concurrency": 1,
    "timeoutMs": 120000
  },
  "browser": {
    "daemonUrl": "http://127.0.0.1:19825",
    "commandTimeoutMs": 120000,
    "session": "site:xianyu",
    "windowMode": "background"
  }
}
```

将待搜索图片放入同一个目录，例如 `sample-images/`。当前扫描不递归，只读取目录第一层的常见图片格式。

## 3. 启动

```bash
python3 ./xianyu-batch-multiagent/cli.py \
  --input-dir ./sample-images \
  --config ./xianyu-image-workflow/config.local.json \
  --agents 3 \
  --agent-batch-size 2 \
  --top-k 5 \
  --limit 5
```

搜索进度实时显示在终端，最终结果以 JSON 输出。每次运行还会自动生成：

```text
results/batch-results-YYYYMMDD-HHMMSS.csv
```

CSV 每个 topK 商品占一行，并包含源图片、识别信息、商品信息、图片 URL、相似度和校验结果。
失败图片或没有结果的图片也会保留一行。文件采用 UTF-8 BOM，可直接使用 Excel 打开。

JSON 中的 `meta.csv_path` 和 `meta.csv_row_count` 分别表示 CSV 绝对路径和数据行数。
如需额外保存最终 JSON：

```bash
python3 ./xianyu-batch-multiagent/cli.py \
  --input-dir ./sample-images \
  --config ./xianyu-image-workflow/config.local.json \
  > batch-results.json
```

## 4. 命令行超参数

| 参数 | 默认值 | 作用 |
| --- | ---: | --- |
| `--input-dir` | 必填 | 图片目录，非递归扫描。 |
| `--config` | `xianyu-image-workflow/config.local.json` | 配置文件路径。 |
| `--agents` | `2` | 并行搜索 Agent 数，范围 1～20。 |
| `--agent-batch-size` | `5` | 每个 Agent 每次领取的图片数，范围 1～1000。组内图片顺序处理，完成后继续领取下一组。 |
| `--top-k` | `3` | 每张图片按校验相似度排序后返回的结果数，范围 1～60；不强制过滤 `reject`。 |
| `--limit` | 配置值或 `30` | 每张图片最多保留的去重候选数，范围 1～60。建议不小于 `top-k`。 |
| `--query-count` | 配置值或 `4` | 每张图片使用的识别关键词数量，范围 1～8。 |
| `--per-query` | 配置值或 `8` | 每个关键词最多获取的结果数，范围 1～20。 |
| `--model` | 配置值 | 图片识别使用的千问模型。 |
| `--timeout` | 配置值 | 千问请求超时秒数，例如 `120`。 |
| `--validation-model` | 复用识别模型 | 候选商品多模态校验使用的千问模型。 |
| `--validation-batch-size` | `5` | 每次模型请求包含的候选数，范围 1～20。 |
| `--validation-concurrency` | `1` | 单张图片同时运行的校验批次数，范围 1～10。多个搜索 Agent 仍会并行校验。 |
| `--validation-timeout` | `120` | 单批候选校验超时秒数。 |
| `--min-price` | 无 | 最低价格过滤。 |
| `--max-price` | 无 | 最高价格过滤。 |
| `--province` | 无 | 省份过滤。 |
| `--city` | 无 | 城市过滤。 |

调参建议：

- 图片数量较少时，让 `agents × agent-batch-size` 接近图片总数。
- Browser Bridge 不稳定时先使用 `--agents 1`，确认单 Agent 正常后再增加并发。
- 希望速度更快时，优先降低 `--query-count` 和 `--per-query`。
- 希望扩大召回时，提高 `--query-count`、`--per-query` 和 `--limit`，但搜索时间也会增加。
- 校验速度与稳定性需要平衡时，保持 `--validation-batch-size 5 --validation-concurrency 1`。
- 某批校验失败时会保留原搜索候选并标记为 `unvalidated`，不会让整张图片失败。

查看完整参数：

```bash
python3 ./xianyu-batch-multiagent/cli.py --help
```

## 5. 常见问题

- Browser Bridge 连接失败：运行 `unset OPENCLI_DAEMON_PORT` 和 `opencli doctor`，并确认 Chrome 扩展已连接。
- 搜索要求登录：在扩展连接的 Chrome 配置中重新登录闲鱼网页版。
- 长时间停在某轮查询：降低 Agent 数或在配置中适当提高 `browser.commandTimeoutMs`。
- macOS/Linux 路径使用 `/`，例如 `node ./src/cli.js`，不要使用 Windows 的 `node .\src\cli.js` 写法。

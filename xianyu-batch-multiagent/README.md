# Python Multi-Agent Batch Xianyu Search

本地安装、Web 工作台和命令行参数说明见 [LOCAL_DEPLOYMENT.md](./LOCAL_DEPLOYMENT.md)。

## Web 工作台

项目提供 React + FastAPI 本地工作台，支持批量上传、实时 Agent 日志、候选商品复核、
官网价格查询、人工参考价和 Excel 导出。首次安装并启动：

```bash
cd ./xianyu-batch-multiagent
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..
.venv/bin/python start_web.py
```

浏览器访问 `http://127.0.0.1:8000`。任务、上传图片和日志保存在 `data/`，Excel 输出保存在
仓库根目录 `results/`。两者均为本地运行产物，不提交到 Git。

该目录是独立的 Python Multi-Agent 编排实现，不修改
`xianyu-image-workflow/src`。整体分层参考 `smart-appointment-ai-agent`：

- `BatchSearchAgent`：顶层控制器，初始化组件并提供统一入口。
- `BatchSearchProcessor`：串联扫描、路由、执行和汇总流程。
- `AgentRouter`：把图片批次分配给固定数量的 Worker Agent。
- `ImageSearchWorker`：顺序处理自己领取的一组图片。
- `ValidationAgent`：将候选商品分批进行图片和文本多模态校验。
- `ProgressReporter`：实时输出 Agent、图片、候选结果和整体进度。
- `services/`：目录扫描、并发池、相似度排序、进度输出和 Node 搜索网关。
- `bridges/search_bridge.js`：仅负责调用原 Node 搜索公开 API。

## 环境要求

- Python 3.9+
- Node.js 20+
- 已连接闲鱼页面的 OpenCLI Browser Bridge
- 可用的 `xianyu-image-workflow/config.local.json`

CLI 搜索编排只使用 Python 标准库；Web 工作台需要安装 `requirements.txt` 中的依赖。

## 运行

从仓库根目录执行：

```bash
python3 ./xianyu-batch-multiagent/cli.py \
  --input-dir ./sample-images \
  --config ./xianyu-image-workflow/config.local.json \
  --agents 2 \
  --agent-batch-size 5 \
  --top-k 3
```

常用参数：

- `--agents`：并行 Worker Agent 数，默认 `2`。
- `--agent-batch-size`：每次领取的图片数，默认 `5`。
- `--top-k`：按校验相似度排序后返回的结果数，默认 `3`；不强制过滤低分结果。
- `--limit`：每张图片保留的候选上限，默认读取配置或 `30`。
- `--validation-model`：校验模型，默认复用图片识别模型。
- `--validation-batch-size`：一次多模态请求校验的候选数，默认 `5`。
- `--validation-concurrency` / `--validation-agents`：共享校验池的 Agent 数，默认 `2`；每个 Agent 同时处理一个候选批次。
- `--validation-timeout`：单批校验超时秒数，默认 `120`。

搜索进度和结果摘要实时写入标准错误流，最终 JSON 写入标准输出流。同时每次运行都会在项目根目录的
`results/` 下生成 `batch-results-YYYYMMDD-HHMMSS.csv`，JSON 的 `meta.csv_path`
和 `meta.csv_row_count` 会记录文件位置和数据行数。

CSV 每个 topK 商品占一行；失败图片或没有结果的图片仍保留一行空商品记录。CSV 使用 UTF-8 BOM，
可直接用 Excel 打开。需要额外保存 stdout JSON 时：

```bash
python3 ./xianyu-batch-multiagent/cli.py \
  --input-dir ./sample-images \
  --config ./xianyu-image-workflow/config.local.json \
  > batch-results.json
```

候选结果包含 `similarity_score`、`match_decision`、`match_reason`、
`validation_status` 和 `validation_source`。校验成功的候选按相似度降序排列，
`reject` 不会被过滤；校验失败的候选标记为 `unvalidated` 并按原搜索顺序作为兜底结果。

## 测试

```bash
cd ./xianyu-batch-multiagent
python3 -m unittest discover -s tests -v
```

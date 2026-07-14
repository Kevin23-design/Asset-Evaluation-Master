# Python Multi-Agent Batch Xianyu Search

本地安装、配置和命令行参数说明见 [LOCAL_DEPLOYMENT.md](./LOCAL_DEPLOYMENT.md)。

该目录是独立的 Python Multi-Agent 编排实现，不修改
`xianyu-image-workflow/src`。整体分层参考 `smart-appointment-ai-agent`：

- `BatchSearchAgent`：顶层控制器，初始化组件并提供统一入口。
- `BatchSearchProcessor`：串联扫描、路由、执行和汇总流程。
- `AgentRouter`：把图片批次分配给固定数量的 Worker Agent。
- `ImageSearchWorker`：顺序处理自己领取的一组图片。
- `ProgressReporter`：实时输出 Agent、图片、候选结果和整体进度。
- `services/`：目录扫描、并发池、进度输出和 Node 搜索网关。
- `bridges/search_bridge.js`：仅负责调用原 Node 搜索公开 API。

## 环境要求

- Python 3.9+
- Node.js 20+
- 已连接闲鱼页面的 OpenCLI Browser Bridge
- 可用的 `xianyu-image-workflow/config.local.json`

运行时只使用 Python 标准库，无需安装额外 Python 依赖。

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
- `--top-k`：按闲鱼原搜索顺序返回的结果数，默认 `3`。
- `--limit`：每张图片保留的候选上限，默认读取配置或 `30`。

搜索进度和结果摘要实时写入标准错误流，最终 JSON 写入标准输出流。因此可以只保存 JSON：

```bash
python3 ./xianyu-batch-multiagent/cli.py \
  --input-dir ./sample-images \
  --config ./xianyu-image-workflow/config.local.json \
  > batch-results.json
```

## 测试

```bash
cd ./xianyu-batch-multiagent
python3 -m unittest discover -s tests -v
```

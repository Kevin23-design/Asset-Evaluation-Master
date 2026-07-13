# 二手平台图片搜索工作流

相关文档：

- [完整集成与使用指南](./docs/完整集成与使用指南.md)：配置、调用参数、返回字段和故障处理。
- [插件架构与浏览器自动化说明](./docs/插件架构与浏览器自动化说明.md)：模块分层、插件接口、Browser Provider、浏览器登录态和 Cookie 的实际工作方式。

当前工作流：

1. 使用千问视觉 API 识别待估价的二手商品。
2. 生成多组适合二手平台的候选搜索词。
3. 调用已注册的平台插件；目前实现了闲鱼插件。
4. 合并并按商品 ID 去重，保留搜索轮次和命中来源。
5. 将候选商品交给上层 Agent 做相关性与价格判断。

## 设计原则

- 不通过 npm 管理业务插件或浏览器运行时依赖。
- `package.json` 只声明 ES Module 解析方式，不包含依赖、脚本或发布配置。
- 平台能力通过插件注册表接入，闲鱼只是第一个实现。
- 浏览器能力通过 `browserProvider` 接口注入；闲鱼插件当前提供一个兼容 Browser Bridge daemon 协议的默认实现，也允许宿主替换。
- 默认 Provider 仅使用 Node.js 内置 `fetch` 与现有 Browser Bridge daemon 通信。
- 不调用全局 `opencli` 命令、不导入 OpenCLI npm 包，也不创建 OpenCLI 子进程；默认 Provider 仍复用兼容的 Browser Bridge 协议和浏览器扩展。

目录中的关键扩展点：

```text
src/
├─ browser/
│  └─ opencli-daemon-provider.js  # 默认 Browser Provider，可替换
├─ platforms/
│  ├─ registry.js                 # 二手平台插件注册表
│  └─ xianyu/
│     ├─ index.js                 # 闲鱼插件定义
│     ├─ search.js                # 闲鱼关键词搜索实现
│     └─ cli.js                   # 独立调试入口
├─ config.js
├─ index.js
└─ cli.js
```

## 运行

复制配置并填写 DashScope API Key：

```powershell
Copy-Item .\config.example.json .\config.local.json
node .\src\cli.js "..\2.jpg"
```

不调用千问，只测试闲鱼插件：

```powershell
node .\src\platforms\xianyu\cli.js "手机" --limit 3 --config .\config.example.json
```

默认浏览器 Provider 要求本机已有兼容的 Browser Bridge daemon，并有一个登录了闲鱼的浏览器配置。宿主项目也可以注入自己的 Provider，无需使用 OpenCLI Browser Bridge。

当前原型未保留自动化测试目录。修改后请至少分别执行上面的闲鱼插件命令，以及一次非敏感图片的完整流程，完成冒烟验证。

## 嵌入完整工作流

```js
import { searchXianyuByImage } from './xianyu-image-workflow/src/index.js';
import { loadWorkflowConfig } from './xianyu-image-workflow/src/config.js';

const config = await loadWorkflowConfig();
const report = await searchXianyuByImage({
  ...config.options,
  image: 'D:/images/product.jpg',
});
```

检查 `meta.generated_queries`、`meta.selected_queries` 和 `meta.rounds`，可以知道模型生成了什么、真正搜索了什么，以及每轮返回多少结果。

## 接入新的二手平台插件

插件只需要实现统一接口：

```js
import { registerPlatformPlugin } from './src/platforms/registry.js';

registerPlatformPlugin({
  id: 'another-market',
  name: '另一个二手平台',
  capabilities: ['keyword-search'],
  async search(query, options, context) {
    const page = await context.browserProvider.getPage({
      platform: 'another-market',
      options,
    });
    // 平台自己的导航、接口调用和结果标准化。
    return [];
  },
});
```

宿主也可以提供自己的浏览器实现：

```js
const browserProvider = {
  async getPage({ platform, options }) {
    return {
      async goto(url) {},
      async wait(seconds) {},
      async evaluate(code) {},
    };
  },
};
```

## 主要参数

| 参数 | 默认值 | 说明 |
| --- | ---: | --- |
| `image` | 必填 | 本地图片路径或公网 URL |
| `model` | `qwen3.6-flash` | 千问视觉模型 |
| `queryCount` | `4` | 实际执行的搜索词数量，也就是搜索轮数 |
| `perQuery` | `8` | 每个搜索词最多请求多少条 |
| `limit` | `30` | 跨轮去重后的最终返回上限 |
| `timeoutMs` | `60000` | 千问识图请求超时，毫秒 |
| `minPrice` / `maxPrice` | 未设置 | 平台服务端价格过滤 |
| `province` / `city` | 未设置 | 平台服务端地区过滤 |
| `continueOnError` | `false` | 某轮失败后是否继续后续搜索词 |
| `browserDaemonUrl` | `http://127.0.0.1:19825` | 默认 Browser Provider 的 daemon 地址 |
| `browserCommandTimeoutMs` | `120000` | 单个浏览器命令的超时预算 |
| `browserSession` | `site:xianyu` | 持久化浏览器会话名称 |

`queryCount: 4`、`perQuery: 8` 表示最多召回 32 条原始结果；随后按 `item_id` 去重，再应用 `limit`。

## 返回结果注意事项

`results[].rank` 只是关键词优先级与平台原始排序合并后的顺序，不是图片相似度，也不是 AI 相关性分数。关键词命中只代表“可能相关”，不能直接作为最终资产估价样本。

## TODO：第二层商品比较

当前第一层是“图片识别 → 生成关键词 → 平台召回”。例如图片被识别为折叠培训桌后，模型可能生成：

```json
[
  "折叠培训桌",
  "带轮会议桌",
  "办公桌 可移动",
  "长条桌 木纹",
  "培训桌 折叠",
  "会议桌 二手",
  "带轮子桌子"
]
```

这些词能扩大召回范围，但不能保证每条搜索结果都与原图相同。例如“带轮会议桌”可能返回不同结构、尺寸、材质，甚至只返回桌腿、配件或安装服务。

下一阶段需要加入第二层比较：

- [ ] 为每个候选商品补充详情图、主图、标题、规格和描述。
- [ ] 将原始图片与候选商品图片进行视觉相似度比较。
- [ ] 再由多模态模型或 Agent 比较品类、主体结构、材质、颜色、尺寸、品牌和型号。
- [ ] 区分整机、配件、套装、服务、求购和引流商品。
- [ ] 设置三段式判断：高置信度自动保留、中间区间交给 Agent 复核、低置信度直接排除。
- [ ] 在结果中增加 `visual_similarity`、`semantic_similarity`、`match_decision` 和 `match_reason`。
- [ ] 只有通过第二层判断的商品，才进入价格区间、中位数和资产估值计算。
- [ ] 保存被排除候选及原因，便于调试关键词和阈值，而不是静默删除。

推荐的后续流水线：

```text
目标图片
  → 千问识别与多关键词生成
  → 多平台宽召回
  → 候选商品详情/图片补全
  → 图片相似度粗筛
  → 多模态 Agent 语义复核
  → 可信商品集合
  → 价格清洗与资产估值
```

第二层完成前，当前输出应被称为“候选商品”，不能称为“匹配商品”。

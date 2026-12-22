# contracts/ · 前后端的交界

这里的东西只由后端改，前端只读。需要新字段、新接口，写进 `接口需求.md`，不要自己改这里的文件。

| 文件 | 用途 |
|---|---|
| `openapi.json` | 接口契约：路径、参数、请求体、返回结构 |
| `examples/*.json` | 全部只读接口各一份示例响应（完整清单以 `index.json` 为准），由演示模式导出，全是编造的数据 |
| `index.json` | 示例索引，mock 服务用它 |
| `mock/server.mjs` | 零依赖的只读 mock：`node contracts/mock/server.mjs` |
| `接口需求.md` | 前端提接口需求的地方 |

## 约定

- 前缀 `/api/v1`。字段和查询参数都是驼峰命名。成功时直接返回数据对象，不包外壳。
- 金额单位是元，最多两位小数。交易的 `amountYuan` 带符号：支出为负，收入为正。
- 比例、利率、环比都是小数（`0.2` 表示 20%）。日期 `YYYY-MM-DD`，月份 `YYYY-MM`。
- 出错统一返回 `{"error": {"code", "message", "requestId", "details"}}`。常见的 `code`：`not_found`、`validation_failed`、`ledger_not_connected`。
- 查询参数拼错会得到 422，不会静默失效。所以字段名要照 `openapi.json` 写。
- 起后端服务后，`/api/docs` 是可点击试的交互文档。

## 怎么用

1. **生成类型**：`npx openapi-typescript contracts/openapi.json -o src/api/schema.d.ts`。接口类型只许生成，不许手写。
2. **只读 mock**：`node contracts/mock/server.mjs`，监听 `127.0.0.1:8787`，和前端开发服务器的 `/api` 代理对得上。路径参数随意填，查询参数一律忽略。
3. **需要写操作、真实的筛选分页和计算**：跑后端的演示模式，见 `apps/api/README.md`。

## 契约怎么变

后端改了 `apps/api/lifehub/api/schemas/` 下的契约模型包之后会重新导出并提交。每次开工先 `git pull`；`contracts/openapi.json` 变了就重新生成类型。测试里有一道检查：契约文件和代码不一致时测试会失败。

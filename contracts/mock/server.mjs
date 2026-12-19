// life-hub 接口 mock：零依赖，只读。
//
//   node contracts/mock/server.mjs            # 默认监听 127.0.0.1:8787，与前端开发服务器的 /api 代理对上
//   node contracts/mock/server.mjs 8790       # 换端口
//
// 数据来自 contracts/examples/*.json（演示模式导出的真实返回，全部是编造的数据）。
// 路径参数随意填（/api/v1/ledger/transactions/1），查询参数一律忽略，所以切首付比例、翻页都返回同一份示例。
// 写操作（POST/PATCH/DELETE）这里不模拟：需要联调写操作时，请跑后端的演示模式，见 docs/联调说明.md。
import { createServer } from 'node:http'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const root = join(here, '..')
const index = JSON.parse(readFileSync(join(root, 'index.json'), 'utf8'))
const routes = index.examples.map((e) => ({
  method: e.method,
  regex: new RegExp('^' + e.path.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\\\{[^}]+\\\}/g, '[^/]+') + '$'),
  file: join(root, e.file),
  path: e.path,
}))
const port = Number(process.argv[2] || process.env.PORT || 8787)
const delay = Number(process.env.MOCK_DELAY_MS || 120)

const send = (res, status, body) => {
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8' })
  res.end(JSON.stringify(body))
}

createServer((req, res) => {
  const { pathname } = new URL(req.url, 'http://localhost')
  const method = req.method.toUpperCase()
  res.setHeader('access-control-allow-origin', '*')
  res.setHeader('access-control-allow-headers', '*')
  res.setHeader('access-control-allow-methods', 'GET,POST,PATCH,DELETE,OPTIONS')
  if (method === 'OPTIONS') return res.writeHead(204).end()

  const route = routes.find((r) => r.method === method && r.regex.test(pathname))
  if (route) {
    // 模拟一点网络延迟，让加载态看得出来
    return setTimeout(() => send(res, 200, JSON.parse(readFileSync(route.file, 'utf8'))), delay)
  }
  if (method !== 'GET') {
    return send(res, 501, {
      error: {
        code: 'mock_write_unsupported',
        message: 'mock 不模拟写操作。需要联调写操作时，请跑后端的演示模式（apps/api/README.md）。',
      },
    })
  }
  send(res, 404, {
    error: {
      code: 'mock_not_found',
      message: `mock 里没有 ${method} ${pathname}。可用路径见 contracts/index.json。`,
    },
  })
}).listen(port, '127.0.0.1', () => {
  console.log(`life-hub mock 已启动：http://127.0.0.1:${port}/api/v1/meta （${routes.length} 个只读接口，只监听本机）`)
})

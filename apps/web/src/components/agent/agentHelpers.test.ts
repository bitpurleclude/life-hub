import { describe, expect, it } from 'vitest'
import { parseSseBuffer, queryKeysForAgentDomains } from './agentHelpers'

describe('agentHelpers', () => {
  it('parses multi-chunk SSE frames and preserves incomplete trailing buffer', () => {
    const chunk1 = 'data: {"type":"tool_start","callId":"c1","toolName":"facts.get_brief","tier":"T0"}\n\ndata: {"type":"text_del'
    const r1 = parseSseBuffer(chunk1)
    expect(r1.events).toHaveLength(1)
    expect(r1.events[0].type).toBe('tool_start')
    expect(r1.remainder).toContain('text_del')

    const chunk2 = r1.remainder + 'ta","delta":"你好"}\n\ndata: {"type":"done","messageId":"m1"}\n\n'
    const r2 = parseSseBuffer(chunk2)
    expect(r2.events).toHaveLength(2)
    expect(r2.events[0]).toEqual({ type: 'text_delta', delta: '你好' })
    expect(r2.events[1]).toEqual({ type: 'done', messageId: 'm1' })
    expect(r2.remainder).toBe('')
  })

  it('maps ledger invalidation across dependent workspaces without duplicates', () => {
    const keys = queryKeysForAgentDomains(['ledger', 'car'])
    const serialized = keys.map((k) => JSON.stringify(k))
    expect(serialized).toContain('["overview"]')
    expect(serialized).toContain('["checks"]')
    expect(serialized).toContain('["ledger"]')
    expect(serialized).toContain('["car-cars"]')
    expect(serialized).toContain('["car-prefs"]')
    expect(serialized).toContain('["car-rules"]')
    expect(serialized).toContain('["car-radar"]')
    expect(serialized).toContain('["car-garage"]')
    expect(serialized).toContain('["car-garage-expenses"]')
    expect(serialized).toContain('["house-scenarios"]')
    expect(serialized).toContain('["house-calc"]')
    expect(serialized).toContain('["car-house-plan"]')
    expect(new Set(serialized).size).toBe(serialized.length)
  })

  it('maps house and tasks domains to complete query key sets', () => {
    const houseKeys = queryKeysForAgentDomains(['house']).map((k) => JSON.stringify(k))
    expect(houseKeys).toEqual(
      expect.arrayContaining([
        '["overview"]',
        '["checks"]',
        '["house-scenarios"]',
        '["house-calc"]',
        '["car-house-plan"]',
        '["house-renovation"]',
      ]),
    )

    const taskKeys = queryKeysForAgentDomains(['tasks']).map((k) => JSON.stringify(k))
    expect(taskKeys).toEqual(expect.arrayContaining(['["overview"]', '["checks"]', '["tasks"]']))
  })
})

import type { CarTagOut } from '@/types'

export function toneForStatus(key: string) {
  if (key === 'main') return 'pine' as const
  if (key === 'danger') return 'rust' as const
  if (key === 'watch') return 'indigo' as const
  if (key === 'alt') return 'amber' as const
  return 'slate' as const
}

export function positiveTagClass(tag: CarTagOut): string {
  if (tag.source === 'policy' || tag.key.startsWith('zero_interest') || tag.key.startsWith('warranty_')) {
    return 'bg-amber-soft border-amber/35 text-amber font-semibold'
  }
  if (tag.key.startsWith('adas_') || tag.key === 'ev_high_voltage' || tag.key.startsWith('huawei_')) {
    return 'bg-indigo-soft border-indigo/25 text-indigo font-medium'
  }
  return 'bg-pine-soft/80 border-pine/25 text-pine font-medium'
}

export function alertTagClass(tag: CarTagOut): string {
  if (tag.category === 'danger') {
    return 'bg-rust-soft border-rust/25 text-rust font-medium'
  }
  if (tag.category === 'info') {
    return 'bg-indigo-soft/75 border-indigo/25 text-indigo font-medium'
  }
  return 'bg-surface-muted border-border text-ink-secondary'
}

export function affordabilityMeta(level: string | undefined) {
  if (level === 'comfortable') {
    return { label: '月供稳健', tone: 'pine' as const }
  }
  if (level === 'tight') {
    return { label: '月供偏紧', tone: 'amber' as const }
  }
  return { label: '超当前流水', tone: 'rust' as const }
}

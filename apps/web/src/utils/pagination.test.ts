import { describe, expect, it } from 'vitest'
import { buildPaginationItems, getPageRange } from './pagination'

describe('buildPaginationItems', () => {
  it('returns all pages when totalPages <= 7', () => {
    expect(buildPaginationItems(1, 1)).toEqual([1])
    expect(buildPaginationItems(2, 4)).toEqual([1, 2, 3, 4])
    expect(buildPaginationItems(4, 7)).toEqual([1, 2, 3, 4, 5, 6, 7])
  })

  it('shows leading window with trailing ellipsis near start', () => {
    expect(buildPaginationItems(1, 12)).toEqual([1, 2, 3, 4, 5, 'ellipsis', 12])
    expect(buildPaginationItems(4, 12)).toEqual([1, 2, 3, 4, 5, 'ellipsis', 12])
  })

  it('shows centered window with both ellipses in the middle', () => {
    expect(buildPaginationItems(5, 12)).toEqual([1, 'ellipsis', 4, 5, 6, 'ellipsis', 12])
    expect(buildPaginationItems(8, 12)).toEqual([1, 'ellipsis', 7, 8, 9, 'ellipsis', 12])
  })

  it('shows trailing window with leading ellipsis near end', () => {
    expect(buildPaginationItems(9, 12)).toEqual([1, 'ellipsis', 8, 9, 10, 11, 12])
    expect(buildPaginationItems(12, 12)).toEqual([1, 'ellipsis', 8, 9, 10, 11, 12])
  })

  it('clamps out-of-range inputs safely', () => {
    expect(buildPaginationItems(0, 0)).toEqual([1])
    expect(buildPaginationItems(99, 5)).toEqual([1, 2, 3, 4, 5])
  })
})

describe('getPageRange', () => {
  it('returns zero range when empty', () => {
    expect(getPageRange(1, 20, 0)).toEqual({ start: 0, end: 0 })
  })

  it('computes 1-based start and end for middle and final pages', () => {
    expect(getPageRange(1, 20, 80)).toEqual({ start: 1, end: 20 })
    expect(getPageRange(2, 20, 80)).toEqual({ start: 21, end: 40 })
    expect(getPageRange(3, 20, 45)).toEqual({ start: 41, end: 45 })
  })

  it('clamps page above maxPage', () => {
    expect(getPageRange(10, 20, 45)).toEqual({ start: 41, end: 45 })
  })
})

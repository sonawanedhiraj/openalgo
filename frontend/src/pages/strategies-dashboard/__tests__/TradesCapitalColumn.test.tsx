import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, expect, it } from 'vitest'
import type { StrategyDetail } from '@/api/strategies-dashboard'
import { render, screen, within } from '@/test/test-utils'
import { TradesAndDecisionsCard } from '../StrategyDetail'

// Capital column: premium paid for bought options (capital_inr), SPAN margin
// for futures (margin_inr), a dash when neither is known.

function renderTrade(trade: Record<string, unknown>) {
  const data = {
    name: 'redbar_put',
    llm_veto_enabled: false,
    llm_unmatched_skips: [],
    recent_trades: [
      {
        id: 1,
        side: 'BUY',
        symbol: 'AAA',
        quantity: 100,
        entry_price: 5,
        exit_price: 4,
        gross_pnl: -100,
        charges_inr: 50,
        net_pnl: -150,
        mode: 'sandbox',
        status: 'closed',
        entry_date: '2026-12-18',
        created_at: '2026-12-18T03:55:00',
        ...trade,
      },
    ],
  } as unknown as StrategyDetail
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TradesAndDecisionsCard data={data} />
    </QueryClientProvider>
  )
  const index = screen
    .getAllByRole('columnheader')
    .findIndex((h) => h.textContent?.trim() === 'Capital')
  const row = screen.getByText('AAA').closest('tr') as HTMLElement
  return within(row).getAllByRole('cell')[index].textContent
}

describe('Trades table Capital column', () => {
  it('shows the premium paid', () => {
    expect(renderTrade({ capital_inr: 32164.5 })).toMatch(/32,16[45]/)
  })
  it('still shows futures margin', () => {
    expect(renderTrade({ margin_inr: 250000 })).toMatch(/2,50,000/)
  })
  it('shows a dash when unknown', () => {
    expect(renderTrade({ capital_inr: null })).toBe('—')
  })
})

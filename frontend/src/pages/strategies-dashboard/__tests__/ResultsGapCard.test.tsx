import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type {
  ResultsGapConfig,
  ResultsGapConfigResponse,
  ResultsGapStatus,
  ResultsGapTrade,
} from '@/api/strategies-dashboard'
import { render, screen, userEvent, waitFor } from '@/test/test-utils'
import { ResultsGapCard } from '../ResultsGapCard'

const api = vi.hoisted(() => ({
  getResultsGapConfig: vi.fn(),
  saveResultsGapConfig: vi.fn(),
  getResultsGapStatus: vi.fn(),
  getResultsGapTrades: vi.fn(),
}))
vi.mock('@/api/strategies-dashboard', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/strategies-dashboard')>()),
  ...api,
}))

const DEFAULTS: ResultsGapConfig = {
  vehicle: 'futures',
  max_open: 4,
  lots: 1,
  cash_per_trade_inr: 100000,
  itm_steps: 3,
  min_oi_lots: 500,
  rule_a_gap_pct: 5,
  rule_b_gap_pct: 3,
  day1_cut_pct: 2,
  stop_pct: 7,
}

function cfg(effective: Partial<ResultsGapConfig> = {}): ResultsGapConfigResponse {
  const { vehicle: _vehicle, ...numbers } = DEFAULTS
  return {
    vehicles: ['cash', 'futures', 'options'],
    defaults: DEFAULTS,
    bounds: Object.fromEntries(
      Object.keys(numbers).map((k) => [k, { min: 0, max: 1000000, integer: false }])
    ) as ResultsGapConfigResponse['bounds'],
    override: effective,
    effective: { ...DEFAULTS, ...effective },
  }
}

const STATUS: ResultsGapStatus = {
  trade_date: '2026-11-02',
  mode: 'sandbox',
  paused: false,
  day: { armed_at: 'x', rule_a_at: 'x', rule_b_at: null, note: null },
  config: DEFAULTS,
  positions: [],
  filings: [
    {
      id: 1,
      symbol: 'KAYNES',
      announced_at: '2026-11-01T18:00:00',
      url: null,
      ref_price: 100,
      nifty_trend_pct: 1,
      price_0930: 94,
      move_pct: -6,
      price_1030: null,
      signal: 'A',
      note: null,
    },
  ],
}

const SKIPPED: ResultsGapTrade = {
  id: 1,
  trade_date: '2026-11-02',
  symbol: 'KAYNES',
  rule: 'A',
  side: 'SHORT',
  vehicle: 'cash',
  move_pct: -6,
  instrument: null,
  action: null,
  quantity: null,
  entry_price: null,
  exit_price: null,
  exit_date: '2026-11-04',
  exit_pending: null,
  exit_reason: null,
  net_pnl: null,
  status: 'skipped',
  reason: 'cash_cannot_short',
}

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <ResultsGapCard />
    </QueryClientProvider>
  )
}

describe('ResultsGapCard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.getResultsGapConfig.mockResolvedValue(cfg())
    api.getResultsGapStatus.mockResolvedValue(STATUS)
    api.getResultsGapTrades.mockResolvedValue([SKIPPED])
  })

  it('shows only the settings the chosen vehicle uses, and saves the choice', async () => {
    api.saveResultsGapConfig.mockResolvedValue(cfg({ vehicle: 'cash' }))
    show()
    expect(await screen.findByLabelText('Lots per trade')).toHaveValue(1)
    expect(screen.queryByLabelText('Strikes in the money')).toBeNull()

    await userEvent.click(screen.getByRole('button', { name: 'Options' }))
    expect(screen.getByLabelText('Strikes in the money')).toHaveValue(3)

    await userEvent.click(screen.getByRole('button', { name: 'Cash (shares)' }))
    expect(screen.queryByLabelText('Lots per trade')).toBeNull()
    expect(screen.getByText(/cannot be shorted/)).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.saveResultsGapConfig).toHaveBeenCalled())
    expect(api.saveResultsGapConfig.mock.calls[0][0]).toMatchObject({
      vehicle: 'cash',
      max_open: 4,
    })
    expect(await screen.findByText(/^Saved/)).toBeInTheDocument()
  })

  it('shows why the server refused a value', async () => {
    api.saveResultsGapConfig.mockRejectedValue({
      response: { data: { message: 'max_open must be between 1 and 20' } },
    })
    show()
    await userEvent.click(await screen.findByRole('button', { name: 'Save' }))
    expect(await screen.findByText('max_open must be between 1 and 20')).toBeInTheDocument()
  })

  it('lists today filings and says why a signal was skipped', async () => {
    show()
    expect(await screen.findByText('rule A')).toBeInTheDocument()
    expect(await screen.findByText('skipped: cash cannot short')).toBeInTheDocument()
  })
})

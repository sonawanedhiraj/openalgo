import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { RedbarConfig, RedbarConfigResponse, RedbarStatus } from '@/api/strategies-dashboard'
import { render, screen, userEvent, waitFor } from '@/test/test-utils'
import { RedbarPutCard } from '../RedbarPutCard'

// redbar_put — Settings card (source badges, save, refusal text) and the Today
// card (day verdict, qualifiers, held puts).

const api = vi.hoisted(() => ({
  getRedbarConfig: vi.fn(),
  saveRedbarConfig: vi.fn(),
  getRedbarStatus: vi.fn(),
  getRedbarCurve: vi.fn(),
}))
vi.mock('@/api/strategies-dashboard', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/strategies-dashboard')>()),
  ...api,
}))

// jsdom has no layout, so the real container never renders its chart
vi.mock('recharts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('recharts')>()),
  ResponsiveContainer: () => null,
}))

function Wrapper({ children }: { children: ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={qc}>{children}</QueryClientProvider>
}

const DEFAULTS: RedbarConfig = {
  min_body_pct: 0.9,
  min_red_share: 0.5,
  pob_frac: 0.44,
  rr_target: 2,
  be_at_r: 1,
  max_trades: 5,
  lots: 1,
  monthly_stop_inr: 50000,
  oversold_pct: 3,
  min_days_to_expiry: 4,
  itm_steps: 1,
  min_oi_lots: 500,
  poll_interval_s: 5,
}
const keys = Object.keys(DEFAULTS) as (keyof RedbarConfig)[]

function cfg(over: Partial<RedbarConfigResponse> = {}): RedbarConfigResponse {
  return {
    defaults: DEFAULTS,
    bounds: Object.fromEntries(
      keys.map((k) => [k, { min: 0, max: 1000000, integer: false }])
    ) as RedbarConfigResponse['bounds'],
    override: null,
    effective: DEFAULTS,
    sources: Object.fromEntries(keys.map((k) => [k, 'default'])) as RedbarConfigResponse['sources'],
    applies_at: 'next 09:20:20 IST arm',
    day_config: null,
    ...over,
  }
}

const STATUS: RedbarStatus = {
  strategy: 'redbar_put',
  trade_date: '2026-12-02',
  mode: 'sandbox',
  armed: true,
  manual_pause: false,
  config: DEFAULTS,
  universe: 210,
  candles: 208,
  red_share: 0.7,
  regime: { dist20_pct: 1.2, ret5_pct: -0.4, oversold: false },
  month_net_before: 0,
  month_stopped: false,
  tradeable: true,
  skip_reason: null,
  attempts: 1,
  qualifiers: [
    { symbol: 'TITAN', body_pct: -1.4, c1_high: 4719, c1_low: 4560, level: 4630, signalled: true },
  ],
  positions: [
    {
      row_id: 1,
      symbol: 'TITAN',
      opt_symbol: 'TITAN26DEC4650PE',
      qty: 175,
      status: 'open',
      entry_price: 146.7,
      stock_entry: 4585,
      stock_stop: 4719.3,
      stock_target: 4316.4,
      be_armed: false,
      stock_ltp: 4590,
    },
  ],
  skipped: [{ symbol: 'DLF', reason: 'max_trades' }],
  polls: 3,
  last_poll_at: null,
  schedule: {
    arm: '09:20:20',
    scan: 'every 5 min 09:25:00-14:30:00',
    flatten: '15:14:00',
    flatten_retry: '15:16:00',
    summary: '15:35:00',
  },
}

describe('RedbarPutCard', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.getRedbarStatus.mockResolvedValue(STATUS)
    api.getRedbarCurve.mockResolvedValue({ dates: [], curve: null })
  })

  it('shows the intra-hold curve totals and the held counterfactual', async () => {
    api.getRedbarConfig.mockResolvedValue(cfg())
    api.getRedbarCurve.mockResolvedValue({
      dates: ['2026-12-02', '2026-12-01'],
      curve: {
        date: '2026-12-02',
        exit_minute: 914,
        portfolio: [
          [565, 0],
          [620, 14885],
        ],
        trades: [
          {
            symbol: 'TITAN',
            opt_symbol: 'TITAN26DEC4650PE',
            quantity: 175,
            exit_reason: 'tgt',
            closed: true,
            gross_pnl: 14885,
            available: true,
            points: [
              [565, 0],
              [620, 14885],
            ],
            held: [
              [620, 14885],
              [914, 9000],
            ],
            held_gross: 9000,
          },
        ],
      },
    })
    render(
      <Wrapper>
        <RedbarPutCard />
      </Wrapper>
    )
    const legend = await screen.findByTestId('redbar-curve-legend')
    expect(legend).toHaveTextContent('Portfolio +₹14,885')
    expect(legend).toHaveTextContent('+₹14,885 (tgt) · if held +₹9,000')
    await userEvent.selectOptions(screen.getByLabelText('Trade date'), '2026-12-01')
    await waitFor(() => expect(api.getRedbarCurve).toHaveBeenLastCalledWith('2026-12-01'))
  })

  it('renders the settings and today verdict, qualifiers and held puts', async () => {
    api.getRedbarConfig.mockResolvedValue(cfg())
    render(
      <Wrapper>
        <RedbarPutCard />
      </Wrapper>
    )
    expect(await screen.findByTestId('redbar-max_trades')).toHaveValue(5)
    expect(screen.getByTestId('redbar-source-lots')).toHaveTextContent('default')
    expect(await screen.findByTestId('redbar-verdict')).toHaveTextContent('trading')
    expect(screen.getByTestId('redbar-qualifiers')).toHaveTextContent('TITAN -1.40%')
    expect(screen.getByTestId('redbar-positions')).toHaveTextContent('TITAN26DEC4650PE')
    expect(screen.getByTestId('redbar-today-card')).toHaveTextContent('DLF (max_trades)')
  })

  it('saves edited values and shows the backend refusal', async () => {
    api.getRedbarConfig.mockResolvedValue(cfg())
    api.saveRedbarConfig.mockRejectedValueOnce({
      response: { data: { message: 'lots must be between 1 and 10' } },
    })
    render(
      <Wrapper>
        <RedbarPutCard />
      </Wrapper>
    )
    const input = await screen.findByTestId('redbar-lots')
    await userEvent.clear(input)
    await userEvent.type(input, '50')
    await userEvent.click(screen.getByTestId('redbar-save'))
    await waitFor(() =>
      expect(api.saveRedbarConfig).toHaveBeenCalledWith({ ...DEFAULTS, lots: 50 })
    )
    expect(await screen.findByTestId('redbar-msg')).toHaveTextContent(
      'lots must be between 1 and 10'
    )
  })

  it('says why a day does not trade', async () => {
    api.getRedbarConfig.mockResolvedValue(cfg())
    api.getRedbarStatus.mockResolvedValue({
      ...STATUS,
      tradeable: false,
      skip_reason: 'red_share_below_min',
      positions: [],
      qualifiers: [],
      skipped: [],
    })
    render(
      <Wrapper>
        <RedbarPutCard />
      </Wrapper>
    )
    expect(await screen.findByTestId('redbar-verdict')).toHaveTextContent(
      'no trade — red_share_below_min'
    )
  })
})

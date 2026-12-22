import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, ListChecks, Loader2, Settings2 } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import {
  getResultsGapConfig,
  getResultsGapStatus,
  getResultsGapTrades,
  type ResultsGapConfig,
  type ResultsGapConfigResponse,
  type ResultsGapNumbers,
  type ResultsGapTrade,
  type ResultsGapVehicle,
  saveResultsGapConfig,
} from '@/api/strategies-dashboard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'

// Settings, today's filings and recent signals on /strategies/results_gap (#841).
// Sandbox or live is the page's own toggle; nothing here routes orders.

const VEHICLES: Record<ResultsGapVehicle, { label: string; hint: string }> = {
  cash: {
    label: 'Cash (shares)',
    hint: 'Buys shares for delivery. Shares cannot be shorted, so sell signals are skipped.',
  },
  futures: {
    label: 'Futures',
    hint: 'Buys or sells the stock future. Can lose more than the margin on a big gap.',
  },
  options: {
    label: 'Options',
    hint: 'Buys a call for a buy signal and a put for a sell signal. Loss is limited to the premium.',
  },
}

type Key = keyof ResultsGapNumbers
type Field = { key: Key; label: string; step: number; hint: string; only?: ResultsGapVehicle[] }

const FIELDS: Field[] = [
  {
    key: 'cash_per_trade_inr',
    label: 'Amount per trade (₹)',
    step: 5000,
    hint: 'shares bought = amount ÷ price',
    only: ['cash'],
  },
  {
    key: 'lots',
    label: 'Lots per trade',
    step: 1,
    hint: 'of the stock’s own contract',
    only: ['futures', 'options'],
  },
  {
    key: 'itm_steps',
    label: 'Strikes in the money',
    step: 1,
    hint: '0 = at the money',
    only: ['options'],
  },
  {
    key: 'min_oi_lots',
    label: 'Min open interest (lots)',
    step: 50,
    hint: 'skip thinly held options; 0 = off',
    only: ['options'],
  },
  { key: 'max_open', label: 'Max open trades', step: 1, hint: 'biggest gap first' },
  { key: 'rule_a_gap_pct', label: 'Rule A fall (%)', step: 0.5, hint: 'sell at 09:30' },
  { key: 'rule_b_gap_pct', label: 'Rule B gap (%)', step: 0.5, hint: 'follow the gap at 10:30' },
  { key: 'day1_cut_pct', label: 'Day-1 cut (%)', step: 0.5, hint: 'checked at 15:10; 0 = off' },
  { key: 'stop_pct', label: 'Emergency stop (%)', step: 0.5, hint: 'any time; 0 = off' },
]

type Form = Record<Key, string> & { vehicle: ResultsGapVehicle }

function toForm(c: ResultsGapConfig): Form {
  const numbers = Object.fromEntries(FIELDS.map((f) => [f.key, String(c[f.key])]))
  return { ...numbers, vehicle: c.vehicle } as Form
}

const REASONS: Record<string, string> = {
  cash_cannot_short: 'cash cannot short',
  max_open: 'max trades already open',
  already_open: 'stock already open',
  low_open_interest: 'option too thinly held',
  no_contract: 'no suitable contract',
  no_quote: 'no price for the contract',
  price_above_amount: 'share price above the amount',
  refiled: 'repeat filing',
  filed_in_market_hours: 'filed in market hours',
  no_price_before_filing: 'no price before the filing',
  no_nifty_trend: 'NIFTY trend unknown',
  gap_over_20pct: 'gap over 20%, likely a split',
  never_filled: 'order never filled',
  day3: 'day 3',
  day1_cut: 'day-1 cut',
  late: 'late exit',
}
const words = (code: string | null) => (code ? (REASONS[code] ?? code) : '')

const num = (v: number | null | undefined, digits = 2) => (v == null ? '—' : v.toFixed(digits))
const pct = (v: number | null | undefined) =>
  v == null ? '—' : `${v >= 0 ? '+' : ''}${v.toFixed(1)}%`

function errorText(e: unknown): string {
  const err = e as { response?: { data?: { message?: string } }; message?: string }
  return err.response?.data?.message ?? err.message ?? 'Request failed'
}

function Panel(props: { icon: ReactNode; title: ReactNode; testId: string; children: ReactNode }) {
  return (
    <Card data-testid={props.testId}>
      <CardHeader className="pb-2">
        <CardTitle className="text-base flex items-center gap-2">
          {props.icon} {props.title}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">{props.children}</CardContent>
    </Card>
  )
}

function SettingsPanel() {
  const qc = useQueryClient()
  const cfg = useQuery({ queryKey: ['results-gap', 'config'], queryFn: getResultsGapConfig })
  const [form, setForm] = useState<Form | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)

  useEffect(() => {
    if (cfg.data && form === null) setForm(toForm(cfg.data.effective))
  }, [cfg.data, form])

  const save = useMutation({
    mutationFn: saveResultsGapConfig,
    onSuccess: (data: ResultsGapConfigResponse) => {
      setForm(toForm(data.effective))
      setMsg({ ok: true, text: 'Saved. New trades use these settings from now on.' })
      qc.invalidateQueries({ queryKey: ['results-gap'] })
    },
    onError: (e) => setMsg({ ok: false, text: errorText(e) }),
  })

  let body: ReactNode = <Skeleton className="h-24 w-full" />
  if (cfg.isError) {
    body = <p className="text-destructive">Could not load the settings.</p>
  } else if (cfg.data && form) {
    const { bounds, defaults, vehicles } = cfg.data
    const submit = () => {
      setMsg(null)
      const numbers = Object.fromEntries(FIELDS.map((f) => [f.key, Number(form[f.key])]))
      save.mutate({ ...numbers, vehicle: form.vehicle })
    }
    const clear = () => {
      setMsg(null)
      save.mutate(Object.fromEntries([...FIELDS.map((f) => [f.key, null]), ['vehicle', null]]))
    }
    body = (
      <>
        <fieldset>
          <legend className="text-xs font-medium mb-1.5">Trade in</legend>
          <div className="flex flex-wrap gap-2">
            {vehicles.map((v) => (
              <Button
                key={v}
                size="sm"
                variant={form.vehicle === v ? 'default' : 'outline'}
                aria-pressed={form.vehicle === v}
                onClick={() => setForm({ ...form, vehicle: v })}
              >
                {VEHICLES[v].label}
              </Button>
            ))}
          </div>
          <p className="mt-1.5 text-xs text-muted-foreground">
            {VEHICLES[form.vehicle].hint} Open trades keep what they were opened with.
          </p>
        </fieldset>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {FIELDS.filter((f) => !f.only || f.only.includes(form.vehicle)).map((f) => (
            <div key={f.key} className="space-y-1">
              <Label htmlFor={`results-gap-${f.key}`} className="text-xs">
                {f.label}
              </Label>
              <Input
                id={`results-gap-${f.key}`}
                type="number"
                min={bounds[f.key].min}
                max={bounds[f.key].max}
                step={f.step}
                className="h-8"
                value={form[f.key]}
                onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
              />
              <p className="text-[11px] text-muted-foreground">
                default {defaults[f.key].toLocaleString('en-IN')} · {f.hint}
              </p>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={submit} disabled={save.isPending}>
            {save.isPending && <Loader2 className="h-3 w-3 mr-1 animate-spin" />}
            Save
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={clear}
            disabled={save.isPending || !cfg.data.override}
          >
            Use defaults
          </Button>
          {msg && (
            <output className={`text-xs ${msg.ok ? 'text-emerald-600' : 'text-destructive'}`}>
              {msg.text}
            </output>
          )}
        </div>
      </>
    )
  }
  return (
    <Panel
      icon={<Settings2 className="h-4 w-4" />}
      title="Settings"
      testId="results-gap-settings-card"
    >
      {body}
    </Panel>
  )
}

function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead className="text-left text-muted-foreground">
          <tr>
            {head.map((h) => (
              <th key={h} className="py-1 pr-4 font-medium whitespace-nowrap">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&_td]:py-1 [&_td]:pr-4 [&_td]:whitespace-nowrap">{children}</tbody>
      </table>
    </div>
  )
}

function TodayPanel() {
  const st = useQuery({
    queryKey: ['results-gap', 'status'],
    queryFn: getResultsGapStatus,
    refetchInterval: 20_000,
  })
  const s = st.data
  let step = 'waiting for 09:20'
  if (s?.day?.rule_b_at) step = 'both rules checked'
  else if (s?.day?.rule_a_at) step = 'rule A checked, rule B at 10:30'
  else if (s?.day?.armed_at) step = 'filings read, rule A at 09:30'

  return (
    <Panel
      icon={<Activity className="h-4 w-4" />}
      title={
        <>
          Today {s && <Badge variant="outline">{s.mode}</Badge>}
          {s?.paused && <Badge variant="destructive">paused</Badge>}
        </>
      }
      testId="results-gap-today-card"
    >
      {st.isError && <p className="text-destructive">{errorText(st.error)}</p>}
      {st.isLoading && <Skeleton className="h-12 w-full" />}
      {s && (
        <>
          <p className="text-muted-foreground">
            {step}
            {s.day?.note ? ` · ${s.day.note}` : ''} · {s.positions.length} of {s.config.max_open}{' '}
            trades open
          </p>
          {s.positions.length > 0 && (
            <Table head={['Open trade', 'Order', 'Qty', 'Entry', 'Stock move', 'Exit by']}>
              {s.positions.map((p) => (
                <tr key={p.id}>
                  <td>
                    {p.symbol} {p.side.toLowerCase()}
                  </td>
                  <td className="font-mono">
                    {p.action} {p.instrument}
                  </td>
                  <td>{p.quantity}</td>
                  <td>{p.entry_price == null ? p.status : num(p.entry_price)}</td>
                  <td>{pct(p.stock_move_pct)}</td>
                  <td>
                    {p.exit_date}
                    {p.exit_pending && ` (exit owed: ${words(p.exit_pending)})`}
                  </td>
                </tr>
              ))}
            </Table>
          )}
          {s.filings.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              {s.day?.armed_at
                ? 'No F&O company filed results outside market hours since the last session.'
                : 'Results filings appear here after 09:20 on trading days.'}
            </p>
          ) : (
            <Table
              head={['Results filed', 'Time', 'Price before', '09:30', 'Gap', '10:30', 'Decision']}
            >
              {s.filings.map((f) => (
                <tr key={f.id}>
                  <td>
                    {f.url ? (
                      <a href={f.url} target="_blank" rel="noreferrer" className="underline">
                        {f.symbol}
                      </a>
                    ) : (
                      f.symbol
                    )}
                  </td>
                  <td>{f.announced_at.slice(0, 16).replace('T', ' ')}</td>
                  <td>{num(f.ref_price)}</td>
                  <td>{num(f.price_0930)}</td>
                  <td>{pct(f.move_pct)}</td>
                  <td>{num(f.price_1030)}</td>
                  <td>{f.signal ? `rule ${f.signal}` : words(f.note) || '—'}</td>
                </tr>
              ))}
            </Table>
          )}
        </>
      )}
    </Panel>
  )
}

function outcome(t: ResultsGapTrade): string {
  if (t.status === 'skipped') return `skipped: ${words(t.reason)}`
  if (t.status === 'closed') return `closed: ${words(t.exit_reason)}`
  return t.status
}

function SignalsPanel() {
  const q = useQuery({
    queryKey: ['results-gap', 'trades'],
    queryFn: getResultsGapTrades,
    refetchInterval: 60_000,
  })
  return (
    <Panel
      icon={<ListChecks className="h-4 w-4" />}
      title="Recent signals"
      testId="results-gap-signals-card"
    >
      {q.isError && <p className="text-destructive">{errorText(q.error)}</p>}
      {q.data?.length === 0 && (
        <p className="text-xs text-muted-foreground">
          No signals yet. They cluster in results season: mid-January, April, July and October.
        </p>
      )}
      {!!q.data?.length && (
        <Table head={['Day', 'Stock', 'Rule', 'Gap', 'Traded in', 'Order', 'Outcome', 'Net ₹']}>
          {q.data.map((t) => (
            <tr key={t.id}>
              <td>{t.trade_date}</td>
              <td>
                {t.symbol} {t.side.toLowerCase()}
              </td>
              <td>{t.rule}</td>
              <td>{pct(t.move_pct)}</td>
              <td>{t.vehicle}</td>
              <td className="font-mono">
                {t.instrument ? `${t.action} ${t.quantity} ${t.instrument}` : '—'}
              </td>
              <td>{outcome(t)}</td>
              <td>{t.net_pnl == null ? '—' : Math.round(t.net_pnl).toLocaleString('en-IN')}</td>
            </tr>
          ))}
        </Table>
      )}
    </Panel>
  )
}

export function ResultsGapCard() {
  return (
    <div className="space-y-4" data-testid="results-gap-cards">
      <SettingsPanel />
      <TodayPanel />
      <SignalsPanel />
    </div>
  )
}

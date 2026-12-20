import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, Loader2, RotateCcw, Settings2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import {
  getRedbarConfig,
  getRedbarStatus,
  type RedbarConfig,
  type RedbarConfigResponse,
  type RedbarSource,
  saveRedbarConfig,
} from '@/api/strategies-dashboard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { RedbarCurveCard } from './RedbarCurveCard'

// redbar_put — the strategy's own cards on /strategies/redbar_put: the operator
// Settings form and today's 09:20 day verdict, qualifiers and held puts.
//
// Per field the effective value is the saved UI row, else the REDBAR_* env
// seed, else the code default — each field shows which. A save applies at the
// NEXT 09:20:20 IST arm. Live vs sandbox is the page's own toggle; this card
// never routes orders.

type Key = keyof RedbarConfig

const FIELDS: { key: Key; label: string; step: number; hint: string }[] = [
  {
    key: 'min_body_pct',
    label: 'Min red body (%)',
    step: 0.1,
    hint: 'first 5m candle must fall at least this much',
  },
  {
    key: 'min_red_share',
    label: 'Min red share',
    step: 0.05,
    hint: 'share of the F&O universe with a red first candle',
  },
  { key: 'pob_frac', label: 'POB fraction', step: 0.01, hint: 'signal below low + f × range' },
  { key: 'rr_target', label: 'Target (R)', step: 0.25, hint: 'target = entry − R × risk' },
  { key: 'be_at_r', label: 'Breakeven at (R)', step: 0.25, hint: '0 = no breakeven move' },
  { key: 'max_trades', label: 'Max trades / day', step: 1, hint: 'earliest signals first' },
  { key: 'lots', label: 'Lots / trade', step: 1, hint: 'ITM put lots per signal' },
  {
    key: 'monthly_stop_inr',
    label: 'Monthly stop (₹)',
    step: 5000,
    hint: 'no new entries once the month is down this much; 0 = off',
  },
  {
    key: 'oversold_pct',
    label: 'NIFTY oversold (%)',
    step: 0.5,
    hint: 'skip the day below −x% vs SMA20 or 5-day; 0 = off',
  },
  { key: 'min_days_to_expiry', label: 'Min days to expiry', step: 1, hint: 'calendar days' },
  { key: 'itm_steps', label: 'ITM strikes', step: 1, hint: 'strikes above ATM; 0 = ATM' },
  {
    key: 'min_oi_lots',
    label: 'Min option OI (lots)',
    step: 50,
    hint: "Zerodha's MIS rule is 500; 0 = off",
  },
  { key: 'poll_interval_s', label: 'Poll interval (s)', step: 1, hint: 'risk monitor cadence' },
]

const SOURCE_LABEL: Record<RedbarSource, string> = { ui: 'saved', env: '.env', default: 'default' }

type FormState = Record<Key, string>

function toForm(c: RedbarConfig): FormState {
  return Object.fromEntries(FIELDS.map((f) => [f.key, String(c[f.key])])) as FormState
}

function SettingsCard() {
  const qc = useQueryClient()
  const cfg = useQuery({
    queryKey: ['redbar', 'config'],
    queryFn: getRedbarConfig,
    refetchInterval: 30_000,
  })
  const [form, setForm] = useState<FormState | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)

  useEffect(() => {
    if (cfg.data && form === null) setForm(toForm(cfg.data.effective))
  }, [cfg.data, form])

  const onSaved = (data: RedbarConfigResponse, text: string) => {
    setForm(toForm(data.effective))
    setMsg({ ok: true, text })
    qc.invalidateQueries({ queryKey: ['redbar'] })
  }
  const onFailed = (e: unknown) => {
    const err = e as { response?: { data?: { message?: string } }; message?: string }
    setMsg({ ok: false, text: err.response?.data?.message ?? err.message ?? 'save failed' })
  }
  const save = useMutation({
    mutationFn: (values: Partial<Record<Key, number | null>>) => saveRedbarConfig(values),
    onSuccess: (data) => onSaved(data, `Saved — applies at the ${data.applies_at}.`),
    onError: onFailed,
  })
  const reset = useMutation({
    mutationFn: () =>
      saveRedbarConfig(Object.fromEntries(FIELDS.map((f) => [f.key, null])) as Record<Key, null>),
    onSuccess: (data) =>
      onSaved(data, `Cleared — .env / defaults apply at the ${data.applies_at}.`),
    onError: onFailed,
  })

  if (cfg.isError) {
    return (
      <Card data-testid="redbar-settings-card">
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <Settings2 className="h-4 w-4" /> Settings
          </CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-destructive">Could not load the config.</CardContent>
      </Card>
    )
  }
  if (cfg.isLoading || !form || !cfg.data) {
    return (
      <Card data-testid="redbar-settings-card">
        <CardContent className="p-4">
          <Skeleton className="h-24 w-full" />
        </CardContent>
      </Card>
    )
  }

  const data = cfg.data
  const submit = () => {
    setMsg(null)
    save.mutate(Object.fromEntries(FIELDS.map((f) => [f.key, Number(form[f.key])])))
  }
  const busy = save.isPending || reset.isPending

  return (
    <Card data-testid="redbar-settings-card">
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="text-base flex items-center gap-2">
          <Settings2 className="h-4 w-4" /> Settings
        </CardTitle>
        <span className="text-xs text-muted-foreground">
          applies at the {data.applies_at}
          {data.override?.updated_at
            ? ` · last saved ${new Date(`${data.override.updated_at}Z`).toLocaleString('en-IN')}`
            : ' · nothing saved yet'}
        </span>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {FIELDS.map((f) => {
            const b = data.bounds[f.key]
            return (
              <div key={f.key} className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor={`redbar-${f.key}`} className="text-xs">
                    {f.label}
                  </Label>
                  <Badge
                    variant={data.sources[f.key] === 'ui' ? 'default' : 'outline'}
                    className="text-[10px] px-1.5 py-0"
                    data-testid={`redbar-source-${f.key}`}
                  >
                    {SOURCE_LABEL[data.sources[f.key]]}
                  </Badge>
                </div>
                <Input
                  id={`redbar-${f.key}`}
                  data-testid={`redbar-${f.key}`}
                  type="number"
                  min={b.min}
                  max={b.max}
                  step={f.step}
                  className="h-8"
                  value={form[f.key]}
                  onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                />
                <p className="text-[11px] text-muted-foreground">
                  {b.min.toLocaleString('en-IN')}–{b.max.toLocaleString('en-IN')} · default{' '}
                  {data.defaults[f.key].toLocaleString('en-IN')} · {f.hint}
                </p>
              </div>
            )
          })}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={submit} disabled={busy} data-testid="redbar-save">
            {save.isPending && <Loader2 className="h-3 w-3 mr-1 animate-spin" />}
            Save
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setMsg(null)
              reset.mutate()
            }}
            disabled={busy || !data.override}
            data-testid="redbar-reset"
          >
            <RotateCcw className="h-3 w-3 mr-1" /> Clear saved values
          </Button>
          {msg && (
            <span
              className={`text-xs ${msg.ok ? 'text-emerald-600' : 'text-destructive'}`}
              data-testid="redbar-msg"
            >
              {msg.text}
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  )
}

function pct(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined ? '—' : `${v.toFixed(digits)}%`
}

function TodayCard() {
  const st = useQuery({
    queryKey: ['redbar', 'status'],
    queryFn: getRedbarStatus,
    refetchInterval: 10_000,
  })
  if (st.isLoading || !st.data) {
    return (
      <Card>
        <CardContent className="p-4">
          <Skeleton className="h-12 w-full" />
        </CardContent>
      </Card>
    )
  }
  const s = st.data
  const verdict = !s.armed
    ? 'not armed yet (09:20:20)'
    : s.tradeable
      ? 'trading'
      : `no trade — ${s.skip_reason}`
  return (
    <Card data-testid="redbar-today-card">
      <CardHeader className="pb-2">
        <CardTitle className="text-base flex items-center gap-2">
          <Activity className="h-4 w-4" /> Today
          <Badge variant="outline" className="ml-1">
            {s.mode}
          </Badge>
          {s.manual_pause && <Badge variant="destructive">paused</Badge>}
          {s.month_stopped && <Badge variant="destructive">monthly stop</Badge>}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        <div className="flex flex-wrap gap-x-6 gap-y-1 text-muted-foreground">
          <span data-testid="redbar-verdict">
            day: <b className="text-foreground">{verdict}</b>
          </span>
          <span>
            red first candles:{' '}
            <b className="text-foreground">
              {s.red_share === null ? '—' : pct(s.red_share * 100, 0)}
            </b>{' '}
            of {s.candles}
          </span>
          <span>
            NIFTY vs SMA20 <b className="text-foreground">{pct(s.regime?.dist20_pct)}</b> · 5-day{' '}
            <b className="text-foreground">{pct(s.regime?.ret5_pct)}</b>
          </span>
          <span>
            trades sent: <b className="text-foreground">{s.attempts ?? 0}</b>/{s.config.max_trades}
          </span>
        </div>
        {s.qualifiers.length > 0 && (
          <div className="flex flex-wrap gap-1.5" data-testid="redbar-qualifiers">
            {s.qualifiers.map((q) => (
              <Badge
                key={q.symbol}
                variant={q.signalled ? 'default' : 'secondary'}
                className="font-mono"
                title={`first candle ${q.c1_low}–${q.c1_high}; signal below ${q.level}`}
              >
                {q.symbol} {q.body_pct.toFixed(2)}%
              </Badge>
            ))}
          </div>
        )}
        {s.positions.length > 0 && (
          <table className="w-full text-xs" data-testid="redbar-positions">
            <thead className="text-muted-foreground">
              <tr className="text-left">
                <th>put</th>
                <th>qty</th>
                <th>fill</th>
                <th>stock</th>
                <th>stop</th>
                <th>target</th>
                <th>status</th>
              </tr>
            </thead>
            <tbody>
              {s.positions.map((p) => (
                <tr key={`${p.opt_symbol}-${p.row_id}`} className="font-mono">
                  <td>{p.opt_symbol}</td>
                  <td>{p.qty}</td>
                  <td>{p.entry_price ?? '—'}</td>
                  <td>{p.stock_ltp ?? '—'}</td>
                  <td>{p.be_armed ? `${p.stock_entry} (BE)` : p.stock_stop}</td>
                  <td>{p.stock_target.toFixed(2)}</td>
                  <td>{p.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {s.skipped.length > 0 && (
          <p className="text-xs text-muted-foreground">
            skipped: {s.skipped.map((k) => `${k.symbol} (${k.reason})`).join(', ')}
          </p>
        )}
        <p className="text-xs text-muted-foreground">
          arm {s.schedule.arm} · scan {s.schedule.scan} · flatten {s.schedule.flatten} (retry{' '}
          {s.schedule.flatten_retry}) · summary {s.schedule.summary}
        </p>
      </CardContent>
    </Card>
  )
}

export function RedbarPutCard() {
  return (
    <div className="space-y-4" data-testid="redbar-cards">
      <SettingsCard />
      <TodayCard />
      <RedbarCurveCard />
    </div>
  )
}

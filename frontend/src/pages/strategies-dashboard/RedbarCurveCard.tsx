import { useQuery } from '@tanstack/react-query'
import { LineChart as LineChartIcon } from 'lucide-react'
import { useState } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { getRedbarCurve, type RedbarCurveResponse } from '@/api/strategies-dashboard'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

// Intra-hold P&L (issue #806): each put marked at its 1m closes against the
// fill, ending on the journal's gross P&L. Dashed = after an early exit, to
// 15:14: numbers only, never held.

const COLORS = ['#3b82f6', '#f59e0b', '#10b981', '#ec4899', '#8b5cf6', '#06b6d4', '#ef4444']
const PORTFOLIO = 'portfolio'

type Curve = NonNullable<RedbarCurveResponse['curve']>
type ChartRow = { minute: number } & Record<string, number>

function hhmm(m: number): string {
  return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
}

function inr(v: number): string {
  return `${v < 0 ? '−' : '+'}₹${Math.abs(Math.round(v)).toLocaleString('en-IN')}`
}

function toRows(curve: Curve): ChartRow[] {
  const rows = new Map<number, ChartRow>()
  const put = (minute: number, key: string, value: number) => {
    const row = rows.get(minute) ?? { minute }
    row[key] = value
    rows.set(minute, row)
  }
  curve.trades.forEach((t, i) => {
    for (const [m, v] of t.points) put(m, `t${i}`, v)
    for (const [m, v] of t.held) put(m, `h${i}`, v)
  })
  for (const [m, v] of curve.portfolio) put(m, PORTFOLIO, v)
  return [...rows.values()].sort((a, b) => a.minute - b.minute)
}

export function RedbarCurveCard() {
  const [date, setDate] = useState<string>()
  const q = useQuery({
    queryKey: ['redbar', 'pnl-curve', date ?? 'latest'],
    queryFn: () => getRedbarCurve(date),
    refetchInterval: 60_000,
  })
  const curve = q.data?.curve
  const dates = q.data?.dates ?? []
  const total = curve?.portfolio[curve.portfolio.length - 1]?.[1]
  const nameOf = (key: string) => {
    if (key === PORTFOLIO) return 'Portfolio'
    const t = curve?.trades[Number(key.slice(1))]
    return `${t?.symbol ?? key}${key.startsWith('h') ? ' if held' : ''}`
  }

  return (
    <Card data-testid="redbar-curve-card">
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="text-base flex items-center gap-2">
          <LineChartIcon className="h-4 w-4" /> Intra-hold P&amp;L
        </CardTitle>
        {curve && (
          <select
            aria-label="Trade date"
            className="h-8 rounded-md border bg-background px-2 text-xs"
            value={curve.date}
            onChange={(e) => setDate(e.target.value)}
          >
            {dates.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {q.isLoading ? (
          <Skeleton className="h-64 w-full" />
        ) : q.isError ? (
          <p className="text-sm text-destructive">Could not load the curve.</p>
        ) : !curve ? (
          <p className="text-sm text-muted-foreground">No filled trades yet.</p>
        ) : (
          <>
            <ResponsiveContainer width="100%" height={280}>
              <LineChart data={toRows(curve)} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" className="stroke-muted/30" />
                <XAxis
                  dataKey="minute"
                  type="number"
                  domain={['dataMin', 'dataMax']}
                  tickFormatter={hhmm}
                  tick={{ fontSize: 10 }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fontSize: 10 }}
                  tickLine={false}
                  axisLine={false}
                  tickFormatter={(v: number) => `₹${(v / 1000).toFixed(1)}k`}
                />
                <ReferenceLine y={0} stroke="currentColor" strokeOpacity={0.4} />
                <Tooltip
                  labelFormatter={(m) => hhmm(Number(m))}
                  formatter={(v, key) => [inr(Number(v)), nameOf(String(key))]}
                  contentStyle={{
                    fontSize: 12,
                    background: 'var(--popover)',
                    color: 'var(--popover-foreground)',
                  }}
                />
                {curve.trades.map((t, i) => (
                  <Line
                    key={t.opt_symbol}
                    dataKey={`t${i}`}
                    stroke={COLORS[i % COLORS.length]}
                    strokeWidth={1.5}
                    dot={false}
                    connectNulls
                    isAnimationActive={false}
                  />
                ))}
                {curve.trades.map((t, i) =>
                  t.held.length > 0 ? (
                    <Line
                      key={`${t.opt_symbol}-held`}
                      dataKey={`h${i}`}
                      stroke={COLORS[i % COLORS.length]}
                      strokeDasharray="5 4"
                      strokeWidth={1.5}
                      dot={false}
                      connectNulls
                      isAnimationActive={false}
                    />
                  ) : null
                )}
                <Line
                  dataKey={PORTFOLIO}
                  stroke="currentColor"
                  strokeWidth={2.5}
                  dot={false}
                  connectNulls
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
            <ul className="space-y-1 text-xs font-mono" data-testid="redbar-curve-legend">
              {total !== undefined && (
                <li className="font-semibold">
                  <span className="mr-2 inline-block h-0.5 w-4 bg-current align-middle" />
                  Portfolio {inr(total)}
                </li>
              )}
              {curve.trades.map((t, i) => (
                <li key={t.opt_symbol}>
                  <span
                    className="mr-2 inline-block h-0.5 w-4 align-middle"
                    style={{ background: COLORS[i % COLORS.length] }}
                  />
                  {t.symbol} · {t.opt_symbol}{' '}
                  {t.gross_pnl !== null ? `${inr(t.gross_pnl)} (${t.exit_reason})` : 'open'}
                  {t.held_gross !== null && (
                    <span className="text-muted-foreground"> · if held {inr(t.held_gross)}</span>
                  )}
                  {!t.available && (
                    <span className="text-muted-foreground"> · no 1m bars from the broker</span>
                  )}
                </li>
              ))}
            </ul>
            <p className="text-xs text-muted-foreground">
              Gross, before charges. 1-minute closes against the entry fill; the last point is the
              booked exit. Dashed = after an early exit, up to 15:14 (not held).
            </p>
          </>
        )}
      </CardContent>
    </Card>
  )
}

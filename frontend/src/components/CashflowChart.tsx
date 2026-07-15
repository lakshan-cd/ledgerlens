import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { Insights } from '../api/types'
import { Card, CardHeader } from './Card'
import { usePrivacyClass } from './Amount'
import { formatMoney, formatMoneyCompact } from '../lib/format'
import { LINE_TEAL, NAVY_BRIGHT, SLATE_BAR } from '../lib/palette'

interface CashflowChartProps {
  insights: Insights
}

interface TooltipEntry {
  name?: string
  value?: number | string
  color?: string
}

function MoneyTooltip({
  active,
  payload,
  label,
  currency,
}: {
  active?: boolean
  payload?: TooltipEntry[]
  label?: string
  currency: string
}) {
  if (!active || !payload || payload.length === 0) return null
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 shadow-md">
      <p className="mb-1 text-xs font-semibold text-slate-900">{label}</p>
      {payload.map((entry, i) => (
        <p key={i} className="flex items-center gap-2 text-xs text-slate-600">
          <span
            className="h-2 w-2 rounded-full"
            style={{ backgroundColor: entry.color }}
          />
          {entry.name}:{' '}
          <span className="tabular font-medium text-slate-900">
            {typeof entry.value === 'number'
              ? formatMoney(entry.value, currency)
              : entry.value}
          </span>
        </p>
      ))}
    </div>
  )
}

/** Monthly inflows/outflows bars with a closing-balance line (one money axis). */
export function CashflowChart({ insights }: CashflowChartProps) {
  const privacyClass = usePrivacyClass()
  const { monthly, currency, cashflow_continuity_breaks } = insights

  const data = monthly.map((m) => ({
    label: m.month_label,
    Inflows: m.inflows_cents,
    Outflows: m.outflows_cents,
    'Closing balance': m.closing_cents,
  }))
  const hasBalance = monthly.some((m) => m.closing_cents !== null)

  return (
    <Card>
      <CardHeader
        title="Cash flow"
        subtitle="Monthly money in and out, with your closing balance"
      />
      <div className={`px-3 pb-4 ${privacyClass}`}>
        {data.length === 0 ? (
          <p className="px-3 py-10 text-center text-sm text-slate-400">
            No monthly activity to chart.
          </p>
        ) : (
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data} margin={{ top: 8, right: 12, left: 8, bottom: 0 }}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="#e2e8f0"
                  vertical={false}
                />
                <XAxis
                  dataKey="label"
                  tick={{ fontSize: 11, fill: '#64748b' }}
                  axisLine={{ stroke: '#cbd5e1' }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fontSize: 11, fill: '#64748b' }}
                  axisLine={false}
                  tickLine={false}
                  width={70}
                  tickFormatter={(v: number) => formatMoneyCompact(v, currency)}
                />
                <Tooltip
                  content={<MoneyTooltip currency={currency} />}
                  cursor={{ fill: 'rgba(148, 163, 184, 0.08)' }}
                />
                <Legend
                  iconType="circle"
                  iconSize={8}
                  wrapperStyle={{ fontSize: 12, color: '#475569' }}
                />
                <Bar
                  dataKey="Inflows"
                  fill={NAVY_BRIGHT}
                  radius={[4, 4, 0, 0]}
                  maxBarSize={26}
                  isAnimationActive={false}
                />
                <Bar
                  dataKey="Outflows"
                  fill={SLATE_BAR}
                  radius={[4, 4, 0, 0]}
                  maxBarSize={26}
                  isAnimationActive={false}
                />
                {hasBalance && (
                  <Line
                    dataKey="Closing balance"
                    stroke={LINE_TEAL}
                    strokeWidth={2}
                    dot={{ r: 3, fill: LINE_TEAL, strokeWidth: 0 }}
                    activeDot={{ r: 5 }}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                )}
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        )}
        {cashflow_continuity_breaks.length > 0 && (
          <p className="px-3 pt-1 text-xs text-amber-600">
            Gap in statement coverage: {cashflow_continuity_breaks.join(', ')}
          </p>
        )}
      </div>
    </Card>
  )
}

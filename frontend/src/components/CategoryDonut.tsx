import { useMemo } from 'react'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import type { Insights } from '../api/types'
import { Amount, usePrivacyClass } from './Amount'
import { Card, CardHeader } from './Card'
import { classNames, formatMoney, formatPercent } from '../lib/format'
import { colorForCategory, OTHER_COLOR } from '../lib/palette'

const MAX_SLICES = 8

interface CategoryDonutProps {
  insights: Insights
  activeCategory: string | null
  onSelect: (category: string) => void
}

interface Slice {
  category: string
  total_cents: number
  share: number
  count: number
  color: string
  isOther: boolean
}

function DonutTooltip({
  active,
  payload,
  currency,
}: {
  active?: boolean
  payload?: Array<{ payload?: Slice }>
  currency: string
}) {
  const slice = payload?.[0]?.payload
  if (!active || !slice) return null
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 shadow-md">
      <p className="flex items-center gap-2 text-xs font-semibold text-slate-900">
        <span
          className="h-2 w-2 rounded-full"
          style={{ backgroundColor: slice.color }}
        />
        {slice.category}
      </p>
      <p className="mt-0.5 text-xs text-slate-600">
        <span className="tabular font-medium text-slate-900">
          {formatMoney(slice.total_cents, currency)}
        </span>{' '}
        · {formatPercent(slice.share)} · {slice.count} txns
      </p>
    </div>
  )
}

/** Spending-by-category donut. Clicking a slice/legend chip filters the table. */
export function CategoryDonut({
  insights,
  activeCategory,
  onSelect,
}: CategoryDonutProps) {
  const privacyClass = usePrivacyClass()
  const { top_categories, currency } = insights

  const slices = useMemo<Slice[]>(() => {
    const top = top_categories.slice(0, MAX_SLICES).map((c) => ({
      category: c.category,
      total_cents: c.total_cents,
      share: c.share,
      count: c.count,
      color: colorForCategory(c.category),
      isOther: false,
    }))
    const rest = top_categories.slice(MAX_SLICES)
    if (rest.length > 0) {
      top.push({
        category: 'Other',
        total_cents: rest.reduce((s, c) => s + c.total_cents, 0),
        share: rest.reduce((s, c) => s + c.share, 0),
        count: rest.reduce((s, c) => s + c.count, 0),
        color: OTHER_COLOR,
        isOther: true,
      })
    }
    return top
  }, [top_categories])

  const totalCents = useMemo(
    () => top_categories.reduce((s, c) => s + c.total_cents, 0),
    [top_categories],
  )

  return (
    <Card>
      <CardHeader
        title="Spending by category"
        subtitle="Click a category to filter your transactions"
      />
      {slices.length === 0 ? (
        <p className="px-5 py-10 text-center text-sm text-slate-400">
          No categorised spending yet.
        </p>
      ) : (
        <div className="flex flex-col items-center gap-4 px-5 pb-5 sm:flex-row">
          <div className={`relative h-56 w-56 shrink-0 ${privacyClass}`}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Tooltip content={<DonutTooltip currency={currency} />} />
                <Pie
                  data={slices}
                  dataKey="total_cents"
                  nameKey="category"
                  innerRadius="62%"
                  outerRadius="90%"
                  paddingAngle={2}
                  stroke="#ffffff"
                  strokeWidth={2}
                  isAnimationActive={false}
                  onClick={(_, index) => {
                    const slice = slices[index]
                    if (slice && !slice.isOther) onSelect(slice.category)
                  }}
                >
                  {slices.map((slice) => (
                    <Cell
                      key={slice.category}
                      fill={slice.color}
                      cursor={slice.isOther ? 'default' : 'pointer'}
                      opacity={
                        activeCategory && activeCategory !== slice.category
                          ? 0.35
                          : 1
                      }
                    />
                  ))}
                </Pie>
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-[11px] tracking-wide text-slate-500 uppercase">
                Total spend
              </span>
              <Amount
                cents={totalCents}
                currency={currency}
                className="text-lg font-semibold text-slate-900"
              />
            </div>
          </div>

          {/* Legend chips */}
          <ul className="grid w-full grid-cols-1 gap-1.5 sm:grid-cols-2">
            {slices.map((slice) => (
              <li key={slice.category}>
                <button
                  type="button"
                  disabled={slice.isOther}
                  onClick={() => onSelect(slice.category)}
                  className={classNames(
                    'flex w-full items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left text-xs transition-colors',
                    activeCategory === slice.category
                      ? 'border-blue-900 bg-blue-50'
                      : 'border-transparent hover:bg-slate-50',
                    slice.isOther && 'cursor-default hover:bg-transparent',
                  )}
                >
                  <span
                    className="h-2.5 w-2.5 shrink-0 rounded-full"
                    style={{ backgroundColor: slice.color }}
                  />
                  <span className="min-w-0 grow truncate font-medium text-slate-700">
                    {slice.category}
                  </span>
                  <span className="shrink-0 text-slate-400">
                    {formatPercent(slice.share)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  )
}

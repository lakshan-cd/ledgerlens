import { classNames } from '../lib/format'

/** Pulsing placeholder block shown while data loads. */
export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      className={classNames('animate-pulse rounded-lg bg-slate-200/80', className)}
      aria-hidden
    />
  )
}

/** A stack of text-shaped skeleton lines. */
export function SkeletonLines({
  lines = 3,
  className,
}: {
  lines?: number
  className?: string
}) {
  return (
    <div className={classNames('space-y-2.5', className)} aria-hidden>
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton
          key={i}
          className={classNames('h-3.5', i === lines - 1 ? 'w-2/3' : 'w-full')}
        />
      ))}
    </div>
  )
}

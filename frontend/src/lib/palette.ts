/**
 * Chart palette. The 8-slot categorical order below was validated with the
 * dataviz palette validator on a white surface: lightness band, chroma floor,
 * adjacent-pair CVD separation (worst adjacent dE 54.4) and >=3:1 contrast all
 * pass. Slots are assigned to categories in first-seen order and never cycled;
 * categories beyond 8 fold into "Other".
 */

export const NAVY = '#1e3a8a'
export const NAVY_BRIGHT = '#1e40af'
export const SLATE_BAR = '#64748b'
export const LINE_TEAL = '#0d9488'
export const OTHER_COLOR = '#94a3b8'

export const CATEGORY_SLOTS: readonly string[] = [
  '#3b4cc9', // indigo (anchor)
  '#0d9488', // teal
  '#d97706', // amber
  '#7c3aed', // violet
  '#be123c', // rose
  '#0284c7', // sky
  '#4d7c0f', // olive
  '#c026d3', // fuchsia
]

const assigned = new Map<string, string>()

/**
 * Stable color per category for the session: the first 8 distinct categories
 * seen get the fixed slots in order; anything else renders as neutral slate.
 * Color follows the entity — refiltering never repaints survivors.
 */
export function colorForCategory(category: string): string {
  const key = category.toLowerCase()
  const existing = assigned.get(key)
  if (existing) return existing
  if (assigned.size < CATEGORY_SLOTS.length) {
    const color = CATEGORY_SLOTS[assigned.size]
    assigned.set(key, color)
    return color
  }
  return OTHER_COLOR
}

/** Pre-assign slots in a canonical order (call once when insights load). */
export function seedCategoryColors(categories: string[]): void {
  for (const c of categories) colorForCategory(c)
}

// Mirrors Rotaeno GW.PlayerLevel.LevelCalculator using the active curve from /metadata.
const DEFAULT_XP_TO_NEXT_DEFINED = [
  0, 100, 120, 140, 160, 180, 200, 220, 240, 300,
  210, 220, 230, 240, 250, 260, 270, 280, 290, 300,
  250, 260, 270, 280, 290, 300, 310, 320, 330, 340,
  350, 360, 370, 380, 390, 400, 410, 420, 430, 440,
  450, 460, 470, 480, 490, 500,
] as const

const DEFAULT_XP_AFTER_DEFINED = 500

let activeXpToNextDefined: readonly number[] = DEFAULT_XP_TO_NEXT_DEFINED
let activeXpAfterDefined = DEFAULT_XP_AFTER_DEFINED

export interface LevelCurveConfig {
  xp_to_next_defined?: number[]
  xp_after_defined?: number
}

export function setActiveLevelCurve(curve?: LevelCurveConfig | null): void {
  if (curve && Array.isArray(curve.xp_to_next_defined) && curve.xp_to_next_defined.length >= 2) {
    activeXpToNextDefined = curve.xp_to_next_defined
  } else {
    activeXpToNextDefined = DEFAULT_XP_TO_NEXT_DEFINED
  }
  if (curve && typeof curve.xp_after_defined === 'number' && curve.xp_after_defined > 0) {
    activeXpAfterDefined = curve.xp_after_defined
  } else {
    activeXpAfterDefined = DEFAULT_XP_AFTER_DEFINED
  }
}

export interface LevelProgress {
  level: number
  accumXp: number
  localXp: number
  totalXpToNext: number
}

export function xpToNextLevel(level: number): number {
  if (level <= 0) return activeXpToNextDefined[1]
  if (level < activeXpToNextDefined.length) return activeXpToNextDefined[level]
  return activeXpAfterDefined
}

export function accumXpToLevelProgress(accumXp: number): LevelProgress {
  const safeXp = Math.max(0, Math.floor(accumXp || 0))
  let remaining = safeXp
  let level = 1
  while (true) {
    const needed = xpToNextLevel(level)
    if (remaining < needed) {
      return {
        level,
        accumXp: safeXp,
        localXp: remaining,
        totalXpToNext: needed,
      }
    }
    remaining -= needed
    level += 1
  }
}

export function levelToAccumXp(level: number, localXp = 0): number {
  const safeLevel = Math.max(1, Math.floor(level || 1))
  let total = 0
  for (let cur = 1; cur < safeLevel; cur += 1) {
    total += xpToNextLevel(cur)
  }
  if (localXp > 0) {
    const cap = Math.max(0, xpToNextLevel(safeLevel) - 1)
    total += Math.min(Math.floor(localXp), cap)
  }
  return total
}

export async function fileToBase64(file: File): Promise<string> {
  const buffer = await file.arrayBuffer()
  const bytes = new Uint8Array(buffer)
  let binary = ''
  const chunkSize = 0x8000
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize))
  }
  return btoa(binary)
}

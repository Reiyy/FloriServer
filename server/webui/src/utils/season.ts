import type { CollectibleItemPreset, EventPresetEntry } from '@/api/admin'

export interface SeasonShopItemMeta {
  title: string
  badgeId?: string | null
  iconUrl?: string | null
}

export function resolveSeasonShopSaveKey(
  item: { item_id: string; reset_every_cycle?: boolean; unlimited_purchase?: boolean },
  cycleIndex = 0,
): string {
  if (item.reset_every_cycle && !item.unlimited_purchase) {
    return `${item.item_id}@cycle${Math.max(0, Math.floor(cycleIndex))}`
  }
  return item.item_id
}

export function resolveSeasonShopItemMeta(
  itemId: string,
  category: string,
  badges: CollectibleItemPreset[] = [],
  presetItem?: { title?: string; badge_id?: string | null },
): SeasonShopItemMeta {
  const resolvedBadgeId = presetItem?.badge_id
  const matchedBadge = resolvedBadgeId ? badges.find((b) => b.id === resolvedBadgeId) : undefined

  if (matchedBadge) {
    return {
      title: `徽章 · ${matchedBadge.name}`,
      badgeId: resolvedBadgeId,
      iconUrl: matchedBadge.icon_url ?? null,
    }
  }
  if (presetItem?.title) {
    return {
      title: presetItem.title,
      badgeId: resolvedBadgeId,
      iconUrl: null,
    }
  }
  return {
    title: `${category || '商品'} (${itemId})`,
    badgeId: resolvedBadgeId,
    iconUrl: null,
  }
}

export const formatSeasonShopItem = resolveSeasonShopItemMeta

export function resolveLevelSourceLabel(
  source: {
    source_id: string
    source_type: string
    source_event_id: string | null
  },
  events: EventPresetEntry[],
): string {
  if (source.source_type === 'shop') {
    return '商店直购解锁'
  }
  if (source.source_event_id) {
    const ev = events.find((e) => e.id === source.source_event_id)
    if (ev) {
      return `活动「${ev.title}」`
    }
    return `活动 (${source.source_event_id})`
  }
  return '活动奖励解锁'
}

export const FINAL_BOSS_DIFFICULTIES = [
  { value: 0, label: '0 - 未通关' },
  { value: 1, label: '1 - 难度 I' },
  { value: 2, label: '2 - 难度 II' },
  { value: 3, label: '3 - 难度 III' },
  { value: 4, label: '4 - 难度 IV（最高）' },
] as const

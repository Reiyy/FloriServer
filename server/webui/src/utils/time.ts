const BEIJING_OFFSET_MS = 8 * 3600 * 1000

function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

export function toPickerLocal(isoOrNull: string | null | undefined): string {
  if (!isoOrNull) return ''
  const ms = Date.parse(isoOrNull)
  if (Number.isNaN(ms)) return ''
  const bjt = new Date(ms + BEIJING_OFFSET_MS)
  return `${bjt.getUTCFullYear()}-${pad2(bjt.getUTCMonth() + 1)}-${pad2(bjt.getUTCDate())} ${pad2(bjt.getUTCHours())}:${pad2(bjt.getUTCMinutes())}:${pad2(bjt.getUTCSeconds())}`
}

export function pickerLocalToUtcIso(localStr: string): string | null {
  if (!localStr) return null
  const normalized = localStr.trim().replace(' ', 'T')
  const withTz = /([Zz]|[+-]\d{2}:\d{2})$/.test(normalized) ? normalized : `${normalized}+08:00`
  const d = new Date(withTz)
  if (Number.isNaN(d.getTime())) return null
  return d.toISOString().replace(/\.\d{3}Z$/, 'Z')
}

export function formatIsoShort(iso: string | null | undefined): string {
  if (!iso) return '—'
  const ms = Date.parse(iso)
  if (Number.isNaN(ms)) return iso
  const bjt = new Date(ms + BEIJING_OFFSET_MS)
  return `${bjt.getUTCFullYear()}-${pad2(bjt.getUTCMonth() + 1)}-${pad2(bjt.getUTCDate())} ${pad2(bjt.getUTCHours())}:${pad2(bjt.getUTCMinutes())}`
}

export function formatIsoLocal(iso: string | null | undefined): string {
  if (!iso) return '—'
  const ms = Date.parse(iso)
  if (Number.isNaN(ms)) return iso
  const bjt = new Date(ms + BEIJING_OFFSET_MS)
  return `${bjt.getUTCFullYear()}-${pad2(bjt.getUTCMonth() + 1)}-${pad2(bjt.getUTCDate())} ${pad2(bjt.getUTCHours())}:${pad2(bjt.getUTCMinutes())}:${pad2(bjt.getUTCSeconds())}`
}

export function formatTsLocal(ts: number | null | undefined): string {
  if (!ts) return '—'
  const bjt = new Date(ts * 1000 + BEIJING_OFFSET_MS)
  return `${bjt.getUTCFullYear()}-${pad2(bjt.getUTCMonth() + 1)}-${pad2(bjt.getUTCDate())} ${pad2(bjt.getUTCHours())}:${pad2(bjt.getUTCMinutes())}`
}

export function tsToPickerLocal(ts: number | null | undefined): string {
  if (!ts) return ''
  return toPickerLocal(new Date(ts * 1000).toISOString())
}

export function pickerLocalToTs(localStr: string): number {
  const iso = pickerLocalToUtcIso(localStr)
  if (!iso) return 0
  return Math.floor(Date.parse(iso) / 1000)
}

export function formatDrift(sec: number): string {
  const sign = sec >= 0 ? '+' : '-'
  const abs = Math.abs(sec)
  const days = Math.floor(abs / 86400)
  const hrs = Math.floor((abs % 86400) / 3600)
  if (days > 0) return `${sign}${days}天${hrs}小时`
  const mins = Math.floor((abs % 3600) / 60)
  return `${sign}${hrs}小时${mins}分`
}

export function formatSpanDuration(sec: number): string {
  if (!sec || sec <= 0) return '0小时'
  const days = Math.floor(sec / 86400)
  const hrs = Math.floor((sec % 86400) / 3600)
  if (days > 0) return hrs > 0 ? `${days}天${hrs}小时` : `${days}天`
  const mins = Math.floor((sec % 3600) / 60)
  return hrs > 0 ? `${hrs}小时${mins}分` : `${mins}分钟`
}

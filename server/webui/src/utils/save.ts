export const LEANCLOUD_OID_RE = /^[0-9a-fA-F]{24}$/

/** Format a save short_id for uppercase WebUI display without mutating stored values. */
export function formatSaveId(shortId: string | null | undefined): string {
  return String(shortId ?? '').trim().toUpperCase()
}

/** Return a user-facing hint when an ObjectId string is non-empty and not 24-hex, else empty string. */
export function diagnoseObjectIdInput(raw: string): string {
  const val = raw.trim()
  if (!val) return ''
  if (LEANCLOUD_OID_RE.test(val)) return ''
  if (/^\d+$/.test(val)) {
    return '检测到纯数字 ID（疑似 Tap/XDG UID），请填写 24 位十六进制 LeanCloud ObjectId'
  }
  if (val.length === 6 && /^[0-9a-zA-Z]+$/.test(val)) {
    return '看起来像 6 位玩家 ID（shortId），请填写 24 位十六进制 LeanCloud ObjectId'
  }
  return `源 ObjectId 应为 24 位十六进制字符串（当前 ${val.length} 位）`
}

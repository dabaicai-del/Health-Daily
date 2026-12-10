/* 业务日一律按 UTC+8 归日，与后端 day_of() / today_str() 保持同一口径。

   页面、缓存键、任务状态的清空边界都必须走这里。此前这些地方各自用
   `new Date().getFullYear()` 取本机日期，等于把「业务日」偷偷换成了
   「浏览器所在时区的日期」：本机时区一旦不是 UTC+8，前端就会比后端
   早或晚一天换日，表现为「刚过零点任务列表还是昨天的」「昨天完成过的
   动作今天仍显示已完成」。 */

const CN_OFFSET_MS = 8 * 60 * 60 * 1000

/** 当前业务日，形如 2026-12-10。 */
export function businessToday(): string {
  return new Date(Date.now() + CN_OFFSET_MS).toISOString().slice(0, 10)
}

/** 把 ISO 时间戳归到它所属的业务日；空值返回空串。 */
export function businessDayOf(iso: string): string {
  if (!iso) return ''
  const time = new Date(iso).getTime()
  if (Number.isNaN(time)) return ''
  return new Date(time + CN_OFFSET_MS).toISOString().slice(0, 10)
}

/** 给定时长后的业务日，用于「明日调整」这类跨天查询。 */
export function businessDayAfter(days: number): string {
  return new Date(Date.now() + CN_OFFSET_MS + days * 86_400_000).toISOString().slice(0, 10)
}

import type { ReactNode } from 'react'

/** 空态轻插图：单一 currentColor 线性描边，纸面色由 CSS 控制，不引入图标库。 */
export type EmptyArtKind = 'tasks' | 'events' | 'anomaly'

const CAPTION: Record<EmptyArtKind, string> = {
  tasks: 'FIG. E1 — 今日待办',
  events: 'FIG. E2 — 今日事件',
  anomaly: 'FIG. E3 — 异常记录',
}

function TasksArt() {
  return (
    <svg viewBox="0 0 150 100" className="empty-art-svg" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round">
        <rect x="22" y="18" width="96" height="66" rx="1.5" />
        <path d="M22 33h96" />
        <path d="M34 25h34" opacity="0.35" />
        <rect x="36" y="43" width="13" height="13" />
        <path d="M58 50h44M58 59h36M58 68h28" />
        <path d="M108 18v12" opacity="0.5" />
        <path d="M112 20v18c0 4-7 4-7 0V24" opacity="0.55" />
      </g>
      <circle className="empty-art-dot" cx="42.5" cy="49.5" r="2.2" />
    </svg>
  )
}

function EventsArt() {
  return (
    <svg viewBox="0 0 150 100" className="empty-art-svg" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round">
        <rect x="18" y="22" width="114" height="56" rx="1.5" />
        <path d="M18 34h114M18 66h114" opacity="0.35" />
        <path d="M32 22v-5M50 22v-5M68 22v-5M86 22v-5M104 22v-5M122 22v-5" opacity="0.4" />
        <path d="M32 83v-5M50 83v-5M68 83v-5M86 83v-5M104 83v-5M122 83v-5" opacity="0.4" />
        <rect x="46" y="40" width="30" height="22" strokeDasharray="3 3" />
        <path d="M84 42h28M84 50h20M84 58h25" opacity="0.35" />
      </g>
      <circle className="empty-art-dot" cx="61" cy="51" r="2.2" />
    </svg>
  )
}

function AnomalyArt() {
  return (
    <svg viewBox="0 0 150 100" className="empty-art-svg" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round">
        <rect x="18" y="14" width="114" height="66" rx="1.5" />
        <path d="M75 14v66M18 47h114" opacity="0.38" />
        <path d="M42 80v-18h14v18M49 62V46" />
        <path d="M49 52c-9-2-12-11-4-15 6 5 8 10 4 15Z" />
        <path d="M49 58c9-2 12-10 4-14-6 4-8 9-4 14Z" />
        <path d="M88 77h30v-7c-9-4-21-4-30 0Z" />
        <path d="M96 70c0-3 14-3 14 0" opacity="0.5" />
        <path d="M22 88h106" opacity="0.3" />
      </g>
      <circle className="empty-art-dot" cx="103" cy="69" r="2.2" />
    </svg>
  )
}

export function EmptyArt({ kind }: { kind: EmptyArtKind }) {
  return (
    <div className={`empty-state-art empty-state-art-${kind}`}>
      {kind === 'tasks' ? <TasksArt /> : kind === 'events' ? <EventsArt /> : <AnomalyArt />}
      <div className="fig-caption">{CAPTION[kind]}</div>
    </div>
  )
}

type EmptyStateProps = {
  kind: EmptyArtKind
  title: string
  description: string
  /** 空态给一条能走的路，避免只有说明没有出口。 */
  action?: ReactNode
}

export function EmptyState({ kind, title, description, action }: EmptyStateProps) {
  return (
    <div className="empty-state">
      <EmptyArt kind={kind} />
      <div className="empty-state-copy">
        <div className="empty-state-title">{title}</div>
        <p className="empty-state-desc">{description}</p>
        {action && <div className="empty-state-action">{action}</div>}
      </div>
    </div>
  )
}

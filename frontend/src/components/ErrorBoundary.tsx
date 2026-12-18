import { Component, type ErrorInfo, type ReactNode } from 'react'

interface Props {
  children: ReactNode
}

interface State {
  error: Error | null
}

/** 页面级错误边界：任一页面渲染抛错时给出可恢复提示，而不是整页白屏。
 *  注意它只捕获渲染期错误；事件处理函数里的异常由各页面自己 toast。 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // 保留控制台栈，便于定位；不把错误详情渲染给用户
    console.error('[Pawlogue] 页面渲染异常', error, info.componentStack)
  }

  private reset = () => {
    this.setState({ error: null })
  }

  render() {
    if (!this.state.error) return this.props.children

    return (
      <section className="section">
        <div className="card">
          <h2 className="section-title">这一页暂时没能显示</h2>
          <div className="hint" style={{ marginTop: 10 }}>
            界面遇到了一个意外问题。可以先重试；若反复出现，到「宠物」页重置演示数据后再试。
          </div>
          <div style={{ display: 'flex', gap: 12, marginTop: 16 }}>
            <button className="btn-primary" onClick={this.reset}>重新加载这一页</button>
            <button className="btn-ghost" onClick={() => window.location.assign('/')}>回到今日</button>
          </div>
        </div>
      </section>
    )
  }
}

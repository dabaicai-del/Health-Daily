import { useEffect, useState } from 'react'
import { api } from '../api/client'
import type { Dish } from '../api/types'

export default function Dishes() {
  const [dishes, setDishes] = useState<Dish[] | null>(null)

  useEffect(() => {
    api.dishes().then((r) => setDishes(r.items))
  }, [])

  return (
    <>
      <section className="section">
        <h2 className="section-title">食堂菜品表</h2>
        <div className="hint" style={{ marginBottom: 10 }}>
          菜品表是拍照识别的候选范围。表外食物不参与热量计算，只能按估算记录。
        </div>
        <div className="card" style={{ padding: 0 }}>
          {!dishes && <div className="empty">正在读取…</div>}
          {dishes?.length === 0 && <div className="empty">还没有菜品，先上传一张菜品表。</div>}
          {dishes?.map((dish) => (
            <div className="dish-row" key={dish.dish_id} style={{ padding: '12px 16px' }}>
              <div style={{ flex: 1 }}>
                <div className="dish-name">
                  {dish.name}
                  {!dish.verified && <span className="badge warn">待核对</span>}
                </div>
                <div className="dish-meta">
                  {dish.canteen} · {dish.window}
                </div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: 14, fontVariantNumeric: 'tabular-nums' }}>{dish.kcal_per_100g} kcal</div>
                <div className="dish-meta">每 100g · 标准 {dish.standard_portion_g}g</div>
              </div>
            </div>
          ))}
        </div>
      </section>
    </>
  )
}

import type { Species } from '../api/types'

/** 花纹绘制类型：决定在基础形体上叠加哪些花纹层 */
export type CoatPattern =
  | 'tabby'    // 虎斑条纹（橘猫 / 狸花）
  | 'tuxedo'   // 奶牛：大面积黑白色块
  | 'calico'   // 三花：白底 + 橘黑斑块
  | 'siamese'  // 重点色：脸耳爪尾深色
  | 'corgi'    // 柯基：白胸白脸
  | 'shiba'    // 柴犬：奶油色脸颊与眉点
  | 'golden'   // 金毛：浅金长毛
  | 'husky'    // 哈士奇：对称面部花纹
  | 'spots'    // 斑点：白底黑斑

/** 花色预设：只描述"皮肤"外观，与骨骼动作完全解耦 */
export interface CoatPreset {
  id: string
  label: string
  species: Species
  pattern: CoatPattern
  /** 毛色渐变（顶/中/底） */
  fur: [string, string, string]
  /** 腹部与嘴套浅色 */
  belly: [string, string]
  /** 花纹主色 */
  mark: string
  /** 第二花纹色（三花用） */
  mark2?: string
  /** 耳朵内侧 */
  earInner: string
  /** 虹膜外圈/内圈 */
  eye: [string, string]
  /** 描边色 */
  line: string
}

export const CAT_COATS: CoatPreset[] = [
  {
    id: 'cat_orange', label: '橘白', species: 'cat', pattern: 'tabby',
    fur: ['#f8c17e', '#eda55c', '#dd863f'], belly: ['#fffaf0', '#f2e6d1'],
    mark: '#c1742f', earInner: '#f7c0bf', eye: ['#c8912f', '#7c5416'], line: '#8a5230',
  },
  {
    id: 'cat_tabby', label: '狸花', species: 'cat', pattern: 'tabby',
    fur: ['#c2ad90', '#9d876a', '#79624a'], belly: ['#efe3cb', '#ddcbb0'],
    mark: '#51402f', earInner: '#c39a92', eye: ['#a9ab45', '#5c5a22'], line: '#5c4836',
  },
  {
    id: 'cat_tuxedo', label: '奶牛', species: 'cat', pattern: 'tuxedo',
    fur: ['#46464a', '#303034', '#1d1d20'], belly: ['#fffdf8', '#eee8dc'],
    mark: '#141416', earInner: '#8d7d7b', eye: ['#d8b558', '#8a6a1e'], line: '#17171a',
  },
  {
    id: 'cat_calico', label: '三花', species: 'cat', pattern: 'calico',
    fur: ['#fbf4e6', '#f2e7d2', '#e4d5ba'], belly: ['#fffdf7', '#f6efe1'],
    mark: '#e2913f', mark2: '#3d332b', earInner: '#e8b3a6', eye: ['#c8912f', '#7c5416'], line: '#8a6c50',
  },
  {
    id: 'cat_siamese', label: '暹罗', species: 'cat', pattern: 'siamese',
    fur: ['#f1e6d3', '#e3d2b6', '#cdb895'], belly: ['#fbf5e9', '#eadfc9'],
    mark: '#5a4636', earInner: '#b98a84', eye: ['#6fb7dc', '#2f6f96'], line: '#6a5544',
  },
]

export const DOG_COATS: CoatPreset[] = [
  {
    id: 'dog_corgi', label: '柯基', species: 'dog', pattern: 'corgi',
    fur: ['#e8b878', '#cd9250', '#b3763a'], belly: ['#fffaf0', '#f2e6d1'],
    mark: '#a9732f', earInner: '#c98d55', eye: ['#c8912f', '#7c5416'], line: '#7a5231',
  },
  {
    id: 'dog_shiba', label: '柴犬', species: 'dog', pattern: 'shiba',
    fur: ['#e8a860', '#d4883f', '#b56e2c'], belly: ['#f8e9c8', '#eddcb4'],
    mark: '#a85f28', earInner: '#c47a52', eye: ['#a9702c', '#5c3d17'], line: '#7a4f28',
  },
  {
    id: 'dog_golden', label: '金毛', species: 'dog', pattern: 'golden',
    fur: ['#f3d79c', '#e5b96f', '#c99a55'], belly: ['#faf0d6', '#efdfb8'],
    mark: '#bd8c47', earInner: '#b07e4e', eye: ['#9c6a2e', '#5c3d17'], line: '#9c7644',
  },
  {
    id: 'dog_husky', label: '哈士奇', species: 'dog', pattern: 'husky',
    fur: ['#94a2b0', '#728493', '#526573'], belly: ['#fdfcf8', '#eaeef0'],
    mark: '#374650', earInner: '#9c8886', eye: ['#7cc2e6', '#2f6f96'], line: '#3f5060',
  },
  {
    id: 'dog_spots', label: '斑点', species: 'dog', pattern: 'spots',
    fur: ['#faf6ec', '#f1ead9', '#e3dac4'], belly: ['#fffdf8', '#f2ece0'],
    mark: '#35322f', earInner: '#b9a99e', eye: ['#b08346', '#6b4a22'], line: '#6a6258',
  },
]

export const COATS: Record<Species, CoatPreset[]> = { cat: CAT_COATS, dog: DOG_COATS }

/** 按 avatar_style（花色 id）取预设，无法识别时回退到该物种默认花色 */
export function resolveCoat(species: Species, styleId?: string | null): CoatPreset {
  const list = COATS[species]
  return list.find((c) => c.id === styleId) ?? list[0]
}

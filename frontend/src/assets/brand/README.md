# Pawlogue｜微光·独白应用图标

两张主图：

- `pawnews-icon-master.png`：深墨绿圆角底 + 象牙白爪印，用于浏览器、PWA、桌面快捷方式和 Android 旧版图标。
- `pawnews-mark-master.png`：透明背景的爪印 + 绯红消息点，用于 Android 自适应前景和 maskable 背景合成。

图形概念：**爪印的掌垫同时是一个对话气泡**，右上角绯红圆点是「微光·独白」的消息；颜色只使用品牌主色板（`#1c332b` / `#f2ede2` / `#b32741`）。

不要手改生成产物，改主图后重新生成：

```powershell
python frontend/scripts/make_pwa_icons.py
python frontend/scripts/make_android_icons.py
python desktop/assets/make_desktop_icons.py
```

生成脚本需要 Pillow 和 numpy。浏览器 favicon、PWA 图标、Android mipmap 和桌面 ICO 都从这两张主图派生。

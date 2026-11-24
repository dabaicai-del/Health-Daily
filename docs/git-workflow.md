# Git 与 GitHub 日常操作手册

本文面向初次参与本项目的同学，说明从获取代码到提交改动的完整流程。按顺序阅读即可，日常只需反复执行第三节的六个步骤。

命令均在终端中执行。Windows 推荐使用 Git Bash，macOS 与 Linux 使用系统自带终端。

---

## 一、首次配置（每台电脑只做一次）

### 1.1 安装 Git

- Windows：从 <https://git-scm.com/download/win> 下载安装，全部选项保持默认即可。
- macOS：终端执行 `xcode-select --install`。
- Linux：`sudo apt install git`（Debian/Ubuntu）或 `sudo dnf install git`（Fedora）。

安装完成后验证：

```bash
git --version
```

能输出形如 `git version 2.43.0` 的版本号即安装成功。

### 1.2 设置身份信息

提交记录中会永久保留这两项信息，请填写真实姓名与常用邮箱。

```bash
git config --global user.name "张三"
git config --global user.email "zhangsan@example.com"
```

### 1.3 配置换行符（仅 Windows 需要）

避免与 macOS、Linux 同学协作时出现整文件「全篇改动」的假差异：

```bash
git config --global core.autocrlf true
```

### 1.4 配置 GitHub 访问凭证

推荐使用 SSH 方式，一次配置长期有效。先生成密钥（邮箱替换为自己的）：

```bash
ssh-keygen -t ed25519 -C "zhangsan@example.com"
```

连续按三次回车，使用默认路径且不设密码。然后查看并复制公钥内容：

```bash
cat ~/.ssh/id_ed25519.pub
```

登录 GitHub，进入 **Settings → SSH and GPG keys → New SSH key**，将复制的内容粘贴进去保存。

验证连通性：

```bash
ssh -T git@github.com
```

首次连接会提示确认主机指纹，输入 `yes` 回车。出现 `Hi 用户名! You've successfully authenticated` 即配置成功。

> 备选方案：也可使用 HTTPS 方式克隆，但每次推送需输入账号与 Personal Access Token。初次使用建议直接配置 SSH。

---

## 二、获取项目代码

首次参与项目时，将远程仓库完整复制到本地：

```bash
cd ~/Desktop
git clone git@github.com:dabaicai-del/Health-Daily.git
cd Health-Daily
```

克隆完成后，本地目录即包含全部代码与提交历史。

---

## 三、日常开发流程（核心）

每次开始工作与结束工作，按以下六个步骤执行。这是本项目最基本的工作循环。

### 步骤 1：切换到主分支

```bash
git checkout main
```

`checkout` 用于切换所在分支。`main` 是本项目的主分支，所有改动最终都要汇入这里。

### 步骤 2：拉取最新代码

```bash
git pull origin main
```

在动手写任何代码之前先执行这一步。它的作用是把远程仓库的最新改动同步到本地。**跳过这一步是新手最常犯的错误**：本地代码陈旧，提交时就会与远程冲突，处理起来比事先拉取麻烦得多。

### 步骤 3：修改代码

正常编辑文件即可，无需执行任何 Git 命令。

修改过程中可随时查看当前状态：

```bash
git status
```

该命令列出所有被修改、新增、删除的文件。建议每完成一个小功能就看一次，确认没有误改无关文件。

查看具体改动内容：

```bash
git diff
```

### 步骤 4：将改动加入暂存区

```bash
git add <文件路径>
```

例如：

```bash
git add frontend/src/pages/Today.tsx
git add docs/api.md
```

暂存区（staging area）是提交前的缓冲区。只有被 `add` 的文件才会进入下一次提交。

一次性加入本次所有改动：

```bash
git add .
```

> 注意：`git add .` 会加入当前目录下所有改动，包括你不希望提交的文件。执行前务必先用 `git status` 确认。本项目已通过 `.gitignore` 排除 `node_modules`、`dist`、`.env` 等文件，但新增的临时文件仍需自行留意。

### 步骤 5：提交改动

```bash
git commit -m "提交说明"
```

提交说明需说明「改了什么」，而非「改了哪些文件」。对比：

```bash
# 不推荐
git commit -m "修改"

# 推荐
git commit -m "fix: 修正事件重复确认会重复建单的问题"
```

本项目采用约定式提交前缀，请对照使用：

| 前缀 | 用途 | 示例 |
|---|---|---|
| `feat` | 新增功能 | `feat: 首页增加摄像头实景模块` |
| `fix` | 修复缺陷 | `fix: 修正任务重复结算积分的问题` |
| `docs` | 文档改动 | `docs: 补充 AI 网关的降级说明` |
| `style` | 格式调整，不影响逻辑 | `style: 统一卡片圆角数值` |
| `refactor` | 重构，不改变外部行为 | `refactor: 拆分形象骨架的状态映射` |
| `chore` | 构建、依赖、配置等杂项 | `chore: 升级 Vite 至 5.4` |

### 步骤 6：推送到远程仓库

```bash
git push origin main
```

该命令将本地提交上传到 GitHub。推送成功后，在网页上刷新仓库即可看到改动。

**至此完成一轮完整的工作循环。** 下次继续开发时，从步骤 1 重新开始。

---

## 四、分支协作（多人同时修改时使用）

若多人同时修改同一批文件，直接在 `main` 上开发容易互相覆盖。此时应为自己的功能建立独立分支。

### 4.1 新建并切换到分支

```bash
git checkout -b feature/camera-night-mode
```

`-b` 表示新建分支。分支命名建议使用 `feature/功能名` 或 `fix/问题名`。

### 4.2 在分支上正常开发

流程与第三节完全一致：`add` → `commit` → `push`。推送时目标是自己的分支：

```bash
git push -u origin feature/camera-night-mode
```

`-u` 只需在首次推送时添加，作用是把本地分支与远程分支关联，此后直接 `git push` 即可。

### 4.3 提交合并请求

推送成功后，GitHub 页面会提示 **Compare & pull request**，点击后填写改动说明，请求合并到 `main`。等待他人审阅后合并。

### 4.4 合并完成后清理分支

```bash
git checkout main
git pull origin main
git branch -d feature/camera-night-mode
```

---

## 五、常见问题处理

### 5.1 推送被拒绝：`Updates were rejected`

原因：远程仓库有你本地没有的提交，通常是同事先推送了代码。

处理：

```bash
git pull origin main
```

若自动合并成功，再执行 `git push origin main` 即可。若提示冲突，见 5.2。

### 5.2 出现冲突（Conflict）

`git pull` 后提示 `Automatic merge failed; fix conflicts`，说明你与同事修改了同一文件的同一区域。处理步骤如下：

**第一步**：查看冲突文件清单

```bash
git status
```

列在 `Unmerged paths` 下的即为冲突文件。

**第二步**：打开文件，找到冲突标记

```
<<<<<<< HEAD
你本地的代码
=======
远程仓库的代码
>>>>>>> origin/main
```

**第三步**：人工决定保留哪一版（或融合两者），删除 `<<<<<<<`、`=======`、`>>>>>>>` 三行标记。

**第四步**：确认文件可正常运行后提交

```bash
git add <冲突文件路径>
git commit -m "merge: 解决 Today.tsx 的冲突"
git push origin main
```

> 原则：冲突不可怕，但绝不可在未理解双方意图的情况下随意选择一边。若不确定，请联系改动该文件的同学共同确认。

### 5.3 提交后发现漏了文件

```bash
git add <遗漏的文件>
git commit --amend --no-edit
```

`--amend` 将新内容并入上一次提交，`--no-edit` 表示沿用原提交说明。

> 注意：仅在**尚未推送**时使用。已推送的提交执行 `amend` 会造成本地与远程历史不一致。

### 5.4 撤销未提交的修改

撤销某个文件的改动，恢复为上次提交时的状态：

```bash
git checkout -- <文件路径>
```

撤销全部未提交改动（**慎用，不可恢复**）：

```bash
git restore .
```

### 5.5 误将文件加入暂存区

```bash
git restore --staged <文件路径>
```

该命令仅把文件移出暂存区，不会删除你对文件内容的修改。

### 5.6 查看提交历史

```bash
git log --oneline -10
```

查看最近 10 条提交记录，每行一条，含提交编号与说明。

### 5.7 需要回到某个历史版本查看代码

```bash
git log --oneline
git checkout <提交编号>
```

查看完毕后返回最新代码：

```bash
git checkout main
```

---

## 六、本项目特别约定

1. **严禁提交密钥文件**。`backend/.env`、`frontend/.env.local` 包含 API Key，已被 `.gitignore` 排除。若需说明配置项，修改 `.env.example` 模板文件，不要提交真实密钥。

2. **不要提交构建产物**。`node_modules/`、`frontend/dist/` 均已在忽略列表中。若发现这些目录出现在 `git status` 中，说明 `.gitignore` 被误改，请先确认再操作。

3. **美术资源需归档**。生成的原始图片放入对应 `sources/` 目录，运行时切片放 `rig/`，中间产物不入库。

4. **提交前自检**。至少执行以下三项，确保改动未破坏他人工作：

   ```bash
   cd frontend && npm run build        # 前端构建通过
   cd backend && python smoke_test.py  # 接口冒烟测试通过
   git status                          # 确认无多余文件
   ```

5. **一次提交只做一件事**。若同时修改了功能与文档，建议分两次提交，便于回溯与回滚。

---

## 七、命令速查表

| 目的 | 命令 |
|---|---|
| 查看当前状态 | `git status` |
| 查看具体改动 | `git diff` |
| 拉取最新代码 | `git pull origin main` |
| 添加指定文件 | `git add <路径>` |
| 添加全部改动 | `git add .` |
| 提交 | `git commit -m "说明"` |
| 推送 | `git push origin main` |
| 查看历史 | `git log --oneline -10` |
| 新建分支 | `git checkout -b <分支名>` |
| 切换分支 | `git checkout <分支名>` |
| 撤销文件改动 | `git checkout -- <路径>` |
| 移出暂存区 | `git restore --staged <路径>` |

---

## 八、学习资料

- 官方文档（含中文）：<https://git-scm.com/book/zh/v2>
- 交互式练习，可在浏览器中模拟分支与冲突操作：<https://learngitbranching.js.org/?locale=zh_CN>
- GitHub 官方入门：<https://docs.github.com/zh/get-started>

遇到无法解决的问题时，请保留完整的终端报错信息再进行询问——报错文本本身就是排查问题的主要依据。

# Personal Dotfiles (`~/dotfiles`)

零第三方依赖（仅需 Python >= 3.8 标准库）的个人开发环境迁移与多机同步框架：

- **设计风格**：`fishros/install` 插件化架构与交互菜单 + `dotfiles` 配置分离与软链管理
- **跨平台核心层**（`core/`）：Linux / macOS / BSD 通用（Zsh、Tmux、Vim、Git/Delta、现代 CLI）
- **桌面层**（`desktop/`）：VS Code / Cursor（JSONC 键级合并，保留本机路径）、Typora、Terminator、Guake、gedit（自动探测 Ubuntu 22.04 `gtksourceview-4` 与 24.04 `libgedit-gtksourceview-300` / `gtksourceview-5`）、GNOME（D-Bus 感知 + 精选无历史泄漏的 `dconf`）
- **安全兜底**：禁止 `sudo ./run.py`、所有变更前自动时间戳备份并生成一键 `restore.sh`、内置敏感词/内网 IP/硬编码路径扫描与 Git `pre-commit` 钩子

---

## 效果预览

| GNOME 暗色毛玻璃桌面（Fluent-round-Dark + Colloid-Dark + Fastfetch / eza） | 终端效率链（零插件 Catppuccin Mocha Tmux + git-delta + bat + eza） |
| :---: | :---: |
| ![GNOME Desktop Showcase](docs/assets/desktop-hero.webp) | ![Tmux and Git Delta Showcase](docs/assets/tmux-delta-showcase.webp) |

---

## 快速使用

```bash
cd ~/dotfiles

# 1. 交互式菜单（类似 fishros）
./run.py

# 2. 只读体检（不改任何文件）
./run.py --check

# 3. 预览模式（零磁盘写入）
./run.py --dry-run --profile cli

# 4. 服务器 / 纯 CLI 机器（跨 Linux / macOS）
./run.py --profile cli

# 5. 完整桌面开发机（含 IDE + 桌面应用 + GNOME + 精简软件）
./run.py --profile desktop

# 6. 单项同步（例如同步 Vim / Tmux / Git 到另一台机）
./run.py --only vim,tmux,git

# 7. 部署可选系统底层脚本到 ~/bin（默认不执行，不静默修改 GRUB/GDM）
./run.py --only system
```

## 离线资源包（解决 GitHub 慢/断网）

在已配置好的机器上打包字体、主题、图标和 CLI 二进制：

```bash
./pack_assets.py -o /tmp/dotfiles-assets.tar.gz
```

传到新机器后直接离线安装：

```bash
./run.py --profile desktop --assets-tar /tmp/dotfiles-assets.tar.gz
```

也可以通过环境变量设置镜像前缀：`GH_PROXY=https://your-mirror ./run.py --profile cli`。

## 反向快照 & 脱敏检查

平时新增了 VS Code/Cursor 扩展或调整了 GNOME 外观后：

```bash
./run.py --snapshot       # 导出最新清单 & 安全 dconf，并自动做脱敏扫描
./run.py --scan-secrets   # 单独运行敏感信息与硬编码路径扫描
```

## 机器本地覆盖（永不入库）

- `~/.zshrc.local`：公司环境变量、ROS/CUDA/Go 路径、代理、私有别名
- `~/.gitconfig.local`：本机 `[user]`、凭据、内网仓库镜像
- `~/.tmux.conf.local`：单机专属 tmux 微调

## 自动化测试（100% 隔离 `$HOME`，不碰宿主机）

```bash
python3 -m unittest discover -s tests -v
```

# Ubuntu 24.04 双显卡笔记本深度优化与复现清单

本清单沉淀自 **Ubuntu 24.04 LTS + GNOME 46 (X11) + Intel Raptor Lake / NVIDIA RTX 4060** 混合显卡开发笔记本的实测调优经验，重点覆盖**功耗睡眠、内存抗高压、日志降噪、桌面主题与高频快捷键**。

对应的一键脚本已收录在：
- `configs/system/scripts/apply-ubuntu-tuning.sh`（支持 `--dry-run` 预览，硬件自动探测）
- `configs/system/scripts/toggle-app.sh`（微信 / 飞书全局显隐与托盘唤醒）
- `configs/system/scripts/auto-refresh-rate.py`（插电 240Hz / 拔电 60Hz 自动切换，走 Mutter D-Bus 保留 100% 缩放）

---

## 一、快速复现

```bash
# 1. 部署脚本到 ~/bin
./run.py --only system

# 2. 预览系统级调优变更（只读）
~/bin/apply-ubuntu-tuning.sh --dry-run

# 3. 执行系统级调优（幂等，自动探测 NVIDIA 与 Realtek 网卡）
sudo ~/bin/apply-ubuntu-tuning.sh
```

---

## 二、已验证的系统调优项

| 类别 | 配置文件 / 动作 | 核心参数与收益 |
| :--- | :--- | :--- |
| **混合显卡模式** | `sudo prime-select on-demand` | 内屏物理直连 Intel 核显，保持 `eDP-1` 100% 缩放与零拷贝渲染；RTX 4060 平时空闲显存 ~15 MiB，按需 CUDA / PRIME offload |
| **NVIDIA S0ix 睡眠** | `/etc/modprobe.d/nvidia-s0ix.conf` | `options nvidia NVreg_EnableS0ixPowerManagement=1` + `update-initramfs -u`，启用 RTD3 + S0ix 断电 |
| **有线网卡省电** | `/etc/udev/rules.d/90-r8169-power.rules` | Realtek `10ec:8168` 自动 `power/control=auto`，未插网线时自动进入 `suspended` |
| **压缩内存 zram** | `/etc/systemd/zram-generator.conf` | `zram-size = ram / 2`、`zstd`、`swap-priority = 100`；平时零开销，内存高压时优先压缩换出不碰 SSD |
| **开发者 sysctl** | `/etc/sysctl.d/99-dev-tuning.conf` | `fs.inotify.max_user_watches=524288`、`max_user_instances=1024`、`vm.swappiness=60`、`vm.page-cluster=0` |
| **日志限流** | `/etc/systemd/journald.conf.d/99-limit.conf` | `SystemMaxUse=200M`，防止 `/var/log/journal` 膨胀至数 GB |
| **后台服务降噪** | 按需启停本地 `k3s`；降低 `tailscaled` / `sing-box` 日志级别 | 消除后台常驻 CPU 占用与日志风暴 |
| **Qt5 暗色主题** | `~/.config/environment.d/90-qt5ct.conf` | `QT_QPA_PLATFORMTHEME=qt5ct`，让 Qt5 应用在 GNOME 会话中自动套用暗色配色 |
| **屏蔽屏幕阅读器** | `screen-reader-enabled=false` + `orca-autostart.desktop` (`Hidden=true`) | 停用 `orca` 自启，同时保留 `toolkit-accessibility=true` 以兼容桌面自动化 |

---

## 三、Ubuntu 24.04 默认已达最优（勿重复折腾）

实测以下内核与系统能力在 Ubuntu 24.04 上已原生开启且无冲突，**不要叠装同类工具**：

- **CPU 调度器**：Linux 6.8 已默认使用 **EEVDF**。
- **内存回收**：**MGLRU**（`/sys/kernel/mm/lru_gen/enabled = 0x0007`）已全开。
- **OOM 保护**：`systemd-oomd` 已启用，无需再叠装 `earlyoom`。
- **温控与电源**：`thermald` + `power-profiles-daemon` 正常工作，**切勿与 `TLP` / `auto-cpufreq` 混装**。
- **NVMe 存储**：I/O 调度器默认 `[none]`、`fstrim.timer` 已启用、`relatime` 挂载。

---

## 四、踩坑禁区备忘

1. **不要强制开启 `mem_sleep_default=deep` (ACPI S3)**：现代面向 Windows 11 Modern Standby 的笔记本（如 HP OMEN Transcend 16-u0xxx）虽在 ACPI 暴露 `deep`，但固件未实现有效 S3 唤醒，强制 `deep` 会导致合盖永久黑屏死机。应坚持默认 **`s2idle` + NVIDIA S0ix**。
2. **不要关闭 Secure Boot（双系统）**：Windows 侧可能触发 BitLocker 恢复；在 `lockdown=integrity` 下 `intel_pmc_core` 仍可正常读取诊断寄存器。
3. **不要使用 `rtcwake -m freeze` 直接测试带 NVIDIA 驱动的睡眠**：直接写 `/sys/power/state` 会绕过 `nvidia-suspend.service` 导致驱动拒绝挂起（`error -5`）。正确测试方式为：
   ```bash
   sudo rtcwake -m no -s 25 && sudo systemctl suspend
   ```
4. **S0ix / `Package C10` 快速体检命令**：
   ```bash
   D=/sys/kernel/debug/pmc_core
   sudo cat "$D/package_cstate_show"
   sudo cat "$D/slp_s0_residency_usec"
   sudo cat "$D/substate_residencies"
   ```
   注：带 NVIDIA 的机器通过 `systemctl suspend` 睡眠后，可重点确认 `Package C10` 计数器正常增长，并结合拔电合盖实测的每小时掉电百分比评估真实待机功耗。

---

## 五、GNOME 全局快捷键（微信 / 飞书）

将 `toggle-app.sh` 部署后，在 GNOME 自定义快捷键中绑定：

- **微信 (`Ctrl+Alt+W`)**：`~/bin/toggle-app.sh wechat`（或 `~/.local/bin/toggle-app.sh wechat`）
- **飞书 (`Ctrl+Alt+Q`)**：`~/bin/toggle-app.sh feishu`（或 `~/.local/bin/toggle-app.sh feishu`）

---

## 六、插电 / 电池自动切换刷新率（240Hz / 60Hz）

`auto-refresh-rate.py` 通过 GNOME Mutter D-Bus（`org.gnome.Mutter.DisplayConfig`）切换刷新率，避免直接调 `xrandr` 触发 GNOME 200% HiDPI 缩放回退；事件监听基于 UPower `OnBattery` + systemd-logind `PrepareForSleep`，支持开机自启与休眠唤醒后自动校正：

```bash
install -Dm755 configs/system/scripts/auto-refresh-rate.py ~/.local/bin/auto-refresh-rate.py
# 配置 ~/.config/systemd/user/auto-refresh-rate.service (WantedBy=graphical-session.target)
systemctl --user daemon-reload
systemctl --user enable --now auto-refresh-rate.service
```

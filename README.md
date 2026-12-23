# WB ADB Screen

Home Assistant 自定义集成：**按 MAC 自动校准 IP + 纯 Python ADB 实时截屏**，适用于 Android TV / 坚果投影等开启了 ADB 调试的设备。

## 为什么做这个

- 电视/投影的 DHCP IP 会变，写死 IP 迟早失效；本集成以设备 MAC 为唯一身份，自动重新定位 IP。
- HAOS 是 Alpine 系统，没有 glibc 加载器，Google 官方 `adb` 二进制无法运行；本集成使用纯 Python 的 `adb-shell[async]`，无需外部二进制。
- 提供按需实时抓图 HTTP 接口，可直接在仪表盘 / 3D 户型中作为 `<img src>` 使用，点击即抓一帧。

## 功能

- **MAC 自动发现 IP**：依次查 `/proc/net/arp` → HA 设备注册表 / `device_tracker` → 备用 IP；连接后校验设备 MAC，防止 IP 被其他设备占用时误切。
- **实时 ADB 截屏**：`screencap -p`，并发锁保护，失败自动重连并重新校准 IP。
- **显示画面自动唤醒（v2.1.0）**：投影进入休眠/熄屏状态时 `screencap` 会返回全黑 PNG（约 10 KB）。抓图前若检测到「DLP 未点亮 / 设备休眠」，自动调用 HA 的开机/唤醒按钮实体，等 DLP 点亮（`jmgo.dlp.enable=1`）后再抓图；若仍黑则自动降级尝试 `input keyevent 224/82`，确保拿到真实画面。
- **image 实体**：周期性刷新（默认 0 秒 = 关闭，仅按需抓图）。
- **sensor 实体**：当前解析到的 IP、校准方式、设备型号、最近抓图时间、最近错误。
- **服务 `wb_adb_screen.capture`**：手动触发一次抓图。
- **HTTP 接口**：`GET /api/wb_adb_screen/capture` 返回 PNG（`Cache-Control: no-store`）；`GET /api/wb_adb_screen/status` 返回 JSON 状态。

## 安装

### Home Assistant 2026.11 及以上（内置 Marketplace，推荐）

从 2026.11 起 HACS 已内置为原生 **Marketplace**，独立 HACS 集成会被 HA 阻止安装。

1. 设置 → 市场（Marketplace）→ 右上角「Add from link / 添加链接」：
   `https://github.com/michaelggr/wb-adb-screen`，类型选「集成（Integration）」。
2. 打开仓库页 → 安装最新版本（`v2.1.0`）。
3. 重启 Home Assistant。
4. 设置 → 设备与服务 → 添加集成 → 搜索 **WB ADB Screen**，填写设备 MAC（可留空自动发现）、备用 IP、ADB 端口（默认 5555）、唤醒/开机按钮实体（默认已适配坚果 O3 的 BLE 本地开机按钮）以及是否「抓图前自动唤醒显示画面」。

### Home Assistant 2026.10 及以下（HACS）

1. HACS → 集成 → 右上角三点 → 自定义存储库 → 添加：
   `https://github.com/michaelggr/wb-adb-screen`，类别选「集成」。
2. 在 HACS 中搜索 **WB ADB Screen** 并安装。
3. 重启 Home Assistant，然后按上面第 4 步配置。

设备需先开启 ADB 调试并在首次连接时点「允许 USB 调试」。以坚果投影为例：
`adb connect 192.168.0.202:5555` 后可在 `getprop` 中查到 MAC 与 `ro.serialno`。

## 关于全黑画面

坚果 O3 等投影在休眠/光源关闭时 `jmgo.dlp.enable=0`，系统 `screencap -p` 会返回一张全黑 1920×1080 PNG（约 10 KB），但投影本机应用仍可正常保存非黑画面。这不是 `FLAG_SECURE`/HDCP 限制，而是「显示画面未开启」。v2.1.0 起集成会在抓图前自动唤醒投影并确认 DLP 点亮，再输出真实画面；`/api/wb_adb_screen/status` 中的 `dlp_enable`、`power_state`、`blank` 字段可用于诊断。

## YAML 方式（可选）

```yaml
wb_adb_screen:
```

写入 `configuration.yaml` 会自动以默认 MAC 创建配置条目（也可在 UI 中修改）。

## 抓图接口用法

```html
<img src="http://<ha-host>:8123/api/wb_adb_screen/capture" />
```

需带 HA 认证；若用于页面内嵌且已登录 HA，同源请求自动带 Cookie/Token。

## 依赖

`adb-shell[async]==0.4.4`（由 HA 在安装集成时自动装到 `/config/deps`）。

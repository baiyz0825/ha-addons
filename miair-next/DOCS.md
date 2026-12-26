# MiAir Next

将小米小爱音箱暴露为局域网 **DLNA / AirPlay / Spotify Connect** 播放器的 Home Assistant 加载项封装，直接运行 `baiyz0825` fork 的修复版镜像 `ghcr.io/baiyz0825/miair-next:latest`。

## 使用说明

1. 安装并启动本加载项（默认使用宿主机 `host` 网络模式，Web 端口为 `8300`）。
2. 点击加载项页面的 **打开 Web UI**（或浏览器访问 `http://homeassistant.local:8300`）。
3. 首次进入设置管理员密码后，扫码登录小米账号并勾选需要接入的小爱音箱。
4. 若配合 **Music Assistant** 做全屋同步播放，建议在 MiAir Next 内主要启用 **DLNA**，由 Music Assistant 的 **AirPlay Receiver** 插件统一对 iPhone 广播单台与群组。

## 升级方式

更新 `baiyz0825/miair-next` 并等待 GitHub Actions 发布新镜像后，修改 `miair-next/config.yaml` 中的 `version` 并推送到 GitHub，HA 商店刷新即可提示更新。

# Custom Home Assistant Add-ons

个人维护的 Home Assistant 加载项仓库，用于将外部纯 Docker 镜像以标准 HA Add-on 形式纳入应用商店管理（基于 `baiyz0825/miair-next` 修复版镜像）。

## 添加方式

1. 在 Home Assistant 中进入 **设置 → 加载项 → 应用商店**
2. 点击右上角 `⋮` → **仓库**
3. 添加本仓库地址：`https://github.com/baiyz0825/ha-addons`

## 当前包含的加载项

- [`miair-next`](./miair-next)：让小米小爱音箱支持 DLNA、AirPlay 与 Spotify Connect（镜像：`ghcr.io/baiyz0825/miair-next:latest`）

## 后续新增其他镜像

在仓库根目录新建独立子目录（例如 `my-app/`），放入对应的 `config.yaml`（必要时附带 `DOCS.md`）并提交推送，然后在 HA 应用商店点击刷新即可识别。

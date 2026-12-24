# FkstClient v1.12.2

相对 v1.12.1 的功能版：接入官方 2.6.3 的新版统一 API 通道，
**硬币兑换勋章复活**，登录一步到位。

## 新功能

### 硬币兑换勋章（「我的」页）

- 硬币卡新增「兑勋章」按钮：弹窗里显示当前硬币 / 当前勋章，
  输入要换的勋章数，直接调 `ExchangeSTCoin`。
- 失败时原样展示服务端文案（例如「硬币数量不足，兑换失败」），
  成功后自动刷新硬币与勋章余额。
- 兑换比例由服务端按 `count` 结算（客户端不猜、不写死）。

> 为什么之前做不了：v1.12.1 里 `ExchangeSTCoin` 永远回
> 「硬币兑换勋章功能已全面升级，请APP升级最新版本了解详情」。
> 这次实测发现**不是接口下线，是老的签名通道被拒** —— 换到新版统一通道后
> 接口正常走业务校验（返回「硬币数量不足」而不是「请升级」）。

### 我的页显示勋章余额

- 勋章余额按 `STMedalDetails` 流水估算：tab=1「获得」之和 − tab=2「消耗」之和。
- 数据与 `ExchangeSTMedal` 的「勋章数量不足」判定一致（本账号 1 获得 − 1 消耗 = 0）。

## 协议层

### 新版统一 API 通道（官方 2.6.3 / versionCode 205）

| 项 | 值 |
|---|---|
| `api_key` | `d5f020…1633ba` |
| `app_v` / `app_c` | `2.6.3` / `205` |
| 签名 | `api_sig = HMAC-SHA256(key = 静态盐 + loginToken, data = 字典序 k+v)`，小写 hex |

- 老通道（v1，MD5 + `SIGN_SECRET`）继续有效，新旧可混用；客户端是
  **老接口继续走 v1，登录 + 兑换走新通道**。
- ⚠️ 踩坑：设计稿 `api_sec.json` 里给的「新静态盐」被服务端判「非法请求2」，
  实际认的是旧版那串盐 `ffe5688f…22ec77668983f2d66`（配 2.6.3 也通过）。
  客户端常量记在 `Constants.YEX_STATIC_SALT`。

### 登录：一次拿全凭据

`YEXAccountLoginByPhoneNumber`（RSA-PKCS1 包 AES-256-GCM 信封）解出来的账号对象
同时带 `mid / unionid / openid / loginToken / tokenSeed / deviceToken`，
不再需要 `STAccountLogin3` + 补一次 YEX 登录。
新通道登录失败时会自动回落到老通道，不阻塞登录。

## 其他

- 新增 `tools/probe_newapi.py`：新版统一通道探测工具（只读，凭据只走环境变量、不落盘）。
- `API_RESEARCH.md` 新增第二十节：新通道签名、盐的坑、兑换实测、211 个端点盘点。
- 已知限制里删掉了「硬币兑换勋章做不了」，改为已解决。

## 安装

下载 `FkstClient-v1.12.2-release.apk` 覆盖安装即可（不会丢登录态）。

- 包名：`com.tb.fkst`
- versionCode 20 / versionName 1.12.2
- 体积：11,001,226 字节
- SHA256：`a94b7baa97ec9e92097ef7c43f029226249e9bc6fb6eb951cd322a4380a6dfe9`
- 签名与 v1.9.0 ~ v1.12.1 一致（`CN=Android Debug`，SHA256 `7bda1ee8…97de`），可直接覆盖升级

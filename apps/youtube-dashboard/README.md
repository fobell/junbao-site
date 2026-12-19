# YouTube 双频道运营台
独立 Compose 应用。沿用文藏的容器网关和外部网络，不进入公开目录。无宿主机映射端口。
## 架构与数据流
浏览器 HTTPS → Caddy → junbao-prompt_default / youtube-dashboard-api → 非 root Python 单实例 8080 → SQLite 私有卷。仅登录入口和登录提交公开。12 小时签名会话需进程内有效记录，重启失效。POST 校验来源，OAuth state 绑定会话、频道、10 分钟一次性。禁止代理记录回调查询串和 Cookie。单实例全局登录限速，建议在网关另设 IP 限速。卷内含明文 refresh token，限制宿主机和备份访问。
后台串行分页读 uploads，50 条批查 Data API，按频道和视频逐日拉 Analytics，首次从建号或发布日开始，后续重拉最近 10 天。逐视频调用随片量增长，留意配额。按太平洋日历统计至昨日，Analytics 有延迟。当前订阅、累计与快照不受日期筛选。均值按播放量加权，Shorts 口径可能与 Studio 有偏差。YPP 按各频道近 365 日当前公开长片观看时间估算，不能排除广告或历史可见性变化，以 Studio 获利页为准。按 Analytics 内容类型分类，无报表时短视频待判。24h/7d/28d 对比目标时刻之前最多 4 小时内最近快照。快照长期保留，监控磁盘。
## 启动及变量
Python 3.11+、OpenSSL。运行 python3 -m unittest -v。开发机 python3 setup.py --local，然后
```
openssl req -x509 -newkey rsa:2048 -nodes -days 7 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout data/dev.key -out data/dev.pem
set -a; . ./data/runtime.env; set +a
python3 server.py --local
```
仅回环 https://localhost:8443，信任自建开发证书，禁止关闭 Secure。生产首次 sudo ./deploy.sh 会交互创建 /etc/junbao-yt/runtime.env (0600)，可先不填 Google。ORIGIN 必须为实际 HTTPS 源，无末尾斜线。PASSWORD_HASH、SESSION_KEY 由 setup 生成。DATA_DIR=/data 映射 /var/lib/junbao-yt (0700 UID 10001)。SYNC_HOURS=3 可改 2–4。GOOGLE_CLIENT_ID、GOOGLE_CLIENT_SECRET 仅在服务器编辑。NOTION_TOKEN 可空，仅给目标库读取权限。REVENUE_CHANNELS 可空，获利后填逗号分隔的频道名（不含 @），重新授权以增加 monetary scope。更改环境后重新部署。勿在聊天、仓库、日志或 docker compose config 输出暴露密钥。
## Google 一次配置
1. https://console.cloud.google.com/ 建项目，API 和服务启用 YouTube Data API v3 与 YouTube Analytics API。
2. Google Auth Platform 设置 Branding、支持邮箱、Audience External，测试用户加入两频道管理账号。Data Access 加 https://www.googleapis.com/auth/youtube.readonly 和同前缀 yt-analytics.readonly，获利后才加 yt-analytics-monetary.readonly。外部测试模式 refresh token 可能 7 天过期，长期使用按控制台要求发布并处理验证。
3. Clients 创建 Web application，授权重定向 URI 精确填 https://yt.junbao.ai/oauth/callback ，本地另加 https://localhost:8443/oauth/callback 。服务器填上两项 Google 变量后重新部署。登录后逐个授权，选择正确品牌频道，第一频道校验固定 ID，第二按 handle 查询并锁定 ID。核对两个频道摘要、最近同步、单片指标与 Studio 同一日期。无需提供密码给开发者。
## 发布与回滚
Ubuntu，Docker Compose v2、python3、curl、flock。先将 yt.junbao.ai DNS 指向现有网关。主站同步只发布 site。首次在服务器从已核验的提交提取独立副本，替换下方 SHA。不要直接在同步目录中启动。
```bash
sudo -i
REV=已核验的完整提交SHA
set -eo pipefail
git -C /opt/junbao-site fetch origin main
mkdir -p /opt/youtube-dashboard
git -C /opt/junbao-site archive "$REV:apps/youtube-dashboard" | tar -x -C /opt/youtube-dashboard
cd /opt/youtube-dashboard
bash deploy.sh deploy "$REV"
```
脚本在现有外部网络寻找唯一挂载 /etc/caddy/Caddyfile 且包含 tools.junbao.ai 的网关，先校验合并配置，备份至 /etc/junbao-yt，再原位写入保持 inode。首次 reload 或公网检查失败且配置仍等于候选时恢复备份。已有不同域名配置、网络不匹配或找不到挂载时停止，请人工核实。复核主站、提示词站和文藏。更新前另存旧代码和卷（停服完整备份或 SQLite backup），保留原镜像。修改凭证后用 bash deploy.sh 生成新版本。
回退 sudo ./deploy.sh rollback 旧标签。初次撤销先从挂载文件原位移除新增的 yt 站点块 并验证重载，再 docker compose stop。保留卷与密钥，禁止 down -v。若需恢复旧库，停服务另存当前卷后恢复配套备份及属主。撤权可在 Google 账号安全页撤销。

## 验收与可选模块
运行 python3 smoke.py --headless-api（额外需要 Node 18+ 和 OpenSSL），会用一次性 HTTPS 证书与模拟频道验证真实登录、接口及前端筛选逻辑。完整浏览器验证运行 python3 smoke.py（需 Playwright 和 /usr/bin/chromium）。不在生产目录生成测试库。
Notion 仅 POST query 读取指定数据源的 Video ID、期号、冷备与清理状态、本地已彻底删除；关闭开关后不展示。CSV 仅支持按视频汇总、英文或部分中文表头，单次最多 2 MB。英文列 Content,Impressions,Impressions click-through rate (%)，CTR 填百分数如 4.5。每条视频只保留最后一次导入及区间。收益 USD，RPM 为预估收益除以播放量乘 1000；缺报表时隐藏收益卡片。未使用 Studio 抓取。
正式使用前在目标主机实测容器、代理和 Google 认证。启动时预期单进程；不要横向扩容。数据较多时全量日报响应和首次同步可能耗时，先观察内存与 API 用量。

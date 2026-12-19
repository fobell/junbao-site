# YouTube 双频道运营台
独立 Compose 应用。沿用文藏的容器网关和外部网络，不进入公开目录。无宿主机映射端口。
## 架构与数据流
浏览器 HTTPS → Caddy → junbao-prompt_default / youtube-dashboard-api → 非 root Python 单实例 8080 → SQLite 私有卷。匿名访问仅允许登录和三个固定说明页。12 小时签名会话需进程内有效记录，重启失效。POST 严格校验来源。登录页和看板表单使用 same-origin，避免浏览器发送 Origin null，回调保持 no-referrer，OAuth state 绑定会话、频道、10 分钟一次性。禁止代理记录回调查询串和 Cookie。单实例全局登录限速（5 分钟内 8 次失败），建议在网关另设 IP 限速。卷内含明文 refresh token，限制宿主机和备份访问。
后台串行分页读 uploads，按 ID 去重。遇到分页重叠或条数不足时，从频道 Analytics 播放量前 200 的视频补充候选，并保留已知 ID 重新核对。每 50 条批查 Data API，仅接受所属频道匹配的结果。如果公开数仍然不足，页面会提示。按频道和视频逐日拉 Analytics，首次从建号或发布日开始，后续重拉近 10 天。逐视频调用随片量增长，遇到日配额耗尽暂停至太平洋时间次日，限流暂停 15 分钟。调度器启动即执行一次，此后默认每 24 小时执行一次。频道摘要、快照和 Analytics 普通观看时长共用此周期。手动「立即同步」仍可用，不改变下一次定时任务。Studio 获利记录独立维护。

请求截止太平洋时间昨天。Analytics 有延迟，近 7、28、90 天以所选频道最新可用报表的共同截止日倒推，页面标明实际日期。区间卡片、类型和单片汇总优先使用整段查询，单片每 200 条批取。无类型筛选时，趋势采用不拆类型的逐日报表。区间和逐日的取整、分类口径可能不同。同一轮的区间缓存、日报和快照在一个事务中更新。缓存尚未就绪时回退到日报合计。合并均值按播放量加权，Shorts 口径可能与 Studio 有偏差。

当前订阅、累计与快照不受日期筛选。Analytics 普通观看时长继续自动同步，按所选日期和形态汇总。内容类型兼容 videoOnDemand、shorts 和大写枚举，无报表时待判。24h/7d/28d 增量取目标时刻前 4 小时内距离最近的快照。每日同步时还允许目标时刻后 15 分钟内的快照，避免两频道串行请求耗时变化导致缺失。快照长期保留，监控磁盘。

### Studio 获利进度
频道卡片按 YouTube Studio 获利页的近 365 天有效观看小时数显示 4,000 小时目标。点击「Studio 获利」核实频道身份，在「填写记录」或「更新记录」中输入该页的统计截止日期和整数小时数。使用页面注明的日期，避免误填核对当天。无记录显示「待核对」。日期、形态筛选和自动同步均不改变该值。

记录经登录和同源验证后写入本机 SQLite 的 studio_earn 表，按绑定的频道 ID 分开保存。仅保留各频道最近一条，允许同日更正和后续时长下降，拒绝早于已记录日期、晚于太平洋时间当天或与绑定频道不符的输入。无需增加 Google 权限。升级时自动建表，旧版应用会忽略新表。
### OAuth 公开说明与授权时效
另有三个无需登录的固定说明页，分别是 GET /about、/privacy、/terms。页面不读取数据库、授权状态、Cookie 或查询参数。首页、应用资源、OAuth 发起和回调及所有数据接口继续要求登录。公开说明中的只读范围和用途与当前私人配置一致，若变更数据用途或增加收益权限，先更新说明。

正式发布前，在 Google Auth Platform 的 Branding 中填写同域名的三个说明页链接。在 Audience 切换至 In production 后重新授权两个频道，避免沿用测试期间签发的刷新凭证。回调只接受与请求完全一致的权限集，按频道在 status 表中记录授权时间和 Google 明确返回的刷新凭证到期时间。限时授权会在看板上提示，未返回到期时间不代表永远有效。
## 启动及变量
Python 3.11+、OpenSSL。运行 python3 -m unittest -v。开发机 python3 setup.py --local，然后
```
openssl req -x509 -newkey rsa:2048 -nodes -days 7 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout data/dev.key -out data/dev.pem
set -a; . ./data/runtime.env; set +a
python3 server.py --local
```
仅回环 https://localhost:8443，信任自建开发证书，禁止关闭 Secure。生产首次 sudo ./deploy.sh 会交互创建 /etc/junbao-yt/runtime.env (0600)，可先不填 Google。也可在受保护的 SSH 标准输入管道中执行 python3 setup.py --password-stdin 初始化，勿将口令放在命令行、日志或环境变量。ORIGIN 必须为实际 HTTPS 源，无末尾斜线。PASSWORD_HASH、SESSION_KEY 由 setup 生成。DATA_DIR=/data 映射 /var/lib/junbao-yt (0700 UID 10001)。SYNC_HOURS 默认 24，兼容旧值 2、3、4。已有部署需将受限环境文件中的 SYNC_HOURS 单独改为 24 并重建看板容器。若回退到仅支持 2 至 4 小时的旧镜像，先恢复原同步周期。GOOGLE_CLIENT_ID、GOOGLE_CLIENT_SECRET 仅在服务器编辑。NOTION_TOKEN 可空，仅给目标库读取权限。REVENUE_CHANNELS 可空，获利后填逗号分隔的频道名（不含 @），重新授权以增加 monetary scope。更改环境后重新部署。勿在聊天、仓库、日志或 docker compose config 输出暴露密钥。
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
脚本在现有外部网络寻找唯一挂载 /etc/caddy/Caddyfile 且包含 tools.junbao.ai 的网关，先校验合并配置，备份至 /etc/junbao-yt，再原位写入保持 inode。首次 reload 或公网检查失败且配置仍等于候选时恢复备份。已有不同域名配置、网络不匹配或找不到挂载时停止，请人工核实。复核主站、提示词站和文藏。更新前另存旧代码和卷（停服完整备份或 SQLite backup），保留原镜像。修改凭证后可用 bash deploy.sh rollback 已部署的镜像标签 载入相同版本和新环境。
DNS 尚未就绪时，用 bash deploy.sh stage "$REV" 构建和启动看板，再在现有 Caddy 容器验证候选配置。该步骤不改网关。确认 DNS 指向服务器并且看板健康后，执行 bash gateway.sh publish 追加站点并重载。保留脚本输出的备份路径。部署前后检查原站点，写入期间失败时只截回本次追加内容。如果其他人改动了配置，停止自动撤回并人工核对。

应用回退用 sudo ./deploy.sh rollback 旧标签。首次撤销在应用目录中运行 bash gateway.sh remove /etc/junbao-yt/Caddyfile.匹配时间戳 ，脚本先确认当前内容完全匹配原备份和本次追加块，验证后原位撤销并 reload。成功后运行 docker compose -p junbao-yt -f compose.yaml stop youtube-dashboard。保留卷与密钥，禁止 down -v。若需恢复旧库，停服务另存当前卷后恢复配套备份及属主。撤权可在 Google 账号安全页撤销。

## 验收与可选模块
运行 python3 smoke.py --headless-api（额外需要 Node 18+ 和 OpenSSL），会用一次性 HTTPS 证书与模拟频道验证真实登录、接口及前端筛选逻辑。完整浏览器验证运行 python3 smoke.py（需 Playwright 和 Chromium，macOS 默认使用 Chrome）。不在生产目录生成测试库。
Notion 仅 POST query 读取指定数据源的 Video ID、期号、冷备与清理状态、本地已彻底删除；关闭开关后不展示。CSV 仅支持按视频汇总、英文或部分中文表头，单次最多 2 MB。英文列 Content,Impressions,Impressions click-through rate (%)，CTR 填百分数如 4.5。每条视频只保留最后一次导入及区间。收益 USD，RPM 为预估收益除以播放量乘 1000；缺报表时隐藏收益卡片。未使用 Studio 抓取。
正式使用前在目标主机实测容器、代理和 Google 认证。启动时预期单进程；不要横向扩容。数据较多时全量日报响应和首次同步可能耗时，先观察内存与 API 用量。

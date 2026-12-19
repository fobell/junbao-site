"""Public OAuth disclosures. These fixed documents never receive a session or app data."""

STYLE = """
:root{color-scheme:light dark;--paper:#f3f5f9;--ink:#182237;--muted:#506075;--link:#204fc7;--line:#c7d0de}
@media(prefers-color-scheme:dark){:root{--paper:#101419;--ink:#eef3ff;--muted:#b0bdcd;--link:#93b5ff;--line:#364251}}
body{margin:0 auto;padding:clamp(20px,6vw,60px) 6vw;max-width:42rem;background:var(--paper);color:var(--ink);
font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
header,footer{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:.5rem 1rem}
header{border-bottom:1px solid var(--line);padding-bottom:1rem;font-size:.92rem}
header a{font-weight:650;text-decoration:none}
footer{justify-content:start;border-top:1px solid var(--line);padding-top:1rem;margin-top:2.5rem;font-size:.92rem}
a{color:var(--link);text-underline-offset:.24em}a:focus-visible{outline:2px solid currentColor;outline-offset:4px}
h1{font-size:clamp(1.8rem,5vw,2.65rem);line-height:1.25;margin:1.2em 0 .55em}
h2{font-size:1.14rem;margin:1.55em 0 .28em}p{margin:.3em 0 .9em}header span,small{color:var(--muted)}
"""

def page(title,body):
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · Junbao Channel Dashboard</title><style>{STYLE}</style></head>
<body><header><a href="/about">Junbao Channel Dashboard</a><span>私人使用</span></header>
<main><h1>{title}</h1>{body}</main>
<footer><a href="/about">应用介绍</a><a href="/privacy">隐私政策</a><a href="/terms">使用条款</a>
<a href="https://junbao.ai/#contact" rel="noreferrer">联系运营者</a></footer></body></html>"""

PAGES = {
    '/about': page('频道运营台', """
<p>Junbao Channel Dashboard 供运营者本人查看自己管理的 YouTube 频道。可以按日期比较播放量、观看时长和订阅变化，也可以分别查看长视频与 Shorts 的表现。</p>
<h2>如何同步</h2>
<p>运营者登录后，按频道分别授权。应用使用 YouTube Data API 和 YouTube Analytics API 定期读取视频信息与分析报表，保留历史快照供对比。应用不上传、编辑或删除视频。</p>
<h2>谁可以使用</h2>
<p>应用仅供运营者本人使用，不提供注册。授权数据仅在登录后可见。请先阅读<a href="/privacy">隐私政策</a>和<a href="/terms">使用条款</a>。</p>
<p><a href="/login">运营者登录</a></p>"""),
    '/privacy': page('隐私政策', """
<small>更新于 2026 年 12 月 19 日</small>
<p>本政策适用于 Junbao Channel Dashboard。应用由 Junbao 运营，仅供运营者本人分析其管理的频道，使用 YouTube API 服务。</p>
<h2>读取哪些数据</h2>
<p>经 Google OAuth 授权，应用只读访问 YouTube 账号和 YouTube Analytics 报表，用于确认频道归属、展示视频列表与历史趋势。数据包含频道和视频标识、标题、可见性、发布时间、时长、播放量、观看时长、订阅与互动统计，也可能包含尚未公开的视频资料。</p>
<p>当前不请求收益、发布或修改权限。应用不接收 Google 密码。运营者还可手动导入 Studio 的展示次数和点击率。</p>
<h2>使用与共享</h2>
<p>应用仅将数据用于授权频道的私人报表和同步。通过 Google 接口更新数据，服务器由云基础设施提供商托管。应用不公开频道报表，不出售数据，不用于广告或训练通用模型，不向其他应用发送 YouTube 数据。</p>
<p>使用和传输 Google 用户数据遵守<a href="https://developers.google.com/terms/api-services-user-data-policy">Google API 服务用户数据政策</a>及其有限使用要求。另请参阅<a href="https://policies.google.com/privacy">Google 隐私政策</a>。</p>
<h2>存储与保护</h2>
<p>应用使用 HTTPS 传输数据。服务器保存分频道授权凭证、报表和快照，并限制数据库与备份的访问权限。授权有效且运营者需要进行历史对比期间，应用保留相关数据。登录使用有效期最长 12 小时的安全会话 Cookie。退出会使该会话失效，后台同步仍会继续。</p>
<h2>撤销授权与删除</h2>
<p>可在<a href="https://security.google.com/settings/security/permissions">Google 账号权限设置</a>中撤销本应用的连接，停止后续授权读取。撤销授权与清除现有记录是两项操作。</p>
<p>如需删除某个频道的凭证、报表与备份副本或咨询隐私问题，请通过<a href="https://junbao.ai/#contact">运营者的联系页面</a>说明频道和请求。运营者核实后处理对应数据。请勿发送密码、验证码或令牌。</p>"""),
    '/terms': page('使用条款', """
<small>更新于 2026 年 12 月 19 日</small>
<p>Junbao Channel Dashboard 仅供运营者本人分析有权管理的 YouTube 频道，不开放注册，也不提供第三方频道查询服务。</p>
<h2>授权与使用</h2>
<p>使用本应用即表示同意本条款、<a href="/privacy">隐私政策</a>和<a href="https://www.youtube.com/t/terms">YouTube 服务条款</a>。请仅授权本人有权管理的频道，妥善保管登录凭证，不要共享私人报表或授权信息。</p>
<h2>报表与停用</h2>
<p>本应用使用 YouTube API 服务。统计可能有延迟，估算值仅供运营参考。获利资格以 YouTube Studio 为准。如需停止授权读取或申请清除已存数据，请参阅<a href="/privacy">撤销授权与删除说明</a>。</p>"""),
}

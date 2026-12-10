# coding=utf-8
import re, html, time, requests, urllib.parse
from base.spider import Spider

# 只做这一个分类：Marc Dorcel
# 分类地址：https://xmovix.net/en/movies/marc_dorcel/
# 实测重定向到 https://m.xmovix.net/en/movies/marc_dorcel/
# 每页 24 条，共 36 页，分页：/en/movies/marc_dorcel/page/<页码>/
# 详情链接：/en/movies/<画质>/<数字ID>-<标题>.html，如 /en/movies/hd-720p/11197-thr3e-12.html
# 封面：https://xmovix.net/uploads/posts/<年-月>/<标题>.webp，如 /uploads/posts/2026-01/thr3e-12.webp
# 播放按钮是纯文本、无 href，实测未看到真实播放器地址，playerContent 先尝试
# 从页面里找 iframe / video / m3u8，找不到就 parse=1 交给播放器打开详情页
# 去广告：列表只取站内 /en/movies/ 链接，再过滤广告词和外站封面/外站播放地址
# 人机验证规则（实测结论，先说清楚）：
# - requests 爬虫解不了 Cloudflare Turnstile，那是浏览器里跑 JS、真人点复选框的验证，
#   文件里加几行规则绕不过它，硬写“绕过”也是假的。
# - 能做的只有：1) 识别验证页，不把它当成正常页面缓存/解析；
#   2) 跳过 Player 2（实测 Player 2 就是挂 Cloudflare 的那个，点了 4 次验证都重置），
#   只用 Player 1 / 3 / 4（实测是不带验证的 HTML5 / 原生播放器）；
#   3) 浏览器 UA + 完整浏览器请求头，降低被当成机器人的概率；
#   4) 支持手动传 cookie：你在浏览器里通过验证后，把 cf_clearance 填到 extend 里，
#   格式：cookie=cf_clearance=xxx; _cfuvid=yyy，Spider 会带上它请求；
#   5) 一旦撞上验证页，不返回假地址，parse=1 交回播放器，让你在播放器的网页里
#   亲自点一次验证，过了之后再播。
_AD_WORDS = ["广告", "棋牌", "赌场", "博彩", "澳门", "葡京", "开元", "注册送", "好色直播", "casino", "betting", "1xbet", "bet365", "sex chat", "sexchat", "live chat", "dating", "meet girls"]
_AD_HOSTS = ["doubleclick", "googlesyndication", "adservice", "popads", "propeller", "exoclick", "trafficjunky", "adsterra", "apple-mac-token", "missing-rgappleonbillinghelp"]
# 人机验证只认真正的验证页，不要一见 "cloudflare" 就丢掉整页：
# 正常页面里到处都有 Cloudflare 的脚本 / CDN 引用，之前就是因为这个误判，
# 把正常分类页当成验证页丢了，TVBox 里就显示“没有影片”。
_CF_WORDS = ["just a moment", "attention required", "please verify you are human", "verify you are human", "请验证您是真人", "turnstile", "challenges.cloudflare.com", "cf-challenge", "checking your browser"]
# 用户 2026-12-01 23:44 给的 Thr3e 12 完整页面源码里，4 个播放器是这样对应的
# （按页面里 .fplay 区块的顺序，也是 Watch | Player 1-4 的顺序）：
# Player 1 = #video2_container = filmcdm.top/e/<id>，用户抓到的 m3u8 就是它出的
# Player 2 = #video3_container = playmogo.com/e/<id>
# Player 3 = #video_container  = morencius.com/embed/<id>，但有的片子后面没有 ID（如 Impulses 5），这时这条就是死的
# Player 4 = #trailer_container = voe.sx/e/<id>，云端实测播起来过；有的片子换成 s2.filmcdn.top/e/<id>（如 Impulses 5）
# 嵌套地址不在 <iframe> 里，而在点击才执行的 JS 里：s2.src = "https://.../e/..."
# 所以爬虫要从 JS 里按容器名取嵌套地址，再 parse=1 交回播放器嗅探，
# 不能只找页面上现成的 <iframe>，否则只能拿到 Player 1 那一个
_PLAYER_CONTAINER = {"Player 1": "video2_container", "Player 2": "video3_container", "Player 3": "video_container", "Player 4": "trailer_container"}
_PLAYER_ORDER = ["Player 1", "Player 4", "Player 3", "Player 2"]
# 用户 2026-12-01 23:32 在电脑上抓到的 Player 1 真实地址（Thr3e 12，详情 ID 11197）
# 格式：filmcdm.top/stream/<token>/<hash>/<过期时间戳>/<文件ID>/master.m3u8
# 这条链接里的过期时间戳是 1796182059 = 2026-12-02 11:27，过期后自动不用，不再返回假地址
_KNOWN_M3U8 = {"11197": "https://filmcdm.top/stream/gJy3A9dbTH7T0r2ZZ5Kqqg/kjhhiuahiuhgihdf/1796182059/13508003/master.m3u8"}
_BAD_URLS = [".invalid", ".example", ".test", ".localhost", "yingxia.invalid", "files.yingxia"]
_CAT = "/en/movies/marc_dorcel/"
pub_urls = ["https://xmovix.net", "https://hd.xmovix.net"]
domain_list = ["https://m.xmovix.net/", "https://xmovix.net/"]
# 2026-12-10 新增：其他厂商丝袜系列（原 Marc Dorcel 36 页不动、不重复）
# 数据来源：扫 xmovix stockings 标签 27 页共 644 部，与各厂商分类页取交集，剔除 Marc Dorcel 133 部
# 只保留有丝袜片的厂商；Digital Playground / Brasileirinhas 丝袜 0 部，不建分类
# 列表为 2026-12-10 快照嵌入，详情/播放仍实时抓站；站方新增丝袜片需重新扫一遍更新
_STOCKINGS = {
 'Private': [
  ("Amanda's Diary 4",'https://xmovix.net/en/movies/hd-720p/11137-amandas-diary-4.html','https://xmovix.net/uploads/posts/2026-11/thumbs/amandas-diary-4.webp'),
  ('Flight Attendants Fuck Better 2','https://xmovix.net/en/movies/hd-720p/11136-flight-attendants-fuck-better-2.html','https://xmovix.net/uploads/posts/2026-11/thumbs/flight-attendants-fuck-better-2.webp'),
  ('Two Girls Are Twice The Fun 3','https://xmovix.net/en/movies/hd-720p/10749-two-girls-are-twice-the-fun-3.html','https://xmovix.net/uploads/posts/2026-04/thumbs/two_girls_are_twice_the_fun_vol_3__2026_.webp'),
  ('Irresistible Beauties 13','https://xmovix.net/en/movies/hd-720p/10700-irresistible-beauties-13.html','https://xmovix.net/uploads/posts/2026-04/thumbs/irresistible-beauties-13.webp'),
  ('Swingers Resort','https://xmovix.net/en/movies/hd-720p/10643-swingers-resort.html','https://xmovix.net/uploads/posts/2026-03/thumbs/swingers-resort.webp'),
  ('The Best by Private 294 : The Most Fucking Christmas','https://xmovix.net/en/movies/hd-720p/10524-the-best-by-private-294-the-most-fucking-christmas.html','https://xmovix.net/uploads/posts/2026-01/thumbs/the-most-fxxxing-christmas.webp'),
  ('Private Movies 6: The 5 Keys Of Pleasure','https://xmovix.net/en/movies/s-perevodom/575-private-movies-6-the-5-keys-of-pleasure-2003.html','https://xmovix.net/uploads/posts/2020-04/1586078295_73ce3dc9ba.webp'),
  ('Barbecue Orgy','https://xmovix.net/en/movies/hd-720p/10333-barbecue-orgy.html','https://xmovix.net/uploads/posts/2025-10/thumbs/barbecue-orgy.webp'),
  ('Anal Lovers 13','https://xmovix.net/en/movies/hd-1080p/10304-anal-lovers-13.html','https://xmovix.net/uploads/posts/2025-10/thumbs/anal-lovers-13.webp'),
  ('Two Girls Are Twice The Fun 2','https://xmovix.net/en/movies/hd-720p/10085-two-girls-are-twice-the-fun-2.html','https://xmovix.net/uploads/posts/2025-07/thumbs/two_girls_are_twice_the_fun_2.webp'),
  ('The Best Of Venera Maxima','https://xmovix.net/en/movies/hd-720p/9971-the-best-of-venera-maxima.html','https://xmovix.net/uploads/posts/2025-05/thumbs/the-best-of-venera-maxima.webp'),
  ('Private 60th Anniversary: 2016','https://xmovix.net/en/movies/hd-1080p/9932-private-60th-anniversary-2016.html','https://xmovix.net/uploads/posts/2025-05/thumbs/private-60th-anniversary.webp'),
  ('Irresistible Beauties 8','https://xmovix.net/en/movies/hd-720p/9901-irresistible-beauties-8.html','https://xmovix.net/uploads/posts/2025-05/thumbs/irresistible-beauties-8.webp'),
  ('Anal Lovers 9','https://xmovix.net/en/movies/hd-720p/9899-anal-lovers-9.html','https://xmovix.net/uploads/posts/2025-05/thumbs/anal-lovers-9.webp'),
  ('MILFs That Love Double Penetrations','https://xmovix.net/en/movies/hd-720p/9778-milfs-that-love-double-penetrations.html','https://xmovix.net/uploads/posts/2025-04/thumbs/milfs-that-love-double-penetrations.webp'),
  ('MILFs At Work: Real Estate Agents','https://xmovix.net/en/movies/hd-720p/9648-milfs-at-work-real-estate-agents.html','https://xmovix.net/uploads/posts/2025-02/thumbs/milfs-at-work-real-estate-agents.webp'),
  ('Anal Lovers 8','https://xmovix.net/en/movies/hd-1080p/9646-anal-lovers-8.html','https://xmovix.net/uploads/posts/2025-02/thumbs/anal-lovers-8.webp'),
  ('An Orgy to Save my Marriage','https://xmovix.net/en/movies/hd-1080p/9492-an-orgy-to-save-my-marriage.html','https://xmovix.net/uploads/posts/2025-01/thumbs/an-orgy-to-save-my-marriage.webp'),
  ('Irresistible Beauties 7','https://xmovix.net/en/movies/hd-720p/9374-irresistible-beauties-7.html','https://xmovix.net/uploads/posts/2025-01/thumbs/irresistible-beauties-7.webp'),
  ('Irresistible Beauties 6','https://xmovix.net/en/movies/hd-720p/9260-irresistible-beauties-6.html','https://xmovix.net/uploads/posts/2024-12/thumbs/irresistible-beauties-6.webp'),
  ('My Crazy British Academy','https://xmovix.net/en/movies/hd-1080p/8969-my-crazy-british-academy.html','https://xmovix.net/uploads/posts/2024-09/thumbs/my-crazy-british-academy.webp'),
  ('Anal Threesomes 4','https://xmovix.net/en/movies/hd-720p/8820-anal-threesomes-4.html','https://xmovix.net/uploads/posts/2024-08/thumbs/anal-threesomes-4.webp'),
  ('Anal Threesomes 5','https://xmovix.net/en/movies/hd-720p/8662-anal-threesomes-5.html','https://xmovix.net/uploads/posts/2024-07/thumbs/anal-threesomes-5.webp'),
  ('Anal Lovers 5','https://xmovix.net/en/movies/hd-720p/8439-anal-lovers-5.html','https://xmovix.net/uploads/posts/2024-06/thumbs/anal-lovers-5.webp'),
  ('Private Reality 10: The Ladder Of Love','https://xmovix.net/en/movies/hd-1080p/8354-private-reality-10-the-ladder-of-love.html','https://xmovix.net/uploads/posts/2024-05/thumbs/the-ladder-of-love.webp'),
  ('Private Movies 17: A Taste Of Pleasure','https://xmovix.net/en/movies/hd-1080p/8314-private-movies-17-a-taste-of-pleasure.html','https://xmovix.net/uploads/posts/2024-04/thumbs/private-movies-17-a-taste-of-pleasure.webp'),
  ('Private Xtreme 9: Wet Young Bitches','https://xmovix.net/en/movies/hd-1080p/8085-private-xtreme-9-wet-young-bitches.html','https://xmovix.net/uploads/posts/2024-03/thumbs/private-xtreme-9-wet-young-bitches.webp'),
  ('Hot Dancers Are Back','https://xmovix.net/en/movies/hd-720p/8076-hot-dancers-are-back.html','https://xmovix.net/uploads/posts/2024-03/thumbs/hot-dancers-are-back.webp'),
  ('Porn Influencers 6','https://xmovix.net/en/movies/hd-720p/7994-porn-influencers-6.html','https://xmovix.net/uploads/posts/2024-03/thumbs/porn-influencers-6.webp'),
  ('Porn Influencers 5','https://xmovix.net/en/movies/hd-720p/7805-porn-influencers-5.html','https://xmovix.net/uploads/posts/2024-01/thumbs/porn-influencers-5.webp'),
  ('Porn Influencers 4','https://xmovix.net/en/movies/hd-720p/7637-porn-influencers-4.html','https://xmovix.net/uploads/posts/2023-12/thumbs/porn-influencers-4.webp'),
  ('Private Specials: Anal Lovers','https://xmovix.net/en/movies/hd-1080p/7599-private-specials-anal-lovers.html','https://xmovix.net/uploads/posts/2023-11/thumbs/anal-lovers.webp'),
  ('Porn Influencers 3','https://xmovix.net/en/movies/hd-720p/7586-porn-influencers-3.html','https://xmovix.net/uploads/posts/2023-11/thumbs/porn-influencers-3.webp'),
  ('Horny Maids','https://xmovix.net/en/movies/hd-720p/7510-horny-maids.html','https://xmovix.net/uploads/posts/2023-11/thumbs/horny_maids.webp'),
  ('Modern Dating','https://xmovix.net/en/movies/hd-1080p/7187-modern-dating.html','https://xmovix.net/uploads/posts/2023-09/thumbs/24892-dvdasc.webp'),
  ('Hairy Pussy 8','https://xmovix.net/en/movies/hd-720p/7007-hairy-pussy-8.html','https://xmovix.net/uploads/posts/2023-08/thumbs/hairy-pussy-8.webp'),
  ('The Best Of Sienna Day','https://xmovix.net/en/movies/hd-1080p/6978-the-best-of-sienna-day.html','https://xmovix.net/uploads/posts/2023-07/thumbs/the-best-of-sienna-day.webp'),
  ('How To Fuck A MILF','https://xmovix.net/en/movies/hd-720p/6976-how-to-fuck-a-milf.html','https://xmovix.net/uploads/posts/2023-07/thumbs/how-to-fuck-a-milf.webp'),
  ('Porn Influencers','https://xmovix.net/en/movies/hd-720p/6931-porn-influencers.html','https://xmovix.net/uploads/posts/2023-07/thumbs/porn-influencers.webp'),
  ('Private Gold 196: Trick or Treat','https://xmovix.net/en/movies/hd-1080p/6854-private-gold-196-trick-or-treat.html','https://xmovix.net/uploads/posts/2023-07/thumbs/private-gold-196_-trick-or-treat.webp'),
  ('Intimacy & Passion 3','https://xmovix.net/en/movies/hd-1080p/6835-intimacy-passion-3.html','https://xmovix.net/uploads/posts/2023-06/thumbs/24857-dvdasc.webp'),
  ("A Girls' Night Out In London",'https://xmovix.net/en/movies/private/2306-a-girls-night-out-in-london-2020.html','https://xmovix.net/uploads/posts/2020-03/1583998761_23606-dvdasc.webp'),
  ('What Happens in the Office...','https://xmovix.net/en/movies/hd-1080p/6661-what-happens-in-the-office.html','https://xmovix.net/uploads/posts/2023-05/thumbs/24808-dvdasc.webp'),
  ('Anal Threesomes','https://xmovix.net/en/movies/hd-1080p/6591-anal-threesomes.html','https://xmovix.net/uploads/posts/2023-04/thumbs/anal-threesomes.webp'),
  ('Exchange Students with Benefits','https://xmovix.net/en/movies/hd-720p/3134-exchange-students-with-benefits-2021.html','https://xmovix.net/uploads/posts/2021-06/thumbs/1623510462_exchange-students-with-benefits.webp'),
  ('Kick Ass Kitchen 2','https://xmovix.net/en/movies/hd-1080p/6489-kick-ass-kitchen-2.html','https://xmovix.net/uploads/posts/2023-04/thumbs/kick-ass-kitchen-2.webp'),
  ('The Best of Shona River','https://xmovix.net/en/movies/hd-720p/6452-the-best-of-shona-river.html','https://xmovix.net/uploads/posts/2023-03/thumbs/the-best-of-shona-river.webp'),
  ('Private Penthouse 12: Without Limits 2','https://xmovix.net/en/movies/s-perevodom/272-private-penthouse-12-without-limits-2-2001.html','https://xmovix.net/uploads/posts/2019-04/1555847012_1545465812_2d718745ee69ac721f71afb55090bfe1.webp'),
  ('Private Penthouse 10: Without Limits','https://xmovix.net/en/movies/s-perevodom/271-private-penthouse-10-without-limits-2001.html','https://xmovix.net/uploads/posts/2019-04/1555846787_1545465619_2d718745ee69ac721f71afb55090bfe1.webp'),
  ('Private Gold 68: Millionaire 2','https://xmovix.net/en/movies/s-perevodom/457-private-gold-68-millionaire-2-2004.html','https://xmovix.net/uploads/posts/2020-03/1584294073_12467045.webp'),
  ('Private Gold 64: Cleopatra 2','https://xmovix.net/en/movies/s-perevodom/37-private-gold-64-cleopatra-2-2003.html','https://xmovix.net/uploads/posts/2019-04/1555623703_1525146305_51bec0f180a6b.webp'),
  ('Private Gold 61: Cleopatra','https://xmovix.net/en/movies/s-perevodom/36-private-gold-61-cleopatra-2003.html','https://xmovix.net/uploads/posts/2019-04/1555623459_1525149480_51bec0f180a6b.webp'),
  ('Private Black Label 25: Love is in the Web','https://xmovix.net/en/movies/s-perevodom/755-private-black-label-25-love-is-in-the-web-2002.html','https://xmovix.net/uploads/posts/2019-05/1557860662_1475132259_11.webp'),
  ('Private Black Label 24: D.N.A.','https://xmovix.net/en/movies/s-perevodom/152-private-black-label-24-dna-2002.html','https://xmovix.net/uploads/posts/2019-04/1555687109_1522938121_0_jpg_1072b4dcac066bf72e99b52ed0216416.webp'),
  ('Private Black Label 22: Intrigue and Pleasure','https://xmovix.net/en/movies/s-perevodom/367-private-black-label-22-intrigue-and-pleasure-2001.html','https://xmovix.net/uploads/posts/2019-04/1555959741_intrigue-and-pleasure.webp'),
  ('Private Black Label 21: Lust Tango In Paris','https://xmovix.net/en/movies/s-perevodom/269-private-black-label-21-lust-tango-in-paris-2011.html','https://xmovix.net/uploads/posts/2019-04/1555837211_ebe4918eada6633.webp'),
  ('Private Gold 159: High Class Pussy','https://xmovix.net/en/movies/hd-1080p/1109-private-gold-159-high-class-pussy-2013.html','https://xmovix.net/uploads/posts/2019-06/1561141588_151530887.webp'),
  ('Pirate Video DeLuxe 2: Victoria Blue','https://xmovix.net/en/movies/private/4518-pirate-video-deluxe-2-victoria-blue.html','https://xmovix.net/uploads/posts/2022-04/thumbs/private-pirate-video-deluxe-2.webp'),
  ('Lady Of The Rings 2','https://xmovix.net/en/movies/s-perevodom/1299-lady-of-the-rings-2-2005.html','https://xmovix.net/uploads/posts/2019-08/1566767288_f4108de38e.webp'),
  ('Fuck Breakfast','https://xmovix.net/en/movies/hd-1080p/2641-fuck-breakfast-2020.html','https://xmovix.net/uploads/posts/2020-09/1599225493_5b43b2.webp'),
  ('Private Movies 7: Fallen Angel','https://xmovix.net/en/movies/s-perevodom/43-private-movies-7-fallen-angel.html','https://xmovix.net/uploads/posts/2019-04/1555625502_1522211866_51bec0f180a6b.webp'),
  ('Private Specials 181 : Anal Loving Lingerie Models','https://xmovix.net/en/movies/913-private-specials-181-anal-loving-lingerie-models-2018.html','https://xmovix.net/uploads/posts/2019-05/1558274453_152724543.webp'),
  ('Private Specials 132: Teens in Stockings','https://xmovix.net/en/movies/hd-1080p/1617-private-specials-132-teens-in-stockings-2016.html','https://xmovix.net/uploads/posts/2019-10/1572392473_private-specials-132-teens-in-stockings.webp'),
  ('Private Specials 207 : Elegant, Young and Anal Loving','https://xmovix.net/en/movies/hd-1080p/914-private-specials-207-elegant-young-and-anal-loving-2018.html','https://xmovix.net/uploads/posts/2019-05/1558274760_8927a.webp'),
  ('Private Movies 19: Fuck Your Neighbour','https://xmovix.net/en/movies/148-private-movies-19-fuck-your-neighbour-2005.html','https://xmovix.net/uploads/posts/2019-04/1555686043_1545535015_2d718745ee69ac721f71afb55090bfe1.webp'),
 ],
 'Wicked Pictures': [
  ('Fire And Ice: Caught In The Act','https://xmovix.net/en/movies/hd-1080p/9713-fire-and-ice-caught-in-the-act.html','https://xmovix.net/uploads/posts/2025-03/thumbs/fire-and-ice-caught-in-the-act-1995.webp'),
  ('The 66th Day','https://xmovix.net/en/movies/hd-720p/8706-the-66th-day.html','https://xmovix.net/uploads/posts/2024-07/thumbs/the-66th-day.webp'),
  ("Big Ol'Tiddies",'https://xmovix.net/en/movies/hd-720p/8018-big-oltiddies.html','https://xmovix.net/uploads/posts/2024-03/thumbs/big-oltiddies.webp'),
  ('Timeless','https://xmovix.net/en/movies/hd-720p/7937-timeless.html','https://xmovix.net/uploads/posts/2024-02/thumbs/timeless.webp'),
  ('Just The Tip','https://xmovix.net/en/movies/hd-720p/7587-just-the-tip.html','https://xmovix.net/uploads/posts/2023-11/thumbs/just-the-tip.webp'),
  ('Privilege 2','https://xmovix.net/en/movies/hd-720p/7239-privilege-2.html','https://xmovix.net/uploads/posts/2023-09/thumbs/privilege-2.webp'),
  ('Privilege','https://xmovix.net/en/movies/hd-720p/6612-privilege.html','https://xmovix.net/uploads/posts/2023-04/thumbs/privilege_l.webp'),
  ('Secret Admirer','https://xmovix.net/en/movies/wicked-pictures/2588-secret-admirer-2011.html','https://xmovix.net/uploads/posts/2020-07/1595227052_c0369f39fe.webp'),
  ("Axel Braun\\'s Nylon 2",'https://xmovix.net/en/movies/955-axel-brauns-nylon-2.html','https://xmovix.net/uploads/posts/2019-05/1558513046_154504991.webp'),
  ("Axel Braun's Nylon 3",'https://xmovix.net/en/movies/1148-axel-brauns-nylon-3.html','https://xmovix.net/uploads/posts/2019-07/1564255765_8dd03565.webp'),
  ('2040','https://xmovix.net/en/movies/s-perevodom/1378-2040.html','https://xmovix.net/uploads/posts/2019-09/1568457293_2040.webp'),
  ("Axel Braun\\'s Nylon",'https://xmovix.net/en/movies/hd-720p/560-axel-brauns-nylon.html','https://xmovix.net/uploads/posts/2019-05/1557174330_axel-brauns-nylon.webp'),
  ('He Loves Me In Collars And Cuffs 2','https://xmovix.net/en/movies/hd-720p/1689-he-loves-me-in-collars-and-cuffs-2.html','https://xmovix.net/uploads/posts/2019-11/1573466417_he-loves-me-in-collars-and-cuffs.webp'),
  ('Anal Hose And Stockings','https://xmovix.net/en/movies/wicked-pictures/13-anal-hose-and-stockings.html','https://xmovix.net/uploads/posts/2019-04/1555616904_anal-hose-and-stockings.webp'),
 ],
 'New Sensations': [
  ('Secretaries In Heat 5','https://xmovix.net/en/movies/hd-720p/11196-secretaries-in-heat-5.html','https://xmovix.net/uploads/posts/2026-11/thumbs/secretaries-in-heat-5.webp'),
  ('Adventures Of A Hotwife 4','https://xmovix.net/en/movies/hd-720p/9543-adventures-of-a-hotwife-4.html','https://xmovix.net/uploads/posts/2025-01/thumbs/adventures-of-a-hotwife-4.webp'),
  ('My Sexy Secretary','https://xmovix.net/en/movies/hd-720p/9479-my-sexy-secretary.html','https://xmovix.net/uploads/posts/2025-01/thumbs/my-sexy-secretary.webp'),
  ('He Fucked My Wife And I Liked It','https://xmovix.net/en/movies/hd-720p/9334-he-fucked-my-wife-and-i-liked-it.html','https://xmovix.net/uploads/posts/2024-12/thumbs/he-fucked-my-wife-and-i-liked-it.webp'),
  ('Adventures Of A Hotwife','https://xmovix.net/en/movies/hd-720p/7194-adventures-of-a-hotwife.html','https://xmovix.net/uploads/posts/2023-09/thumbs/adventures-of-a-hotwife.webp'),
  ('My Sexy Hotwife','https://xmovix.net/en/movies/hd-720p/6523-my-sexy-hotwife.html','https://xmovix.net/uploads/posts/2023-04/thumbs/my-sexy-hotwife.webp'),
  ('When The Husband Likes To Watch','https://xmovix.net/en/movies/hd-720p/6448-when-the-husband-likes-to-watch.html','https://xmovix.net/uploads/posts/2023-03/thumbs/when-the-husband-likes-to-watch.webp'),
 ],
 'Daring': [
  ('Portland Manor','https://xmovix.net/en/movies/hd-720p/11118-portland-manor.html','https://xmovix.net/uploads/posts/2026-10/thumbs/portland-manor.webp'),
  ('The Velvet Lounge','https://xmovix.net/en/movies/hd-1080p/8633-the-velvet-lounge.html','https://xmovix.net/uploads/posts/2024-07/thumbs/the-velvet-lounge.webp'),
  ('MILF Affairs','https://xmovix.net/en/movies/hd-1080p/8632-milf-affairs.html','https://xmovix.net/uploads/posts/2024-07/thumbs/milf-affairs.webp'),
  ('MILF Mayhem','https://xmovix.net/en/movies/hd-720p/7114-milf-mayhem.html','https://xmovix.net/uploads/posts/2023-08/thumbs/milf-mayhem.webp'),
  ('Sex Trap','https://xmovix.net/en/movies/s-perevodom/322-sex-trap-2008.html','https://xmovix.net/uploads/posts/2019-04/1555868171_1547651809_1.webp'),
  ('Stocking Seduction','https://xmovix.net/en/movies/daring/1426-stocking-seduction-2016.html','https://xmovix.net/uploads/posts/2019-09/1569770919_stocking-seduction.webp'),
 ],
 'Hustler': [
  ('Swinger House','https://xmovix.net/en/movies/hd-720p/10778-swinger-house.html','https://xmovix.net/uploads/posts/2026-05/thumbs/swinger_house.webp'),
  ('Meat for Married Chicks Who Cheat','https://xmovix.net/en/movies/hd-720p/10331-meat-for-married-chicks-who-cheat.html','https://xmovix.net/uploads/posts/2025-10/thumbs/jeux-de-femmes-mariees-infideles.webp'),
  ('At The Back Of The Shop','https://xmovix.net/en/movies/hd-1080p/10265-at-the-back-of-the-shop.html','https://xmovix.net/uploads/posts/2025-10/thumbs/le-garage-des-coquines.webp'),
  ('MILFS Fantasy','https://xmovix.net/en/movies/hd-1080p/9341-milfs-fantasy.html','https://xmovix.net/uploads/posts/2024-12/thumbs/milfs-fantasy.webp'),
  ('French Orgy Club','https://xmovix.net/en/movies/hd-1080p/8948-french-orgy-club.html','https://xmovix.net/uploads/posts/2024-09/thumbs/french-orgy-club.webp'),
 ],
 'Mario Salieri': [
  ('Racconti di natale','https://xmovix.net/en/movies/vintage/2074-racconti-di-natale-1995.html','https://xmovix.net/uploads/posts/2020-02/1580685413_echanges.webp'),
  ('Diavolo Rosa','https://xmovix.net/en/movies/hd-1080p/10076-diavolo-rosa.html','https://xmovix.net/uploads/posts/2025-07/thumbs/diavolo-rosa.webp'),
  ('Masturbazione 2','https://xmovix.net/en/movies/hd-1080p/8267-masturbazione-2.html','https://xmovix.net/uploads/posts/2024-04/thumbs/masturbazione-2.webp'),
  ('El Amor de Gabriela','https://xmovix.net/en/movies/vintage/798-el-amor-de-gabriela-1992.html','https://xmovix.net/uploads/posts/2019-05/1558118232_797e02004adcbf483e711b876900857a.webp'),
  ('Hotdorix','https://xmovix.net/en/movies/hd-720p/1337-hotdorix-1999.html','https://xmovix.net/uploads/posts/2019-08/1567179184_6127437.webp'),
 ],
 'Pure Taboo': [
  ('A Score To Settle','https://xmovix.net/en/movies/hd-1080p/8113-a-score-to-settle.html','https://xmovix.net/uploads/posts/2024-03/thumbs/a-score-to-settle.webp'),
  ('The Big Game: A Charly Summer Story','https://xmovix.net/en/movies/hd-1080p/4908-the-big-game-a-charly-summer-story.html','https://xmovix.net/uploads/posts/2024-02/thumbs/the-big-game-a-charly-summer-story.webp'),
 ],
}


# 2026-12-10 新增：OL 系列（office+secretary 标签合并去重 22 部，剔除 Marc Dorcel 7 部）
# 站内无厂商分类的 11 部归「其他厂商」；列表为快照，详情/播放实时抓站
_OL = {
 'Wicked Pictures': [
  ('Secret Admirer','https://xmovix.net/en/movies/wicked-pictures/2588-secret-admirer-2011.html','https://xmovix.net/uploads/posts/2020-07/1595227052_c0369f39fe.webp'),
  ('My Secretary The Slut','https://xmovix.net/en/movies/hd-720p/1409-my-secretary-the-slut.html','https://xmovix.net/uploads/posts/2019-09/1568545885_my-secretary-the-slut.webp'),
  ('Co-Workers Gone Bad','https://xmovix.net/en/movies/s-perevodom/978-co-workers-gone-bad.html','https://xmovix.net/uploads/posts/2019-05/1558595301_14652736.webp'),
 ],
 'Digital Playground': [
  ('Cheater','https://xmovix.net/en/movies/hd-1080p/7288-cheater.html','https://xmovix.net/uploads/posts/2023-09/thumbs/cheater.webp'),
 ],
 '其他厂商': [
  ('Spicy Office Temptations','https://xmovix.net/en/movies/hd-1080p/8915-spicy-office-temptations.html','https://xmovix.net/uploads/posts/2024-09/thumbs/spicy-office-temptations.webp'),
  ('Fucking Hard Or Hardly Working','https://xmovix.net/en/porno-video/8095-fucking-hard-or-hardly-working.html','https://xmovix.net/uploads/posts/2024-03/fucking-hard-or-hardly-working.webp'),
  ('A Most Wicked Workplace','https://xmovix.net/en/movies/hd-1080p/7915-a-most-wicked-workplace.html','https://xmovix.net/uploads/posts/2024-02/thumbs/a-most-wicked-workplace.webp'),
  ('MILFs @ Work','https://xmovix.net/en/movies/hd-720p/7767-milfs-work.html','https://xmovix.net/uploads/posts/2024-01/thumbs/milfs-work.webp'),
  ('Office Stuffings','https://xmovix.net/en/movies/hd-720p/7553-office-stuffings.html','https://xmovix.net/uploads/posts/2023-11/thumbs/office-stuffings.webp'),
  ('Secretaries In High Heels And Glasses 2','https://xmovix.net/en/movies/hd-720p/7153-secretaries-in-high-heels-and-glasses-2.html','https://xmovix.net/uploads/posts/2023-08/thumbs/secretaries-in-heels-glasses-2.webp'),
  ('Jobless','https://xmovix.net/en/movies/3713-jobless-2017.html','https://xmovix.net/uploads/posts/2021-08/thumbs/1630244427_jobless.webp'),
  ('Tracy 20 ans La Stagiaire Libertine','https://xmovix.net/en/movies/hd-1080p/5668-tracy-20-ans-la-stagiaire-libertine.html','https://xmovix.net/uploads/posts/2022-10/thumbs/tracy-20-ans-la-stagiaire-libertine.webp'),
  ('Office Nymphs 2','https://xmovix.net/en/movies/hd-720p/1473-office-nymphs-2-2017.html','https://xmovix.net/uploads/posts/2019-10/1570724834_office-nymphs-2.webp'),
  ('Secretary Secrets','https://xmovix.net/en/movies/hd-720p/6975-secretary-secrets.html','https://xmovix.net/uploads/posts/2023-07/thumbs/secretary-secrets.webp'),
  ('Ania Real Estate Agency Boss','https://xmovix.net/en/movies/hd-720p/2016-ania-real-estate-agency-boss.html','https://xmovix.net/uploads/posts/2020-01/1579637061_1577622243_ania-real-estate-agency-boss.webp'),
 ],
}

class Spider(Spider):
    def getName(self): return "Marc Dorcel"
    def init(self, extend=""):
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0"
        self.session = requests.Session()
        self.cache = {}
        self.headers = {"User-Agent": self.ua, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "en-US,en;q=0.9", "Referer": "https://m.xmovix.net/"}
        self.host = self._domain()
        self.headers["Referer"] = self.host
        self.mheaders = {"User-Agent": "Linux; Android 12; Pixel 3 XL) AppleWebKit/537.36 Chrome/98.0.4758.101 Mobile Safari/537.36"}
        # 直接分成 36 个分类，一页一个分类：点“第 20 页”就进第 20 页的 24 部，
        # 不再在列表里加“下一页”假条目（那条目没有真预览图，App 也不认）
        self.fallback = [{"type_id": _CAT, "type_name": "Marc Dorcel 第1页"}] + [{"type_id": _CAT + "page/%d/" % n, "type_name": "Marc Dorcel 第%d页" % n} for n in range(2, 37)] + [{"type_id": "stockings:" + s, "type_name": "丝袜·" + s} for s in _STOCKINGS] + [{"type_id": "ol:" + s, "type_name": "OL·" + s} for s in _OL]
        self._apply_extend(extend)
    def _apply_extend(self, extend):
        # extend 里传 cookie=cf_clearance=xxx; _cfuvid=yyy，或直接传 cf_clearance=xxx
        if not extend: return
        s = str(extend).strip()
        if s.startswith("cookie="): s = s[len("cookie="):]
        for part in s.split(";"):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                k, v = k.strip(), v.strip()
                if k in ("cf_clearance", "_cfuvid", "cf_chl_rc_ni", "PHPSESSID", "dle_user_id", "dle_password"):
                    try: self.session.cookies.set(k, v, domain=".xmovix.net")
                    except Exception: pass
    def _is_cf(self, text):
        if not text: return False
        low = text.lower()
        return any(w in low for w in _CF_WORDS)
    def _get(self, url):
        if url in self.cache: return self.cache[url]
        text = ""
        for attempt in range(2):
            try:
                r = self.session.get(url, headers=self.headers, timeout=10, verify=False, allow_redirects=True)
                r.encoding = "utf-8"
                text = r.text or ""
                # 403 / 503 + 验证页：不缓存、不当成正常页面，再等一下重试一次
                if r.status_code in (403, 503) or self._is_cf(text):
                    text = ""
                    time.sleep(1)
                    continue
                break
            except Exception:
                text = ""
                time.sleep(1)
                continue
        # 只有正常页面才缓存，验证页/空页不缓存，下次再试
        if text and not self._is_cf(text):
            self.cache[url] = text
        return text
    def _post(self, url, data):
        try:
            r = self.session.post(url, data=data, headers=self.headers, timeout=10, verify=False, allow_redirects=True)
            r.encoding = "utf-8"
            text = r.text or ""
            return "" if self._is_cf(text) else text
        except Exception:
            return ""
    def _fix(self, u):
        if not u: return ""
        if u.startswith("//"): return "https:" + u
        if u.startswith("/"): return self.host.rstrip("/") + u
        return u
    def _ok(self, u):
        t = self._get(u if u.endswith("/") else u + "/")
        return len(t) > 200 and any(x in t for x in ["xmovix", "XmoviX", "Marc Dorcel", "/en/movies/marc_dorcel/"])
    def _domain(self):
        for u in domain_list:
            if self._ok(u): return u
        return domain_list[0]
    def _mid(self, text, a, b):
        i = text.find(a)
        if i < 0: return ""
        j = text.find(b, i + len(a))
        return "" if j < 0 else text[i + len(a):j].replace("\\", "")
    def _txt(self, s):
        return re.sub(r'\s+', " ", re.sub(r'<[^>]+>', "", html.unescape(s))).strip()
    def _is_ad(self, s):
        if not s: return False
        low = s.lower()
        return any(w in low for w in _AD_WORDS) or any(h in low for h in _AD_HOSTS)
    def _is_bad_url(self, s):
        # .invalid 是保留域名，永远解析不出来，页面里出现就是占位假地址
        if not s: return True
        low = s.lower()
        if any(w in low for w in _BAD_URLS): return True
        # 嵌套地址后面没有影片 ID（如 morencius.com/embed/，Impulses 5 的 Player 3 就是这样），点开也是空页
        path = low.split("?", 1)[0].rstrip("/")
        return path.endswith("/embed") or path.endswith("/e")
    def _pic(self, s):
        for k in ["data-src", "data-original", "data-lazy-src", "src"]:
            m = re.search(r'<img[^>]+%s=["\']([^"\']+)' % k, s)
            if m:
                u = m.group(1).strip()
                if u and "blank" not in u.lower() and "loading" not in u.lower() and "default" not in u.lower():
                    return self._fix(u)
        m = re.search(r'(https?://[^\s"\'<>]+\.(?:webp|jpg|jpeg|png))', s)
        return self._fix(m.group(1)) if m else ""
    def _videos(self, text):
        # 之前的问题：只在同一个 <a> 里找标题+封面，真实站是封面一个链接、标题另一个链接，
        # 封面链接里没有文字、标题链接里没有图，两个都对不上就整页空白。
        # 现在改成：先找所有影片链接，再在链接前后 1500 字符里找标题和封面。
        out, seen = [], set()
        for m in re.finditer(r'href=["\']([^"\']*?/movies/[^"\']+\.html)["\']', text):
            raw_href = m.group(1)
            href = self._fix(raw_href)
            if href in seen: continue
            window = text[max(0, m.start() - 1500):m.start() + 1500]
            names, pic = [], ""
            for am in re.finditer(r'(<a[^>]*href=["\']' + re.escape(raw_href) + r'["\'][^>]*>)([\s\S]*?)</a>', text):
                tag, inner = am.group(1), am.group(2)
                tm = re.search(r'title=["\']([^"\']+)["\']', tag)
                if tm: names.append(tm.group(1).strip())
                alt = re.search(r'alt=["\']([^"\']+)["\']', inner)
                if alt: names.append(alt.group(1).strip())
                t = self._txt(inner)
                if t: names.append(t)
                if not pic: pic = self._pic(tag + inner)
            if not pic: pic = self._pic(window)
            # 标题取最长的那个，封面链接里的空标题、短的“Watch”之类会被长标题盖掉
            # 站方列表标题就是完整英文片名（实测无截断/省略号），但撇号是 &#039; 实体，要解码
            name = max(names, key=len) if names else ""
            name = html.unescape(name).replace("\\'", "'")
            name = re.sub(r'\s+', " ", name).strip()
            if not name or len(name) < 2: continue
            if self._is_ad(href + name): continue
            if not pic: continue
            if self._is_ad(pic) or self._is_bad_url(pic) or "xmovix.net" not in pic: continue
            seen.add(href)
            txt_window = re.sub(r'<img[^>]+>', '', window)
            rm = re.search(r'(20\d\d)', txt_window)
            remark = rm.group(1) if rm else ""
            if "1080" in txt_window or "Full HD" in txt_window: remark = (remark + " Full HD").strip()
            elif "720" in txt_window or re.search(r'\bHD\b', txt_window): remark = (remark + " HD").strip()
            out.append({"vod_id": href, "vod_name": name, "vod_pic": pic, "vod_remarks": remark})
        return out
    def _cat_url(self, pg):
        base = self._fix(_CAT)
        return base if pg <= 1 else base + "page/%d/" % pg
    def _cat_text(self, pg):
        # m 站拿不到内容就换桌面站再试一次，避免整页空白
        text = self._get(self._cat_url(pg))
        if self._videos(text): return text
        alt = "https://xmovix.net" + _CAT + ("page/%d/" % pg if pg > 1 else "")
        alt_text = self._get(alt)
        return alt_text if self._videos(alt_text) else text
    def _page_items(self, items, pg):
        # 手动翻页入口：列表最下面加“下一页”，第 1 页起，第 36 页不加；第 2 页起再加“上一页”
        # TVBox 的列表项点开是详情页，所以“下一页”点开后是一个详情页，
        # 选集里就是下一页的 24 部片子，点哪部播哪部
        out = list(items)
        pic = items[0]["vod_pic"] if items else ""
        if pg > 1:
            out.insert(0, {"vod_id": self._cat_url(pg - 1), "vod_name": "◀ 上一页（第 %d/36 页）" % (pg - 1), "vod_pic": pic, "vod_remarks": "上一页"})
        if pg < 36:
            out.append({"vod_id": self._cat_url(pg + 1), "vod_name": "下一页 ▶（第 %d/36 页）" % (pg + 1), "vod_pic": pic, "vod_remarks": "下一页"})
        # 跳转：列表里不能输数字，所以直接给几个常用页，点一下就到那一页
        for p in (10, 20, 30, 36):
            if p != pg and p != pg + 1:
                out.append({"vod_id": self._cat_url(p), "vod_name": "跳到第 %d/36 页 ▶" % p, "vod_pic": pic, "vod_remarks": "跳转"})
        return out
    def homeContent(self, filter):
        # 只做 Marc Dorcel 一个分类，首页直接给这个分类的第一页，24 部，不加翻页条目
        return {"class": self.fallback, "list": self._videos(self._cat_text(1)), "filters": {}}
    def homeVideoContent(self):
        return {"list": self._videos(self._cat_text(1))}
    def categoryContent(self, cid, pg, filter, ext):
        if str(cid or "").startswith(("stockings:", "ol:")):
            kind, studio = str(cid).split(":", 1)
            films = (_STOCKINGS if kind == "stockings" else _OL).get(studio, [])
            pg = int(pg or 1)
            items = [{"vod_id": u, "vod_name": n, "vod_pic": p, "vod_remarks": studio + (" 丝袜" if kind == "stockings" else " OL")} for n, u, p in films[(pg - 1) * 24:pg * 24]]
            return {"page": pg, "pagecount": (len(films) + 23) // 24, "limit": 24, "total": len(films), "list": items}
        # 分类就是页码：cid 是 /en/movies/marc_dorcel/ 就是第 1 页，
        # /en/movies/marc_dorcel/page/20/ 就是第 20 页；pg 参数也认，cid 优先
        pg = int(pg or 1)
        m = re.search(r'/page/(\d+)/', str(cid or ""))
        if m: pg = int(m.group(1))
        text = self._cat_text(pg)
        return {"page": pg, "pagecount": 36, "limit": 24, "total": 864, "list": self._videos(text)}
    def detailContent(self, ids):
        raw = str(ids[0])
        # 点“下一页/上一页/跳转”进来的：详情页的选集就是那一页的 24 部片子，点片名直接播
        # 翻页项的 ID 现在是真分类页地址（https://.../marc_dorcel/page/2/），App 才会给它加载预览图；
        # 旧的 nextpage:// 也还认
        pg = 0
        if raw.startswith(("nextpage://", "prevpage://")):
            pg = int(raw.split("://", 1)[1] or 1)
        elif "/en/movies/marc_dorcel" in raw:
            m = re.search(r'/page/(\d+)/', raw)
            pg = int(m.group(1)) if m else 1
        if pg:
            items = self._videos(self._cat_text(pg))
            play_url = "#".join(["%s$%s" % (x["vod_name"], x["vod_id"]) for x in items])
            return {"list": [{"vod_id": raw, "vod_name": "Marc Dorcel 第 %d/36 页" % pg, "vod_pic": items[0]["vod_pic"] if items else "", "vod_remarks": "每页 24 个，共 36 页", "vod_content": "点下面选集里的片名直接播。", "vod_play_from": "Marc Dorcel 第 %d 页" % pg, "vod_play_url": play_url}]}
        did = self._fix(ids[0])
        text = html.unescape(self._get(did))
        # 完整英文片名来源：<title>/og:title 是「片名 (年份, 画质) Porn Movie online」，
        # h1 是「片名watch online」粘连的（实测），所以优先 title 清洗，h1 只兜底并剥后缀
        name = ""
        m = re.search(r'<title>([\s\S]*?)</title>', text)
        if m:
            name = self._txt(m.group(1))
            name = re.sub(r'\s*\(\d{4}[^)]*\)\s*Porn Movie online\s*$', "", name)
            name = re.sub(r'\s*Porn Movie online\s*$', "", name).strip()
        if not name:
            hm = re.search(r'<h1[^>]*>([\s\S]*?)</h1>', text)
            if hm: name = re.sub(r'\s*watch online\s*$', "", self._txt(hm.group(1)), flags=re.I).strip()
        name = html.unescape(name).replace("\\'", "'")
        pic = self._pic(text)
        if self._is_ad(pic): pic = ""
        content = ""
        m = re.search(r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\']([^"\']+)["\']', text)
        if m: content = html.unescape(m.group(1)).strip()
        year, area = "", ""
        ym = re.search(r'(20\d\d)\s*[•·]\s*([A-Za-z]+)', text)
        if ym: year, area = ym.group(1), ym.group(2)
        if not year:
            ym = re.search(r'(20\d\d)', text)
            if ym: year = ym.group(1)
        dur = ""
        dm = re.search(r'(\d{1,2}:\d{2}:\d{2})', text)
        if dm: dur = dm.group(1)
        director = " ".join(dict.fromkeys([html.unescape(x).strip() for x in re.findall(r'/watch/director/[^"\']+["\'][^>]*>([^<]+)</a>', text)]))
        actor = " ".join(dict.fromkeys([html.unescape(x).strip() for x in re.findall(r'/watch/name/[^"\']+["\'][^>]*>([^<]+)</a>', text)]))
        tags = " ".join(dict.fromkeys([html.unescape(x).strip() for x in re.findall(r'/tags/[^"\']+["\'][^>]*>([^<]+)</a>', text)]))
        remarks = " ".join([x for x in [year, area, dur, "Full HD" if "1080" in text or "Full HD" in text else "HD" if "720" in text else ""] if x])
        return {"list": [{"vod_id": did, "vod_name": name, "vod_pic": pic, "vod_director": director, "vod_actor": actor, "vod_remarks": remarks, "vod_year": year, "vod_area": area, "vod_tag": tags, "vod_content": content or name, "vod_play_from": next((s + " " + label for data, label in ((_STOCKINGS, "丝袜"), (_OL, "OL")) for s, films in data.items() for n, u, pic2 in films if u == did), "Marc Dorcel"), "vod_play_url": "#".join(["%s$%s" % (p, did) for p in _PLAYER_ORDER])}]}
    def searchContentPage(self, key, quick, pg):
        pg = int(pg or 1)
        # 站搜 POST 到 m 站根目录会被 302 到桌面站，参数丢了就只剩首页；直接 POST 到桌面站的搜索地址
        base = self.host.replace("://m.", "://")
        url = base.rstrip("/") + "/index.php?do=search&subaction=search"
        text = self._post(url, {"do": "search", "subaction": "search", "story": key, "search_start": pg - 1, "result_from": (pg - 1) * 24 + 1})
        # 先查嵌入的其他厂商丝袜片，再查站搜并只保留 Marc Dorcel 的
        out = [{"vod_id": u, "vod_name": n, "vod_pic": p, "vod_remarks": s + " " + label} for data, label in ((_STOCKINGS, "丝袜"), (_OL, "OL")) for s, films in data.items() for n, u, p in films if str(key).lower() in n.lower()]
        for item in self._videos(text):
            if "Marc Dorcel" in self._get(item["vod_id"]):
                out.append(item)
        return {"list": out, "page": pg, "pagecount": 9999, "limit": 24, "total": 999999}
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)
    def _players(self, text):
        # 容器名 -> 嵌套地址：先找点击 JS 里的 s2.src，再找已内嵌的 <iframe src>
        out = {}
        for cont, u in re.findall(r"one\('click',\s*'#([A-Za-z0-9_]+)'[\s\S]{0,600}?s2\.src\s*=\s*[\"']([^\"']+)[\"']", text):
            if u.startswith("http") and not self._is_ad(u) and not self._is_bad_url(u):
                out[cont] = u
        for cont, u in re.findall(r'<div[^>]+id=["\']([A-Za-z0-9_]+)["\'][^>]*>[\s\S]{0,800}?<iframe[^>]+src=["\']([^"\']+)["\']', text):
            if u.startswith("http") and not self._is_ad(u) and not self._is_bad_url(u):
                out.setdefault(cont, u)
        return out
    def playerContent(self, flag, id, vipFlags):
        did = self._fix(str(id).strip().split("$")[-1])
        # 已知地址：先看是不是用户抓过的那部，过期时间戳过了就不用
        for vid, u in _KNOWN_M3U8.items():
            if vid in did and ("1" in str(flag) or not flag):
                tm = re.search(r'/(\d{10})/', u)
                if not tm or int(tm.group(1)) > int(time.time()):
                    return {"parse": 0, "playUrl": "", "url": u, "header": getattr(self, "mheaders", {})}
        text = self._get(did)
        # 撞上人机验证页：不编假地址，parse=1 交回播放器，让真人在播放器网页里点一次验证
        if self._is_cf(text) or not text:
            return {"parse": 1, "playUrl": "", "url": did, "header": getattr(self, "mheaders", {})}
        # 按 flag 找它对应的嵌套地址，parse=1 交回播放器，让播放器在嵌套页里嗅探 m3u8
        # （嵌套页里跑 JS 才会生成带 token 的 m3u8，爬虫直接抓页面是拿不到的）
        players = self._players(text)
        cont = _PLAYER_CONTAINER.get(str(flag).strip())
        if cont and cont in players:
            return {"parse": 1, "playUrl": "", "url": players[cont], "header": getattr(self, "mheaders", {})}
        # 兜底：页面里有任何 filmcdm / filmcdn / voe / playmogo / morencius 嵌套地址，先拿第一个
        for m in re.finditer(r'(https?://[^\s"\'<>]*(?:filmcdm\.top|filmcdn\.top|voe\.sx|playmogo\.com|morencius\.com)[^\s"\'<>]*)', text):
            u = self._fix(html.unescape(m.group(1)).strip())
            if self._is_ad(u) or self._is_cf(u) or self._is_bad_url(u): continue
            if u.endswith(".m3u8") or u.endswith(".mp4"):
                return {"parse": 0, "playUrl": "", "url": u, "header": getattr(self, "mheaders", {})}
            if u.startswith("http"): return {"parse": 1, "playUrl": "", "url": u, "header": getattr(self, "mheaders", {})}
        for pat in [r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', r'<iframe[^>]+src=["\']([^"\']+)["\']', r'<video[^>]+src=["\']([^"\']+)["\']', r'file\s*:\s*["\']([^"\']+\.(?:m3u8|mp4)[^"\']*)["\']', r'source\s+src=["\']([^"\']+)["\']', r'(?:video_url|play_url|url)\s*[:=]\s*["\']([^"\']+\.(?:m3u8|mp4)[^"\']*)["\']']:
            for m in re.finditer(pat, text):
                u = self._fix(html.unescape(m.group(1)).strip())
                if self._is_ad(u) or self._is_cf(u) or self._is_bad_url(u): continue
                if u.startswith("http"): return {"parse": 0, "playUrl": "", "url": u, "header": getattr(self, "mheaders", {})}
        return {"parse": 1, "playUrl": "", "url": did, "header": getattr(self, "mheaders", {})}

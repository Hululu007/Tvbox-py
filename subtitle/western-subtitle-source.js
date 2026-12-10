// Yingxia 字幕源（欧美成人片专用）：AVSubtitles + 迅雷字幕库 + SubtitleCat
// 安装：Yingxia 设置 › 字幕来源 › 添加来源，填托管此文件的 URL（需 https 直链）。
// 播放欧美片（如 Marc Dorcel 的 Luxure: Uninhibited Wives）时在字幕菜单选「在线搜索」，
// 脚本按完整英文片名四源并发查，中文优先、英文兜底。番号片请用另一个番号字幕源。
// 规范：Docs/subtitles.md（manifest schema 1，QuickJS sandbox，$http 只达 domains 白名单）。
// 说明：只接成人字幕站。2026-12-10 实测 SubtitleTrans 有 Marc Dorcel 条目（中/英/日，付费定制为主）
// 但 VM 与新加坡 IP 均被 Cloudflare 挑战、搜索接口无法验证，未纳入；通用站（OpenSubtitles/SubDL/
// Podnapisi/YIFY 等）按 Wilson 要求不加。
const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1';

function cleanTitle(hint) {
let t = String(hint.title || hint.fileName || '');
t = t.replace(/\.(mkv|mp4|avi|mov|ts|m4v)$/i, '');
t = t.replace(/[\[)）]*[\]】)）]/g, ' '); // 去掉 [中文字幕] (2026) 等括号内容
t = t.replace(/\b(19|20)\d{2}\b/g, ' '); // 去掉年份
t = t.replace(/marc\s*dorcel/i, ' '); // 厂牌名不参与搜索
t = t.replace(/\b(1080p|720p|480p|2160p|4k|hevc|x26[45]|web-?dl|bluray|full\s*hd|hd)\b/gi, ' ');
t = t.replace(/[._]+/g, ' ').replace(/\s+/g, ' ').trim();
return t;
}
function wordsOf(s) {
return String(s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
.split(/[^a-z0-9]+/).filter(w => w.length > 1 &&!/^(the|a|an|of|and|to|in|on|my|xxx)$/.test(w))
.map(w => /^(wives|wifes)$/.test(w)? 'wife': w.length > 4 && w.endsWith('s')? w.slice(0, -1): w);
}
// 副标题词（冒号后）权重翻倍：同系列片只差副标题，Unleashed/Nights 这种区分词必须压过系列名
function titleInfo(title) {
const sub = title.includes(':')? title.split(':').slice(1).join(':'): '';
return { words: wordsOf(title), subWords: new Set(wordsOf(sub))};
}
// 相关性：片名词在候选名里命中比例。欧美字幕站模糊搜索噪声大（如搜 Luxure 出一堆同名老片），
// 命中太低的直接丢，宁缺毋滥；标题里带真实片名，用户能自己判断是不是同一部。
function relevance(info, candName) {
if (!info.words.length) return 0;
const cand = new Set(wordsOf(candName));
let hit = 0, total = 0;
for (const w of info.words) {
const weight = info.subWords.has(w)? 2: 1;
total += weight;
if (cand.has(w)) hit += weight;
}
return hit / total;
}
// 精确匹配：副标题区分词全命中（如 Unleashed 在候选名里），同系列其他片不算
function isExact(info, candName) {
if (relevance(info, candName) >= 0.99) return true;
if (!info.subWords.size) return false;
const cand = new Set(wordsOf(candName));
return [...info.subWords].every(w => cand.has(w));
}
function langRank(lang) {
return lang === 'zh-Hans'? 0: lang === 'zh-Hant'? 1: lang === 'en'? 2: lang === 'fr'? 3: 4;
}
// app 按设备语言打分重排，英文也算“你的语言”；中文带 downloads 加权保证排英文前面
function zhBoost(language) {
return language === 'zh-Hans'? 100000: language === 'zh-Hant'? 10000: undefined;
}
function unescapeHtml(s) {
return String(s || '').replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'")
.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&nbsp;/g, ' ');
}
async function safe(fn) { try { return await fn();} catch { return [];}}
function within(promise, ms) {
return Promise.race([promise, new Promise(done => setTimeout(() => done([]), ms))]);
}

// AVSubtitles：欧美片中字主力。整名搜噪声大，改搜冒号前系列名/首词，再按标题相关性筛，
// 进影片页取 zh/en/fr 字幕行。下载 zip 免登录（resolve 时建会话自己解压）。
async function searchAvsub(title, info) {
const series = title.split(':')[0].trim();
const query = series.length >= 3? series: title;
const r = await $http.get('https://www.avsubtitles.com/search_results.php', { query: { search: query}, headers: { 'User-Agent': UA}});
if (!r.ok) return [];
const movies = [];
const seen = new Set();
const link = /<a[^>]+href="(\/movie\d+\/[^"#]+)"[^>]*>([^<]{2,90})<\/a>/g;
let m;
while ((m = link.exec(r.text))) {
const name = unescapeHtml(m[2]).trim();
if (seen.has(m[1]) || /^(details|reviews)$/i.test(name)) continue;
seen.add(m[1]);
const rel = relevance(info, name);
if (isExact(info, name)) movies.push({ path: m[1], name, rel, exact: true});
}
movies.sort((a, b) => b.rel - a.rel);
const out = [];
for (const movie of movies.slice(0, 3)) {
const page = await $http.get('https://www.avsubtitles.com' + movie.path, { headers: { 'User-Agent': UA}});
if (!page.ok) continue;
const row = /href="(\/movie\d+\/[^"]*\/subtitles\/(zh|en|fr)\/(\d+))"/g;
let mm;
const perLang = {};
while ((mm = row.exec(page.text))) {
const language = mm[2] === 'zh'? 'zh-Hans': mm[2];
perLang[language] = (perLang[language] || 0) + 1;
if (perLang[language] > 1) continue; // 每片每语言只留 1 条，免得同片重复刷屏
out.push({
id: 'avsub:' + mm[3], rel: movie.rel, exact: movie.exact,
title: `[AVSubtitles] ${movie.name} ${mm[2] === 'zh'? '中文': mm[2] === 'en'? 'English': 'Français'}`,
language, format: 'srt', downloads: zhBoost(language),
token: JSON.stringify({ src: 'avsub', path: mm[1]}),
});
}
}
return out;
}

// 迅雷字幕库：按英文片名查，文件名相关性过滤（它模糊匹配会返回同系列其他部，标题里带真实文件名）
async function searchXunlei(title, info) {
const r = await $http.get('https://api-shoulei-ssl.xunlei.com/oracle/subtitle',
{ query: { name: title}, headers: { 'User-Agent': UA}, timeout: 4000});
if (!r.ok) return [];
const data = r.json()?.data || [];
const seen = new Set();
return data
.filter(x => x.url && isExact(info, x.name))
.filter(x =>!seen.has((x.name || '').toLowerCase()) && seen.add((x.name || '').toLowerCase()))
.sort((a, b) => relevance(info, b.name) - relevance(info, a.name))
.slice(0, 4)
.map(x => {
const langs = (x.languages || []).join('/');
const language = /简/.test(langs)? 'zh-Hans': /繁/.test(langs)? 'zh-Hant': /英/.test(langs)? 'en': 'zh-Hans';
return {
id: 'xunlei:' + (x.gcid || x.url), rel: relevance(info, x.name), exact: isExact(info, x.name),
title: `[迅雷] ${x.name || title} ${langs}`,
language, format: (x.ext || 'srt').toLowerCase(), downloads: zhBoost(language),
token: JSON.stringify({ src: 'xunlei', url: x.url, name: x.name || 'subtitle.srt'}),
};
});
}

// SubtitleCat：按片名搜。注意部分条目详情页还在但 srt 文件已失效（全 404），
// 也有条目详情页根本没有 srt 链接；搜索阶段就进详情页验链接、按实际可用语言标注，
// 无可用链接的条目直接丢，不把死候选丢给用户点。resolve 自己下载验证返回文本。
function subcatLinkRank(u) {
return /-zh-CN\.srt$/i.test(u)? 0: /-zh-TW\.srt$/i.test(u)? 1: /-en\.srt$/i.test(u)? 2: /-fr\.srt$/i.test(u)? 3: 4;
}
function subcatLinks(html) {
const links = [...String(html || '').matchAll(/href="([^"]+\.srt)"/g)].map(x => unescapeHtml(x[1]));
return [...new Set(links)].sort((a, b) => subcatLinkRank(a) - subcatLinkRank(b)).slice(0, 6);
}
async function searchSubcat(title, info) {
const r = await $http.get('https://www.subtitlecat.com/', { query: { search: title.toLowerCase()}, headers: { 'User-Agent': UA}});
if (!r.ok) return [];
const entries = [];
const seen = new Set();
const link = /href="(subs\/\d+\/[^"]+\.html)"/g;
let m;
while ((m = link.exec(r.text)) && entries.length < 12) {
const path = unescapeHtml(m[1]);
if (seen.has(path)) continue;
seen.add(path);
let name = path.split('/').pop().replace(/\.html$/, '');
try { name = decodeURIComponent(name);} catch {}
const rel = relevance(info, name);
if (!isExact(info, name)) continue;
entries.push({ path, name, rel, exact: isExact(info, name)});
}
entries.sort((a, b) => (b.exact - a.exact) || b.rel - a.rel);
const checked = await Promise.all(entries.slice(0, 6).map(async e => {
try {
let detailPath = e.path; try { detailPath = decodeURIComponent(e.path);} catch {}
const page = await $http.get(encodeURI('https://www.subtitlecat.com/' + detailPath), { headers: { 'User-Agent': UA}});
if (!page.ok) return null;
const links = subcatLinks(page.text);
if (!links.length) return null;
// 链接在但文件可能已 404，逐个验到真能下的为止，死条目不进候选
let best = '';
for (const u of links.slice(0, 3)) {
try {
const abs = u.startsWith('http')? u: 'https://www.subtitlecat.com' + (u.startsWith('/')? u: '/' + u);
const dl = await $http.get(encodeURI(abs), { headers: { 'User-Agent': UA}, encoding: 'iso-8859-1'});
if (dl.ok && dl.text.includes('-->')) { best = u; break;}
} catch {}
}
if (!best) return null;
const orderedLinks = [best,...links.filter(u => u !== best)];
const language = /-zh-CN\.srt$/i.test(best)? 'zh-Hans': /-zh-TW\.srt$/i.test(best)? 'zh-Hant'
: /-en\.srt$/i.test(best)? 'en': /-fr\.srt$/i.test(best)? 'fr': '';
const label = language === 'zh-Hans'? ' 中文': language === 'zh-Hant'? ' 繁體': language === 'en'? ' English': language === 'fr'? ' Français': '';
return {
id: 'subcat:' + e.path, rel: e.rel, exact: e.exact, title: `[SubtitleCat] ${e.name}${label}`, language, format: 'srt',
downloads: zhBoost(language),
token: JSON.stringify({ src: 'subcat', path: e.path, links: orderedLinks}),
};
} catch { return null;}
}));
return checked.filter(Boolean);
}

// zip/gz 解压（AVSubtitles zip 必须带会话 Cookie，app 带不上，脚本自己下自己解）
function latin1Bytes(text) {
const out = new Uint8Array(text.length);
for (let i = 0; i < text.length; i++) out[i] = text.charCodeAt(i) & 255;
return out;
}
function decodeSubText(bytes) {
if (bytes[0] === 0xFF && bytes[1] === 0xFE) return new TextDecoder('utf-16le').decode(bytes);
if (bytes[0] === 0xFE && bytes[1] === 0xFF) return new TextDecoder('utf-16be').decode(bytes);
const utf8 = new TextDecoder('utf-8').decode(bytes);
const bad = (utf8.match(/\uFFFD/g) || []).length;
if (bad > 4) {
const gb = new TextDecoder('gb18030').decode(bytes);
if ((gb.match(/\uFFFD/g) || []).length < bad) return gb;
}
return utf8;
}
function unzipSubtitle(bytes) {
const u16 = o => bytes[o] | (bytes[o + 1] << 8);
const u32 = o => (bytes[o] | (bytes[o + 1] << 8) | (bytes[o + 2] << 16) | (bytes[o + 3] << 24)) >>> 0;
let eocd = -1;
for (let i = bytes.length - 22; i >= 0 && i >= bytes.length - 65557; i--) {
if (u32(i) === 0x06054b50) { eocd = i; break;}
}
if (eocd < 0) throw new SubtitleError('downloadFailed', '下载的不是 zip');
const count = u16(eocd + 10);
let p = u32(eocd + 16);
let best = null;
for (let n = 0; n < count && p + 46 <= bytes.length; n++) {
if (u32(p)!== 0x02014b50) break;
const method = u16(p + 10), size = u32(p + 24);
const nameLen = u16(p + 28), extraLen = u16(p + 30), commentLen = u16(p + 32);
const local = u32(p + 42);
const nameBytes = bytes.subarray(p + 46, p + 46 + nameLen);
let name = new TextDecoder('utf-8').decode(nameBytes);
if (name.includes('\uFFFD')) name = new TextDecoder('gb18030').decode(nameBytes);
if (/\.(srt|ass|ssa|vtt)$/i.test(name) &&!name.startsWith('__MACOSX/')) {
if (!best || size > best.size) best = { name, method, size, local};
}
p += 46 + nameLen + extraLen + commentLen;
}
if (!best) throw new SubtitleError('downloadFailed', 'zip 里没有字幕文件');
const lp = best.local;
if (u32(lp)!== 0x04034b50) throw new SubtitleError('downloadFailed', 'zip 损坏');
const dataAt = lp + 30 + u16(lp + 26) + u16(lp + 28);
const compSize = u32(lp + 18) || (bytes.length - dataAt);
const comp = bytes.subarray(dataAt, dataAt + compSize);
let data;
if (best.method === 0) data = comp;
else if (best.method === 8) data = globalThis.pako.inflateRaw(comp);
else throw new SubtitleError('downloadFailed', 'zip 压缩方式不支持');
return { name: best.name.split('/').pop(), text: decodeSubText(data)};
}

const subtitleSource = {
manifest: {
schema: 1, id: 'western-subs', name: '欧美字幕',
version: '3', minimumHost: 1,
domains: ['avsubtitles.com', 'api-shoulei-ssl.xunlei.com', 'geilijiasu.com', 'subtitlecat.com',
],
languages: ['zh-Hans', 'zh-Hant', 'en', 'fr'],
homepage: 'https://avsubtitles.com',
},

async search(hint, context) {
const title = cleanTitle(hint);
if (!title) return [];
const info = titleInfo(title);
const [av, xl, sc] = await Promise.all([
within(safe(() => searchAvsub(title, info)), 10000),
within(safe(() => searchXunlei(title, info)), 8000),
within(safe(() => searchSubcat(title, info)), 12000),
]);
const srcRank = t => t.startsWith('[AVSubtitles]')? 0: t.startsWith('[迅雷]')? 1: t.startsWith('[SubtitleCat]')? 2: 3;
// 严格精确匹配（Wilson 要求）：副标题关键词必须命中，同系列其他片、站方别名
// （如 Indecent Wives 对 Uninhibited Wives）全部丢弃，宁可搜不到不要错片字幕。
// 精确中文 > 精确英文：fileMatch(+100) 顶到其他源模糊结果前面，downloads 分档保中文在前。
const sorted = [...av,...xl,...sc]
.sort((a, b) => (b.exact - a.exact) || langRank(a.language) - langRank(b.language)
|| (b.rel || 0) - (a.rel || 0) || srcRank(a.title) - srcRank(b.title));
const exact = sorted.filter(c => c.exact);
return exact.slice(0, 20).map(({ rel, exact: isEx,...c}) => ({
...c,
fileMatch: isEx || undefined,
downloads: isEx? (langRank(c.language) <= 1? 100000: 1000)
: langRank(c.language) === 0? 10000: langRank(c.language) === 1? 1000: undefined,
}));
},

async resolve(candidate, context) {
const t = JSON.parse(candidate.token || '{}');
if (t.src === 'xunlei') {
return { url: t.url, name: t.name, format: 'srt', headers: { 'User-Agent': UA}};
}
if (t.src === 'subcat') {
let links = Array.isArray(t.links)? t.links: [];
if (!links.length) {
let detailPath = t.path; try { detailPath = decodeURIComponent(t.path);} catch {}
const page = await $http.get(encodeURI('https://www.subtitlecat.com/' + detailPath), { headers: { 'User-Agent': UA}});
if (!page.ok) throw SubtitleError.from(page, 'SubtitleCat');
links = subcatLinks(page.text);
}
if (!links.length) throw new SubtitleError('downloadFailed', 'SubtitleCat 条目里没有 srt');
// 详情页列的语言文件可能已失效（404），逐个自己下载验证，拿到含时间轴的才返回文本
for (const pick of links) {
const url = pick.startsWith('http')? pick: 'https://www.subtitlecat.com' + (pick.startsWith('/')? pick: '/' + pick);
try {
const dl = await $http.get(encodeURI(url), { headers: { 'User-Agent': UA}, encoding: 'iso-8859-1'});
if (!dl.ok) continue;
const text = decodeSubText(latin1Bytes(dl.text));
if (!text.includes('-->')) continue;
let name = url.split('/').pop(); try { name = decodeURIComponent(name);} catch {}
return { text, name, format: 'srt'};
} catch {}
}
throw new SubtitleError('downloadFailed', 'SubtitleCat 字幕文件已失效');
}
if (t.src === 'avsub') {
const detail = await $http.get('https://www.avsubtitles.com' + t.path, { headers: { 'User-Agent': UA}});
if (!detail.ok) throw SubtitleError.from(detail, 'AVSubtitles');
const subid = detail.text.match(/name="subid" value="(\d+)"/)?.[1];
const revid = detail.text.match(/name="revid" value="(\d+)"/)?.[1];
if (!subid ||!revid) throw new SubtitleError('downloadFailed', 'AVSubtitles 找不到下载参数');
const dlPage = `https://www.avsubtitles.com/download_page.php?subid=${subid}&revid=${revid}`;
await $http.get(dlPage, { headers: { 'User-Agent': UA}});
const zip = await $http.get(`https://www.avsubtitles.com/download_sub.php?subid=${subid}&revid=${revid}`,
{ headers: { 'User-Agent': UA, Referer: dlPage}, encoding: 'iso-8859-1'});
if (!zip.ok) throw SubtitleError.from(zip, 'AVSubtitles');
const sub = unzipSubtitle(latin1Bytes(zip.text));
if (!sub.text.includes('-->') &&!sub.text.includes('[Events]')) {
throw new SubtitleError('downloadFailed', 'AVSubtitles 字幕内容异常');
}
return { text: sub.text, name: sub.name, format: sub.name.split('.').pop().toLowerCase()};
}
throw new SubtitleError('failed', '未知字幕来源');
},
};

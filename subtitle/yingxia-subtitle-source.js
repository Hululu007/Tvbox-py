// Yingxia 字幕源：迅雷字幕库 + AVSubtitles + SubtitleCat（番号中字三源合并）
// 安装：Yingxia 设置 › 字幕源 › 按地址添加，填托管此文件的 URL（需 https 直链）。
// 播放时在字幕菜单选「在线搜索」，脚本从片名提取番号（如 MIAB-201），三源并发查，中文优先。
// 规范：Docs/subtitles.md（manifest schema 1，QuickJS sandbox，$http 只达 domains 白名单）。
const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1';

function codeOf(hint) {
    const text = `${hint.fileName || ''} ${hint.title || ''}`.toUpperCase();
    const fc2 = text.match(/FC2[-\s]?PPV[-\s]?(\d{5,8})/);
    if (fc2) return 'FC2-PPV-' + fc2[1];
    const m = text.match(/\b([A-Z]{2,7})[-\s_]?(\d{2,5})\b/);
    if (m && !/^(S|EP|E|HD|FHD|UHD)$/.test(m[1])) return m[1] + '-' + m[2];
    return '';
}
function langRank(lang) {
    if (lang === 'zh-Hans') return 0;
    if (lang === 'zh-Hant') return 1;
    if (lang === 'en') return 2;
    if (lang === 'ja') return 3;
    return 4;
}
function unescapeHtml(s) {
    return String(s || '').replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'")
        .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&nbsp;/g, ' ');
}
async function safe(fn) { try { return await fn(); } catch { return []; } }
// 慢源限时：超过 ms 还没回来就当它没结果，不能拖着整个搜索被 app 的时限放弃
function within(promise, ms) {
    return Promise.race([promise, new Promise(done => setTimeout(() => done([]), ms))]);
}
// app 会按设备语言给候选打分重排（英文也在设备语言里，会标“你的语言”），
// 脚本返回顺序压不过它。中文候选带 downloads 加权（app 热度分上限 +10），
// 保证简体排在英文前面；繁体次之。
function zhBoost(language) {
    return language === 'zh-Hans' ? 100000 : language === 'zh-Hant' ? 10000 : undefined;
}

// 迅雷字幕库：中字主力，srt 直链。手机网络下单次请求可能失败/超时，
// 失败或空结果时换小写番号再试一次，中文候选必须拿到。
async function searchXunlei(code) {
    for (const name of [code, code.toLowerCase()]) {
        const out = await safe(async () => {
            const r = await $http.get('https://api-shoulei-ssl.xunlei.com/oracle/subtitle',
                { query: { name }, headers: { 'User-Agent': UA }, timeout: 3000 });
            if (!r.ok) return [];
            const data = r.json()?.data || [];
            const seen = new Set();
            // 同名重复条目很多，按文件名去重；文件名带番号的排前面，最多 4 条
            const uniq = data.filter(x => x.url && !seen.has((x.name || x.url).toLowerCase()) && seen.add((x.name || x.url).toLowerCase()));
            uniq.sort((a, b) => (String(b.name || '').toUpperCase().includes(code) ? 1 : 0) - (String(a.name || '').toUpperCase().includes(code) ? 1 : 0));
            return uniq.slice(0, 4).map(x => {
                const langs = (x.languages || []).join('/');
                const language = /简/.test(langs) ? 'zh-Hans' : /繁/.test(langs) ? 'zh-Hant' : /英/.test(langs) ? 'en' : 'zh-Hans';
                return {
                    id: 'xunlei:' + (x.gcid || x.url), title: `[迅雷] ${x.name || code} ${langs}`,
                    language, format: (x.ext || 'srt').toLowerCase(), downloads: zhBoost(language),
                    token: JSON.stringify({ src: 'xunlei', url: x.url, name: x.name || code + '.srt' }),
                };
            });
        });
        if (out.length) return out;
    }
    return [];
}

// AVSubtitles：搜索→影片页→字幕行（中文/英文/日文），下载 zip 免登录（resolve 时建会话）
async function searchAvsub(code) {
    const r = await $http.get('https://www.avsubtitles.com/search_results.php', { query: { search: code }, headers: { 'User-Agent': UA } });
    if (!r.ok) return [];
    const movie = r.text.match(/href="(\/movie\d+\/[^"]+)"/);
    if (!movie) return [];
    const page = await $http.get('https://www.avsubtitles.com' + movie[1], { headers: { 'User-Agent': UA } });
    if (!page.ok) return [];
    const out = [];
    const row = /href="(\/movie\d+\/[^"]*\/subtitles\/(zh|en|ja)\/(\d+))"/g;
    let m;
    while ((m = row.exec(page.text)) && out.length < 6) {
        const language = m[2] === 'zh' ? 'zh-Hans' : m[2];
        out.push({
            id: 'avsub:' + m[3], title: `[AVSubtitles] ${code} ${m[2] === 'zh' ? '中文' : m[2] === 'en' ? 'English' : '日本語'}`,
            language, format: 'srt', downloads: zhBoost(language),
            token: JSON.stringify({ src: 'avsub', path: m[1] }),
        });
    }
    return out;
}

// SubtitleCat：搜索→条目页，resolve 时挑 zh-CN/zh-TW/en 的 srt
async function searchSubcat(code) {
    const r = await $http.get('https://www.subtitlecat.com/', { query: { search: code.toLowerCase() }, headers: { 'User-Agent': UA } });
    if (!r.ok) return [];
    const out = [];
    const seen = new Set();
    const link = /href="(subs\/\d+\/[^"]+\.html)"/g;
    let m;
    while ((m = link.exec(r.text)) && out.length < 5) {
        const path = unescapeHtml(m[1]);
        if (seen.has(path)) continue;
        seen.add(path);
        const name = decodeURIComponent(path.split('/').pop().replace(/\.html$/, ''));
        const language = /zh[-_.]?tw|繁/i.test(name) ? 'zh-Hant' : /简体|中文|zh[-_.]?(cn|hans)|\.zh\b/i.test(name) ? 'zh-Hans' : /english|[-_.]en\b|preview-en/i.test(name) ? 'en' : /japanese|[-_.]ja\b|whisperjav/i.test(name) ? 'ja' : '';
        out.push({
            id: 'subcat:' + path, title: `[SubtitleCat] ${name}`, language, format: 'srt', downloads: zhBoost(language),
            token: JSON.stringify({ src: 'subcat', path }),
        });
    }
    return out;
}


// JAV字幕 javzimu.com：聚合中字，/api/search?name=番号。站方对陌生 IP 要求验证码/Turnstile，
// 沙盒里过不了验证时静默返回空（手机 IP 若有免费额度则能出结果）。下载 /api/download?cid&ext&name&_ts&_sig。
async function searchJavzimu(code) {
    const r = await $http.get('https://javzimu.com/api/search', { query: { name: code }, headers: { 'User-Agent': UA } });
    if (!r.ok) return [];
    let answer;
    try { answer = r.json(); } catch { return []; }
    const data = Array.isArray(answer) ? answer : (answer.data || answer.results || answer.items || []);
    return data.filter(x => x && (x.cid || x.url)).slice(0, 8).map(x => {
        const langs = Array.isArray(x.languages) ? x.languages.join('/') : String(x.language || '中文');
        const language = /繁/.test(langs) ? 'zh-Hant' : /英|en/i.test(langs) ? 'en' : 'zh-Hans';
        return {
            id: 'javzimu:' + (x.cid || x.url), title: `[JAV字幕] ${x.name || code} ${langs}`,
            language, format: String(x.ext || 'srt').toLowerCase(), downloads: zhBoost(language),
            token: JSON.stringify({ src: 'javzimu', cid: x.cid, ext: x.ext || 'srt', name: x.name || code + '.srt', ts: x._ts || x.ts, sig: x._sig || x.sig, url: x.url }),
        };
    });
}

// AVSubtitles 的 zip 必须带会话 Cookie 下载，app 拿地址下载时带不上脚本会话的 Cookie
// （PHPSESSID 在搜索时就种下了，下载页不再下发新 Cookie，提取不到），站方会 302 到 error_403。
// 所以脚本自己带会话下载 zip（iso-8859-1 无损拿字节），pako 解压，返回字幕文本。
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
        if (u32(i) === 0x06054b50) { eocd = i; break; }
    }
    if (eocd < 0) throw new SubtitleError('downloadFailed', 'AVSubtitles 下载的不是 zip');
    const count = u16(eocd + 10);
    let p = u32(eocd + 16);
    let best = null;
    for (let n = 0; n < count && p + 46 <= bytes.length; n++) {
        if (u32(p) !== 0x02014b50) break;
        const method = u16(p + 10), size = u32(p + 24);
        const nameLen = u16(p + 28), extraLen = u16(p + 30), commentLen = u16(p + 32);
        const local = u32(p + 42);
        const nameBytes = bytes.subarray(p + 46, p + 46 + nameLen);
        let name = new TextDecoder('utf-8').decode(nameBytes);
        if (name.includes('\uFFFD')) name = new TextDecoder('gb18030').decode(nameBytes);
        if (/\.(srt|ass|ssa|vtt)$/i.test(name) && !name.startsWith('__MACOSX/')) {
            if (!best || size > best.size) best = { name, method, size, local };
        }
        p += 46 + nameLen + extraLen + commentLen;
    }
    if (!best) throw new SubtitleError('downloadFailed', 'AVSubtitles zip 里没有字幕文件');
    const lp = best.local;
    if (u32(lp) !== 0x04034b50) throw new SubtitleError('downloadFailed', 'AVSubtitles zip 损坏');
    const dataAt = lp + 30 + u16(lp + 26) + u16(lp + 28);
    const compSize = u32(lp + 18) || (bytes.length - dataAt);
    const comp = bytes.subarray(dataAt, dataAt + compSize);
    let data;
    if (best.method === 0) data = comp;
    else if (best.method === 8) data = globalThis.pako.inflateRaw(comp);
    else throw new SubtitleError('downloadFailed', 'AVSubtitles zip 压缩方式不支持');
    return { name: best.name.split('/').pop(), text: decodeSubText(data) };
}

const subtitleSource = {
    manifest: {
        schema: 1, id: 'jav-subs-3in1', name: '番号字幕（迅雷/JAV字幕/SubtitleCat/AVSubtitles）',
        version: '3', minimumHost: 1,
        domains: ['api-shoulei-ssl.xunlei.com', 'geilijiasu.com', 'avsubtitles.com', 'subtitlecat.com', 'javzimu.com'],
        languages: ['zh-Hans', 'zh-Hant', 'en', 'ja'],
        homepage: 'https://avsubtitles.com',
    },

    async search(hint, context) {
        const code = codeOf(hint);
        const query = code || String(hint.title || '').trim();
        if (!query) return [];
        // 迅雷先行并给足重试时间；其余三源限时，慢了就放弃，不能拖死整个搜索
        const [xl, jz, av, sc] = await Promise.all([
            searchXunlei(query),
            within(safe(() => searchJavzimu(query)), 6000),
            within(safe(() => searchAvsub(query)), 6000),
            within(safe(() => searchSubcat(query)), 6000),
        ]);
        const srcRank = t => t.startsWith('[迅雷]') ? 0 : t.startsWith('[JAV字幕]') ? 1 : t.startsWith('[SubtitleCat]') ? 2 : 3;
        const sorted = [...xl, ...jz, ...sc, ...av]
            .sort((a, b) => langRank(a.language) - langRank(b.language) || srcRank(a.title) - srcRank(b.title));
        // 中文全保留，非中文最多留 6 条，免得英文/日文把列表挤满
        const zh = sorted.filter(c => langRank(c.language) <= 1);
        const other = sorted.filter(c => langRank(c.language) > 1).slice(0, 6);
        return [...zh, ...other].slice(0, 20);
    },

    async resolve(candidate, context) {
        const t = JSON.parse(candidate.token || '{}');
        if (t.src === 'xunlei') {
            return { url: t.url, name: t.name, format: 'srt', headers: { 'User-Agent': UA } };
        }
        if (t.src === 'javzimu') {
            if (t.url && !t.cid) return { url: t.url, name: t.name, format: t.ext || 'srt', headers: { 'User-Agent': UA } };
            const q = new URLSearchParams({ cid: t.cid || '', ext: t.ext || 'srt', name: t.name || 'subtitle.srt' });
            if (t.ts != null) q.append('_ts', String(t.ts));
            if (t.sig) q.append('_sig', t.sig);
            return { url: 'https://javzimu.com/api/download?' + q.toString(), name: t.name, format: t.ext || 'srt', headers: { 'User-Agent': UA, Referer: 'https://javzimu.com/' } };
        }
        if (t.src === 'subcat') {
            let detailPath = t.path; try { detailPath = decodeURIComponent(t.path); } catch {}
            const page = await $http.get(encodeURI('https://www.subtitlecat.com/' + detailPath), { headers: { 'User-Agent': UA } });
            if (!page.ok) throw SubtitleError.from(page, 'SubtitleCat');
            const links = [...page.text.matchAll(/href="([^"]+\.srt)"/g)].map(x => unescapeHtml(x[1]));
            const pick = links.find(u => /-zh-CN\.srt$/i.test(u)) || links.find(u => /-zh-TW\.srt$/i.test(u))
                || links.find(u => /-en\.srt$/i.test(u)) || links[0];
            if (!pick) throw new SubtitleError('downloadFailed', 'SubtitleCat 条目里没有 srt');
            const url = pick.startsWith('http') ? pick : 'https://www.subtitlecat.com' + (pick.startsWith('/') ? pick : '/' + pick);
            return { url: encodeURI(url), name: decodeURIComponent(url.split('/').pop()), format: 'srt', headers: { 'User-Agent': UA } };
        }
        if (t.src === 'avsub') {
            const detail = await $http.get('https://www.avsubtitles.com' + t.path, { headers: { 'User-Agent': UA } });
            if (!detail.ok) throw SubtitleError.from(detail, 'AVSubtitles');
            const subid = detail.text.match(/name="subid" value="(\d+)"/)?.[1];
            const revid = detail.text.match(/name="revid" value="(\d+)"/)?.[1];
            if (!subid || !revid) throw new SubtitleError('downloadFailed', 'AVSubtitles 找不到下载参数');
            // 先开下载页让会话生效，再由脚本自己带会话 Cookie 下载 zip 解压返回文本
            const dlPage = `https://www.avsubtitles.com/download_page.php?subid=${subid}&revid=${revid}`;
            await $http.get(dlPage, { headers: { 'User-Agent': UA } });
            const zip = await $http.get(`https://www.avsubtitles.com/download_sub.php?subid=${subid}&revid=${revid}`,
                { headers: { 'User-Agent': UA, Referer: dlPage }, encoding: 'iso-8859-1' });
            if (!zip.ok) throw SubtitleError.from(zip, 'AVSubtitles');
            const sub = unzipSubtitle(latin1Bytes(zip.text));
            if (!sub.text.includes('-->') && !sub.text.includes('[Events]')) {
                throw new SubtitleError('downloadFailed', 'AVSubtitles 字幕内容异常');
            }
            return { text: sub.text, name: sub.name, format: sub.name.split('.').pop().toLowerCase() };
        }
        throw new SubtitleError('failed', '未知字幕来源');
    },
};

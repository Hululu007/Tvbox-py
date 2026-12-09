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

// 迅雷字幕库：中字主力，srt 直链
async function searchXunlei(code) {
    const r = await $http.get('https://api-shoulei-ssl.xunlei.com/oracle/subtitle', { query: { name: code }, headers: { 'User-Agent': UA } });
    if (!r.ok) return [];
    const data = r.json()?.data || [];
    const seen = new Set();
    return data.filter(x => x.url && !seen.has(x.url) && seen.add(x.url)).slice(0, 8).map(x => {
        const langs = (x.languages || []).join('/');
        const language = /简/.test(langs) ? 'zh-Hans' : /繁/.test(langs) ? 'zh-Hant' : /英/.test(langs) ? 'en' : '';
        return {
            id: 'xunlei:' + (x.gcid || x.url), title: `[迅雷] ${x.name || code} ${langs}`,
            language, format: (x.ext || 'srt').toLowerCase(), downloads: x.score || undefined,
            token: JSON.stringify({ src: 'xunlei', url: x.url, name: x.name || code + '.srt' }),
        };
    });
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
            language, format: 'srt',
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
        const language = /简体|中文|zh/i.test(name) ? 'zh-Hans' : /english/i.test(name) ? 'en' : /japanese/i.test(name) ? 'ja' : '';
        out.push({
            id: 'subcat:' + path, title: `[SubtitleCat] ${name}`, language, format: 'srt',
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
            language, format: String(x.ext || 'srt').toLowerCase(),
            token: JSON.stringify({ src: 'javzimu', cid: x.cid, ext: x.ext || 'srt', name: x.name || code + '.srt', ts: x._ts || x.ts, sig: x._sig || x.sig, url: x.url }),
        };
    });
}

const subtitleSource = {
    manifest: {
        schema: 1, id: 'jav-subs-3in1', name: '番号字幕（迅雷/JAV字幕/AVSubtitles/SubtitleCat）',
        version: '1', minimumHost: 1,
        domains: ['api-shoulei-ssl.xunlei.com', 'geilijiasu.com', 'avsubtitles.com', 'subtitlecat.com', 'javzimu.com'],
        languages: ['zh-Hans', 'zh-Hant', 'en', 'ja'],
        homepage: 'https://avsubtitles.com',
    },

    async search(hint, context) {
        const code = codeOf(hint);
        const query = code || String(hint.title || '').trim();
        if (!query) return [];
        const [xl, jz, av, sc] = await Promise.all([
            safe(() => searchXunlei(query)),
            safe(() => searchJavzimu(query)),
            safe(() => searchAvsub(query)),
            safe(() => searchSubcat(query)),
        ]);
        const srcRank = t => t.startsWith('[迅雷]') ? 0 : t.startsWith('[JAV字幕]') ? 1 : t.startsWith('[AVSubtitles]') ? 2 : 3;
        return [...xl, ...jz, ...av, ...sc]
            .sort((a, b) => langRank(a.language) - langRank(b.language) || srcRank(a.title) - srcRank(b.title))
            .slice(0, 20);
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
            // 下载需要会话 Cookie：先开下载页拿 PHPSESSID，再带 Cookie+Referer 给 app 下 zip（Yingxia 支持 ZIP 字幕）
            const dlPage = `https://www.avsubtitles.com/download_page.php?subid=${subid}&revid=${revid}`;
            const session = await $http.get(dlPage, { headers: { 'User-Agent': UA } });
            const setCookie = session.headers['set-cookie'] || session.headers['Set-Cookie'] || '';
            const cookie = (String(setCookie).match(/PHPSESSID=[^;]+/) || [''])[0];
            return {
                url: `https://www.avsubtitles.com/download_sub.php?subid=${subid}&revid=${revid}`,
                name: `avsubtitles-${subid}.zip`,
                headers: { 'User-Agent': UA, Referer: dlPage, ...(cookie ? { Cookie: cookie } : {}) },
            };
        }
        throw new SubtitleError('failed', '未知字幕来源');
    },
};

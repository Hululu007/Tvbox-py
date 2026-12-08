// Yingxia 双语字幕翻译 for Quantumult X
// 拦截 Yingxia 拉取的外挂字幕文件（SRT / WebVTT / ASS / SSA），
// 把每条字幕机翻成简体中文，拼成「原文 + 中文」双语后返回。
// 翻译走微软 Edge 免费接口（免 key，支持批量），失败时原样返回不影响播放。
// 注意：视频内嵌字幕（MKV 内置轨）不走网络，QX 拦不到；没有字幕轨的视频也翻不了（QX 不能做语音识别）。

const TARGET = "zh-Hans";
const BATCH = 40; // 每批翻译的条数

(async () => {
  try {
    const url = ($request && $request.url) || "";
    let body = ($response && $response.body) || "";
    if (!body || body.length < 10) return $done({});

    const format = detectFormat(url, body);
    if (!format) return $done({});

    const cues = parseCues(format, body);
    if (!cues.length) return $done({});

    // 已经是中文字幕就别翻了
    const sample = cues.slice(0, 20).map((c) => c.text).join("");
    const han = (sample.match(/[\u4e00-\u9fff]/g) || []).length;
    if (han > sample.length * 0.3) return $done({});

    const texts = cues.map((c) => c.text.replace(/\s+/g, " ").trim());
    const translated = await translateAll(texts);
    if (!translated) return $done({});

    body = rebuild(format, body, cues, translated);
    $done({ body });
  } catch (e) {
    $done({});
  }
})();

function detectFormat(url, body) {
  const head = body.slice(0, 2000);
  if (/^\s*WEBVTT/.test(head)) return "vtt";
  if (/\[Events\]/i.test(head) && /Dialogue:/i.test(body)) return "ass";
  if (/\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}\s*-->/.test(head)) return "srt";
  if (/\.vtt($|\?)/i.test(url)) return "vtt";
  if (/\.ass($|\?)/i.test(url) || /\.ssa($|\?)/i.test(url)) return "ass";
  if (/\.srt($|\?)/i.test(url)) return "srt";
  return null;
}

// 返回 [{text, start, end}]，start/end 是原文中字幕文本的位置
function parseCues(format, body) {
  const cues = [];
  if (format === "ass") {
    const lines = body.split("\n");
    let offset = 0;
    for (const line of lines) {
      const m = line.match(/^Dialogue:[^,]*,[^,]*,[^,]*,[^,]*,[^,]*,[^,]*,[^,]*,[^,]*,[^,]*,(.*)$/);
      if (m) {
        const raw = m[1];
        const text = raw.replace(/\{[^}]*\}/g, "").replace(/\\N/g, " ").trim();
        if (text) cues.push({ text, start: offset + line.length - raw.length, end: offset + line.length, ass: true });
      }
      offset += line.length + 1;
    }
    return cues;
  }
  // SRT / VTT：时间轴行之后、空行之前的行是字幕文本
  const lines = body.split("\n");
  let offset = 0;
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (/-->/.test(line)) {
      let j = i + 1;
      let start = offset + line.length + 1;
      const textLines = [];
      let end = start;
      while (j < lines.length && lines[j].trim() !== "") {
        textLines.push(lines[j]);
        end += lines[j].length + 1;
        j++;
      }
      const raw = textLines.join("\n");
      const text = raw.replace(/<[^>]+>/g, "").trim();
      if (text) cues.push({ text, start, end: end - 1, raw });
      // 跳到空行
      for (let k = i; k < j; k++) offset += lines[k].length + 1;
      i = j;
      continue;
    }
    offset += line.length + 1;
    i++;
  }
  return cues;
}

function rebuild(format, body, cues, translated) {
  // 从后往前替换，避免位置偏移
  let out = body;
  for (let i = cues.length - 1; i >= 0; i--) {
    const cue = cues[i];
    const zh = (translated[i] || "").trim();
    if (!zh || zh === cue.text) continue;
    if (cue.ass) {
      const original = out.slice(cue.start, cue.end);
      out = out.slice(0, cue.end) + "\\N" + zh + out.slice(cue.end);
    } else {
      out = out.slice(0, cue.end) + "\n" + zh + out.slice(cue.end);
    }
  }
  return out;
}

async function translateAll(texts) {
  const cache = loadCache();
  const result = new Array(texts.length);
  const pending = [];
  texts.forEach((t, i) => {
    if (!t) result[i] = "";
    else if (cache[t]) result[i] = cache[t];
    else pending.push(i);
  });
  for (let s = 0; s < pending.length; s += BATCH) {
    const idx = pending.slice(s, s + BATCH);
    const batch = idx.map((i) => texts[i]);
    const out = await translateBatch(batch);
    if (!out) return null;
    idx.forEach((i, k) => {
      result[i] = out[k] || "";
      if (out[k]) cache[texts[i]] = out[k];
    });
  }
  saveCache(cache);
  return result;
}

async function translateBatch(batch) {
  // 微软 Edge 翻译（免 key）
  try {
    const resp = await $task.fetch({
      url: "https://edge.microsoft.com/translate/translatetext?from=&to=" + TARGET,
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(batch),
    });
    const data = JSON.parse(resp.body);
    if (Array.isArray(data) && data.length === batch.length) {
      return data.map((d) => (d.translations && d.translations[0] && d.translations[0].text) || "");
    }
  } catch (e) {}
  // Google 兜底（逐条拼分隔符）
  try {
    const joined = batch.join("\n@@@\n");
    const resp = await $task.fetch({
      url:
        "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=zh-CN&dt=t&q=" +
        encodeURIComponent(joined),
    });
    const data = JSON.parse(resp.body);
    const text = (data[0] || []).map((seg) => seg[0]).join("");
    const parts = text.split(/\s*@@@\s*/);
    if (parts.length === batch.length) return parts;
  } catch (e) {}
  return null;
}

function loadCache() {
  try {
    return JSON.parse($persistentStore.read("yingxia_dualsub_cache") || "{}");
  } catch (e) {
    return {};
  }
}

function saveCache(cache) {
  try {
    const keys = Object.keys(cache);
    if (keys.length > 3000) {
      const trimmed = {};
      keys.slice(-2000).forEach((k) => (trimmed[k] = cache[k]));
      cache = trimmed;
    }
    $persistentStore.write(JSON.stringify(cache), "yingxia_dualsub_cache");
  } catch (e) {}
}

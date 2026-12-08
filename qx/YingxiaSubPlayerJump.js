// Yingxia 跳 SubPlayer for Quantumult X
// Yingxia 播放视频时，QX 拦截到视频链接（m3u8 / mp4 / mkv 等），
// 弹出通知，点通知即用 SubPlayer 打开该链接（同声翻译字幕）。
// QX 脚本没有自动跳转 App 的能力，只能靠通知点击，这是系统限制。
// 同一链接 10 分钟内只提醒一次，避免 HLS 分片刷屏。

const url = ($request && $request.url) || "";

try {
  if (url && isVideo(url) && !seenRecently(url)) {
    const jump = "subplayer://x-callback-url/play?url=" + encodeURIComponent(url);
    $notify("在 SubPlayer 里播放", hostOf(url), "点此跳转，同声翻译字幕", { "open-url": jump });
  }
} catch (e) {}

$done({});

function isVideo(u) {
  const path = u.split("?")[0].toLowerCase();
  if (/\.(ts|m4s|aac|mp3|jpg|jpeg|png|webp|gif|srt|vtt|ass|ssa|key)$/.test(path)) return false;
  return /\.(m3u8|mp4|mkv|mov|avi|flv|webm)$/.test(path);
}

function hostOf(u) {
  const m = u.match(/^https?:\/\/([^\/]+)/i);
  return m ? m[1] : "";
}

function seenRecently(u) {
  try {
    const key = "subplayer_jump_seen";
    const now = Date.now();
    let seen = {};
    try {
      seen = JSON.parse($persistentStore.read(key) || "{}");
    } catch (e) {}
    // 清掉 10 分钟前的记录
    for (const k of Object.keys(seen)) {
      if (now - seen[k] > 10 * 60 * 1000) delete seen[k];
    }
    if (seen[u]) return true;
    seen[u] = now;
    $persistentStore.write(JSON.stringify(seen), key);
    return false;
  } catch (e) {
    return false;
  }
}

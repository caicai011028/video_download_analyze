const state = {
  config: null,
  vip: localStorage.getItem('whalesave_vip') === '1',
  mode: 'single',
  probe: null,
  selectedFormat: null,
  defaultFormat: null,
  cookieContent: '',
  tasks: new Map(),
  pollTimer: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '未知大小';
  const units = ['B', 'KB', 'MB', 'GB'];
  const index = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** index).toFixed(index ? 1 : 0)} ${units[index]}`;
}

function formatDuration(seconds) {
  if (!seconds || seconds < 0) return '--:--';
  const total = Math.round(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = total % 60;
  return hours
    ? `${hours}:${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}`
    : `${minutes}:${String(rest).padStart(2, '0')}`;
}

const QUALITY_PROFILES = {
  bilibili: {
    name: 'B站', defaultHeight: 1080,
    labels: { 2160: '4K', 1080: '1080P', 720: '720P', 480: '480P', 360: '360P' },
  },
  douyin: {
    name: '抖音', defaultHeight: 1080,
    labels: { 2160: '4K', 1080: '1080P', 720: '720P', 480: '480P', 360: '流畅' },
  },
  kuaishou: {
    name: '快手', defaultHeight: 1080,
    labels: { 2160: '4K', 1080: '1080P', 720: '720P', 480: '高清', 360: '流畅' },
  },
  tencent: {
    name: '腾讯视频', defaultHeight: 1080,
    labels: { 2160: '4K', 1080: '蓝光 1080P', 720: '超清 720P', 480: '高清 480P', 360: '标清' },
  },
  iqiyi: {
    name: '爱奇艺', defaultHeight: 1080,
    labels: { 2160: '4K', 1080: '蓝光 1080P', 720: '超清 720P', 480: '高清 480P', 360: '标清' },
  },
  youku: {
    name: '优酷', defaultHeight: 1080,
    labels: { 2160: '4K', 1080: '蓝光 1080P', 720: '超清 720P', 480: '高清 480P', 360: '标清' },
  },
  youtube: {
    name: 'YouTube', defaultHeight: 720,
    labels: { 2160: '4K', 1080: '1080p HD', 720: '720p HD', 480: '480p', 360: '360p' },
  },
  generic: {
    name: '通用', defaultHeight: 1080,
    labels: { 2160: '4K', 1080: '1080P', 720: '720P', 480: '480P', 360: '流畅' },
  },
};

function detectPlatform(url) {
  let host = '';
  try { host = new URL(url).hostname.toLowerCase(); } catch { return 'generic'; }
  if (/bilibili\.com|b23\.tv/.test(host)) return 'bilibili';
  if (/douyin\.com|iesdouyin\.com|snssdk\.com/.test(host)) return 'douyin';
  if (/kuaishou\.com|chenzhongtech\.com/.test(host)) return 'kuaishou';
  if (/v\.qq\.com|qq\.com/.test(host)) return 'tencent';
  if (/iqiyi\.com|qiyi\.com/.test(host)) return 'iqiyi';
  if (/youku\.com/.test(host)) return 'youku';
  if (/youtube\.com|youtu\.be/.test(host)) return 'youtube';
  return 'generic';
}

function qualityLabel(format, platform) {
  if (!format.height) {
    if (format.acodec === 'none' && format.vcodec !== 'none') return '仅视频';
    if (format.vcodec === 'none' && format.acodec !== 'none') return '仅音频';
    return '最佳格式';
  }
  const labels = QUALITY_PROFILES[platform].labels;
  if (format.height >= 2160) return labels[2160];
  if (format.height >= 1080) return labels[1080];
  if (format.height >= 720) return labels[720];
  if (format.height >= 480) return labels[480];
  return labels[360];
}

function selectPlatformDefaultFormat(formats, platform) {
  if (!formats.length) return null;
  const target = QUALITY_PROFILES[platform].defaultHeight;
  const withAudio = formats.filter((item) => item.height && item.acodec !== 'none');
  const candidates = withAudio.length ? withAudio : formats.filter((item) => item.height);
  if (!candidates.length) return formats[0];
  return [...candidates].sort((a, b) => {
    const gap = Math.abs(a.height - target) - Math.abs(b.height - target);
    if (gap) return gap;
    if ((a.acodec !== 'none') !== (b.acodec !== 'none')) return a.acodec !== 'none' ? -1 : 1;
    return b.height - a.height;
  })[0];
}

let toastTimer = null;
function toast(message, isError = false) {
  const element = $('#toast');
  element.textContent = message;
  element.classList.toggle('is-error', isError);
  element.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { element.hidden = true; }, 3600);
}

function friendlyError(message) {
  const text = String(message || '');
  if (/Cookie|cookie|暂不可用|YTDLP_COOKIES_FILE|粘贴/.test(text)) {
    return '该视频暂不可用，请粘贴你的 Cookie 后重试';
  }
  return text || '请求失败，请稍后重试';
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: 'same-origin',
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(friendlyError(data.detail || `请求失败（${response.status}）`));
  return data;
}

async function withLoading(button, task) {
  const original = button.innerHTML;
  button.disabled = true;
  button.textContent = '处理中…';
  try {
    return await task();
  } finally {
    button.disabled = false;
    button.innerHTML = original;
  }
}

function showModal(id) {
  document.getElementById(id).hidden = false;
}
function hideModal(id) {
  document.getElementById(id).hidden = true;
}

function updateVipUI() {
  $('#vipNavBtn').textContent = state.vip ? 'Pro 已解锁' : '升级会员';
  $('#freeBtn').textContent = state.vip ? '已解锁 Pro' : '当前方案';
  $('#vipBtn').textContent = state.vip ? 'Pro 权益已激活' : '立即解锁 Pro';
}

function updateAuthUI(status) {
  const button = $('#authBtn');
  if (!status.password_required) {
    button.textContent = '本地模式';
    return;
  }
  button.textContent = status.authenticated ? '退出登录' : '登录';
}

async function checkAuth() {
  try {
    const status = await api('/api/auth/status');
    updateAuthUI(status);
    if (status.password_required && !status.authenticated) showModal('loginModal');
  } catch (error) {
    toast(error.message, true);
  }
}

async function loadConfig() {
  try {
    state.config = await api('/api/config');
    if (state.config.vip_demo_code) {
      $('#demoCode').textContent = state.config.vip_demo_code;
    }
    if (state.config.compliance_notice) {
      const notice = $('#complianceNotice');
      const icon = notice.querySelector('svg');
      notice.textContent = state.config.compliance_notice;
      if (icon) notice.prepend(icon);
      $('#footerNotice').textContent = `© 2026 WhaleSave · ${state.config.compliance_notice}`;
    }
    $$('.mode-switch__btn')[1].title = state.config.vip_demo_enabled
      ? 'Pro 演示功能' : '暂未开放';
  } catch (error) {
    toast(error.message, true);
  }
}

function requireVip(feature) {
  if (state.vip) return true;
  $('#vipFeatureHint').textContent = `${feature}是 Pro 权益，输入下方演示激活码即可体验`;
  showModal('vipModal');
  return false;
}

function renderProbe(result, url) {
  const platform = detectPlatform(url || '');
  const profile = QUALITY_PROFILES[platform];
  $('#previewTitle').textContent = result.title || '未命名视频';
  $('#previewMeta').textContent = [result.uploader, result.id ? `ID ${result.id}` : '']
    .filter(Boolean).join(' · ') || '来源信息暂不可用';
  $('#previewDuration').textContent = formatDuration(result.duration);
  if (result.thumbnail) {
    $('#previewCover').src = `/api/cover?url=${encodeURIComponent(result.thumbnail)}`;
    $('#previewCover').style.display = '';
  } else {
    $('#previewCover').style.display = 'none';
  }

  const subtitleRow = $('#previewSubtitles');
  subtitleRow.innerHTML = '';
  [...(result.subtitles || []), ...(result.automatic_captions || [])]
    .filter((lang, index, all) => all.indexOf(lang) === index)
    .slice(0, 8)
    .forEach((lang) => {
      const chip = document.createElement('span');
      chip.textContent = `字幕 ${lang}`;
      subtitleRow.appendChild(chip);
    });
  const subtitleSelect = $('#subtitleLang');
  subtitleSelect.innerHTML = '';
  const languages = result.subtitles || result.automatic_captions || [];
  if (!languages.length) {
    subtitleSelect.innerHTML = '<option value="">暂无可用字幕</option>';
  } else {
    languages.forEach((lang) => {
      const option = document.createElement('option');
      option.value = lang;
      option.textContent = lang;
      subtitleSelect.appendChild(option);
    });
  }

  const formats = result.formats || [];
  const platformDefault = selectPlatformDefaultFormat(formats, platform);
  state.selectedFormat = platformDefault ? platformDefault.format_id : null;
  state.defaultFormat = state.selectedFormat;
  $('#formatHint').textContent = platformDefault
    ? `${profile.name}播放器默认：${qualityLabel(platformDefault, platform)}`
    : '暂无可用清晰度';

  const list = $('#formatList');
  list.innerHTML = '';
  if (!formats.length) {
    list.innerHTML = '<p class="empty-hint">该视频未返回可选格式，可直接尝试下载。</p>';
  }
  formats.forEach((format) => {
    const row = document.createElement('div');
    row.className = `format-row${format.format_id === state.selectedFormat ? ' is-selected' : ''}`;
    row.dataset.format = format.format_id;
    const label = qualityLabel(format, platform);
    const badge = format.format_id === state.defaultFormat
      ? '<span class="recommend">默认</span>'
      : format.height >= 2160 ? `<span class="recommend">${profile.labels[2160]}</span>` : '';
    const size = format.filesize || format.filesize_approx;
    row.innerHTML = `
      <span class="format-row__radio"></span>
      <span class="format-row__main"><b>${escapeHtml(label)} · ${escapeHtml(format.ext || 'mp4').toUpperCase()}</b>
      <small>${escapeHtml(format.vcodec || '-')} / ${escapeHtml(format.acodec || '-')}</small></span>
      ${badge}
      <span class="format-row__size">${formatBytes(size)}</span>`;
    row.addEventListener('click', () => {
      state.selectedFormat = format.format_id;
      $$('.format-row').forEach((item) => item.classList.toggle('is-selected', item === row));
    });
    list.appendChild(row);
  });
  $('#startDownloadBtn').disabled = false;
}

async function submitDownload(urls) {
  try {
    const created = await api('/api/download', {
      method: 'POST',
      body: JSON.stringify({
        urls,
        format_id: state.selectedFormat,
        playlist_limit: 20,
        with_subtitles: $('#subtitleCheck').checked,
        auto_subtitles: false,
        subtitle_langs: [],
        cookie_content: state.cookieContent || null,
      }),
    });
    state.tasks.set(created.task_id, null);
    $('#queueCard').hidden = false;
    $('#workbench').hidden = false;
    renderTasks();
    startPolling();
    toast('任务已创建，正在排队下载');
  } catch (error) {
    toast(error.message, true);
  }
}

function renderTasks() {
  const list = $('#taskList');
  list.innerHTML = '';
  const statusMap = {
    queued: '排队中', running: '下载中', done: '已完成', failed: '失败', canceled: '已取消',
  };
  state.tasks.forEach((view, id) => {
    const status = view ? view.status : 'queued';
    const progress = view ? view.progress : 0;
    const itemCount = view && view.items ? view.items.length : 1;
    const statusClass = status === 'done' ? 'is-done' : status === 'failed' ? 'is-failed' : '';
    const canCancel = status === 'queued' || status === 'running';
    const detail = view && view.items
      ? view.items.map((item) => {
        const reason = item.status === 'failed' && item.error
          ? `<div class="task-item__reason">${escapeHtml(friendlyError(item.error))}</div>` : '';
        return `<div class="task-item__status">${escapeHtml(item.title || item.url)} · ${escapeHtml(statusMap[item.status] || item.status)}</div>${reason}`;
      }).join('')
      : '';
    const element = document.createElement('div');
    element.className = 'task-item';
    element.innerHTML = `
      <div class="task-item__top">
        <b>任务 ${escapeHtml(id.slice(0, 8))} · ${itemCount} 个视频</b>
        <span class="task-item__status ${statusClass}">${escapeHtml(statusMap[status] || status)}</span>
        ${view && view.download_url ? `<a class="task-item__file" href="${escapeHtml(view.download_url)}">下载文件</a>` : ''}
        ${canCancel ? `<button class="btn btn--text btn--small" data-cancel="${escapeHtml(id)}" type="button">取消</button>` : ''}
      </div>
      <div class="progress"><div class="progress__bar" style="width:${Number(progress) || 0}%"></div></div>
      ${detail}`;
    list.appendChild(element);
  });
  $('#queueCount').textContent = `(${state.tasks.size})`;
}

function startPolling() {
  if (state.pollTimer) return;
  state.pollTimer = setInterval(pollTasks, 800);
  pollTasks();
}

async function pollTasks() {
  let active = false;
  for (const id of Array.from(state.tasks.keys())) {
    try {
      const view = await api(`/api/tasks/${id}`);
      state.tasks.set(id, view);
      if (view.status === 'queued' || view.status === 'running') active = true;
    } catch (error) {
      if (error.message.includes('不存在')) state.tasks.delete(id);
    }
  }
  renderTasks();
  if (!active) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

function bindEvents() {
  const cookieInput = $('#cookieContent');
  const cookieStatus = $('#cookieStatus');
  const updateCookieStatus = () => {
    const ready = Boolean(state.cookieContent.trim());
    cookieStatus.textContent = ready ? '已粘贴 Cookie' : '未粘贴';
    cookieStatus.classList.toggle('is-ready', ready);
  };
  cookieInput.addEventListener('input', () => {
    state.cookieContent = cookieInput.value;
    updateCookieStatus();
  });
  $('#cookieClearBtn').addEventListener('click', () => {
    cookieInput.value = '';
    state.cookieContent = '';
    updateCookieStatus();
    toast('已清除 Cookie');
  });
  $('#cookieGuideBtn').addEventListener('click', () => showModal('cookieGuideModal'));

  $$('.mode-switch__btn').forEach((button) => {
    button.addEventListener('click', () => {
      state.mode = button.dataset.mode;
      $$('.mode-switch__btn').forEach((item) => item.classList.toggle('is-active', item === button));
      $('#singleRow').hidden = state.mode !== 'single';
      $('#batchRow').hidden = state.mode !== 'batch';
    });
  });

  $('#probeBtn').addEventListener('click', () => withLoading($('#probeBtn'), async () => {
    const url = $('#urlInput').value.trim();
    if (!url) return toast('请先粘贴视频链接', true);
    try {
      const result = await api('/api/probe', {
        method: 'POST',
        body: JSON.stringify({ url, cookie_content: state.cookieContent || null }),
      });
      state.probe = result;
      renderProbe(result, url);
      $('#workbench').hidden = false;
      $('#workbench').scrollIntoView({ behavior: 'smooth', block: 'start' });
      toast('解析完成，已选中平台默认清晰度');
    } catch (error) {
      toast(error.message, true);
    }
  }));

  $('#batchBtn').addEventListener('click', () => {
    if (!requireVip('批量下载')) return;
    const urls = $('#batchInput').value.split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
    if (!urls.length) return toast('请至少输入一个链接', true);
    const limit = state.config ? state.config.max_batch_urls : 20;
    if (urls.length > limit) return toast(`单次最多 ${limit} 个链接`, true);
    submitDownload(urls);
  });

  $('#startDownloadBtn').addEventListener('click', () => {
    if (!state.probe) return toast('请先解析视频', true);
    const url = $('#urlInput').value.trim();
    if (!url) return toast('请先粘贴视频链接', true);
    submitDownload([url]);
  });

  $('#taskList').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-cancel]');
    if (!button) return;
    try {
      await api(`/api/tasks/${button.dataset.cancel}/cancel`, { method: 'POST' });
      toast('已取消任务');
      await pollTasks();
    } catch (error) {
      toast(error.message, true);
    }
  });

  $('#clearQueueBtn').addEventListener('click', () => {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = null;
    state.tasks.clear();
    renderTasks();
    $('#queueCard').hidden = true;
  });

  $('#authBtn').addEventListener('click', async () => {
    if (!state.config || !state.config.password_required) {
      return toast('当前为本地模式，未开启访问密码');
    }
    const status = await api('/api/auth/status');
    if (status.authenticated) {
      await api('/api/auth/logout', { method: 'POST' });
      updateAuthUI({ password_required: true, authenticated: false });
      toast('已退出登录');
    } else {
      showModal('loginModal');
    }
  });

  $('#loginSubmit').addEventListener('click', () => withLoading($('#loginSubmit'), async () => {
    $('#loginError').textContent = '';
    try {
      await api('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ password: $('#passwordInput').value }),
      });
      updateAuthUI({ password_required: true, authenticated: true });
      hideModal('loginModal');
      toast('验证成功，欢迎回来');
    } catch (error) {
      $('#loginError').textContent = error.message;
    }
  }));

  ['vipNavBtn', 'vipBtn'].forEach((id) => {
    $('#' + id).addEventListener('click', () => {
      if (state.vip) return toast('Pro 权益已激活');
      $('#vipFeatureHint').textContent = '输入下方演示激活码即可体验全部 Pro 权益';
      showModal('vipModal');
    });
  });

  $('#vipSubmit').addEventListener('click', () => withLoading($('#vipSubmit'), async () => {
    $('#vipError').textContent = '';
    const expected = state.config && state.config.vip_demo_code ? state.config.vip_demo_code : 'WHALE-PRO-2026';
    if ($('#vipCodeInput').value.trim().toUpperCase() !== expected.toUpperCase()) {
      $('#vipError').textContent = '激活码不正确，请查看弹窗中的演示激活码';
      return;
    }
    state.vip = true;
    localStorage.setItem('whalesave_vip', '1');
    updateVipUI();
    hideModal('vipModal');
    toast('Pro 体验已解锁');
  }));

  $$('[data-close]').forEach((button) => {
    button.addEventListener('click', () => hideModal(button.dataset.close));
  });
  $$('.modal').forEach((modal) => {
    modal.addEventListener('click', (event) => {
      if (event.target === modal) hideModal(modal.id);
    });
  });

  $('#subtitleBtn').addEventListener('click', () => withLoading($('#subtitleBtn'), async () => {
    const url = $('#urlInput').value.trim();
    if (!url) {
      $('#subtitleOut').textContent = '请先解析一个视频，或粘贴视频链接。';
      return;
    }
    try {
      const result = await api('/api/subtitles', {
        method: 'POST',
        body: JSON.stringify({ url, langs: ['zh', 'zh-Hans', 'zh-CN', 'en'], auto: true, max_lines: 80 }),
      });
      const tracks = result.tracks || [];
      if (!tracks.length) {
        $('#subtitleOut').textContent = result.notice || '未找到可用字幕。';
        return;
      }
      const select = $('#subtitleLang');
      select.innerHTML = '';
      tracks.forEach((track) => {
        const option = document.createElement('option');
        option.value = track.language;
        option.textContent = `${track.language}${track.auto_generated ? '（自动）' : ''}`;
        select.appendChild(option);
      });
      $('#subtitleOut').textContent = tracks.map((track) => {
        const label = `${track.language}${track.auto_generated ? '（自动字幕）' : ''}`;
        return `${label}\n${track.lines.slice(0, 5).join('\n')}`;
      }).join('\n\n');
    } catch (error) {
      $('#subtitleOut').textContent = error.message;
    }
  }));

  $('#summaryBtn').addEventListener('click', () => withLoading($('#summaryBtn'), async () => {
    if (!requireVip('AI 视频总结')) return;
    const text = $('#summaryText').value.trim();
    if (!text) return toast('请输入视频链接或字幕文本', true);
    try {
      const isUrl = /^https?:\/\//i.test(text);
      const result = await api('/api/summary', {
        method: 'POST', body: JSON.stringify(isUrl ? { url: text } : { text }),
      });
      $('#summaryOut').textContent = [result.summary, result.notice].filter(Boolean).join('\n\n') || '暂无摘要';
    } catch (error) {
      $('#summaryOut').textContent = error.message;
    }
  }));

  $('#translateBtn').addEventListener('click', () => withLoading($('#translateBtn'), async () => {
    if (!requireVip('字幕翻译')) return;
    const text = $('#translateText').value.trim();
    if (!text) return toast('请输入需要翻译的字幕', true);
    try {
      const result = await api('/api/translate', {
        method: 'POST',
        body: JSON.stringify({ text, target_lang: $('#targetLang').value }),
      });
      $('#translateOut').textContent = [result.translated, result.notice].filter(Boolean).join('\n\n') || '暂无译文';
    } catch (error) {
      $('#translateOut').textContent = error.message;
    }
  }));

  $$('.mobile-bar [data-scroll]').forEach((button) => {
    button.addEventListener('click', () => {
      document.querySelector(button.dataset.scroll).scrollIntoView({ behavior: 'smooth' });
    });
  });
}

document.addEventListener('DOMContentLoaded', async () => {
  bindEvents();
  updateVipUI();
  await loadConfig();
  await checkAuth();
});

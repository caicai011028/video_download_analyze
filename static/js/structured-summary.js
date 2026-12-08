/* B 站结构化总结插件：独立增强旧“视频总结”卡片，不修改 app.js。 */
(() => {
  'use strict';

  const CARD_TITLE = '视频总结';
  const BILIBILI_RE = /(?:^|\/\/)(?:www\.|m\.)?bilibili\.com\/|b23\.tv\//i;

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[char]);
  }

  function formatDuration(seconds) {
    const total = Math.max(0, Math.floor(Number(seconds) || 0));
    const minutes = Math.floor(total / 60);
    const rest = total % 60;
    return `${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}`;
  }

  function toast(message, isError = false) {
    if (typeof window.toast === 'function') {
      window.toast(message, isError);
      return;
    }
    const node = document.createElement('div');
    node.textContent = message;
    node.style.cssText = `position:fixed;right:20px;bottom:20px;z-index:9999;padding:12px 16px;border-radius:12px;background:${isError ? '#dc2626' : '#0f172a'};color:white;font:14px/1.5 sans-serif;box-shadow:0 12px 36px rgba(15,23,42,.25)`;
    document.body.appendChild(node);
    setTimeout(() => node.remove(), 3200);
  }

  async function api(path, options = {}) {
    const response = await fetch(path, {
      credentials: 'same-origin',
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
    });
    let data = null;
    try {
      data = await response.json();
    } catch (_) {
      data = null;
    }
    if (!response.ok) {
      const detail = data?.detail || data?.message || `请求失败（${response.status}）`;
      throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
    }
    return data;
  }

  function findTargetCard() {
    return Array.from(document.querySelectorAll('.tool-card')).find(
      (card) => card.querySelector('h3')?.textContent.trim() === CARD_TITLE
    );
  }

  function upgradeCard(card) {
    card.classList.add('ss-card');
    card.innerHTML = `
      <span class="tool-card__icon"><svg><use href="#i-spark"/></svg></span>
      <h3>B站视频总结</h3>
      <p>匿名读取创作者上传字幕，生成概述、要点与章节导航。</p>
      <textarea id="ss-url" rows="2" placeholder="粘贴 bilibili.com 或 b23.tv 视频链接…"></textarea>
      <select id="ss-task"><option value="">或选择已下载任务字幕（可选）</option></select>
      <button class="btn btn--outline btn--block" id="ss-submit" type="button">生成结构化总结</button>
      <div class="ss-progress" id="ss-progress" hidden>
        <div class="ss-progress__label" id="ss-progress-text">正在准备总结…</div>
        <div class="ss-progress__track"><div class="ss-progress__bar" id="ss-progress-bar"></div></div>
      </div>
      <div class="tool-output ss-output" id="ss-out">结构化总结会显示在这里。</div>
    `;
  }

  function setProgress(visible, progress = 0, message = '') {
    const box = document.getElementById('ss-progress');
    if (!box) return;
    box.hidden = !visible;
    const bar = document.getElementById('ss-progress-bar');
    if (bar) bar.style.width = `${Math.max(0, Math.min(100, Number(progress) || 0))}%`;
    const text = document.getElementById('ss-progress-text');
    if (text) text.textContent = message || '正在处理…';
  }

  function timestampButton(item, videoUrl) {
    const seconds = Number(item.seconds);
    const label = item.timestamp || (Number.isFinite(seconds) ? formatDuration(seconds) : '时间戳');
    if (!videoUrl || !Number.isFinite(seconds)) {
      return `<span class="ss-time">${escapeHtml(label)}</span>`;
    }
    return `<button class="ss-time" type="button" data-seconds="${Math.max(0, Math.floor(seconds))}">${escapeHtml(label)}</button>`;
  }

  function renderResult(result, videoUrl) {
    const output = document.getElementById('ss-out');
    if (!output) return;
    if (!result) {
      output.textContent = '暂无总结结果';
      return;
    }
    output.dataset.videoUrl = videoUrl || '';
    const notice = result.notice
      ? `<div class="ss-notice">${escapeHtml(result.notice)}</div>` : '';
    const highlights = (result.highlights || []).map((item) => `
      <li>${timestampButton(item, videoUrl)}<span>${escapeHtml(item.text)}</span></li>
    `).join('') || '<li class="ss-empty">暂无核心要点</li>';
    const chapters = (result.chapters || []).map((item) => `
      <li>${timestampButton(item, videoUrl)}<span>${escapeHtml(item.title)}</span></li>
    `).join('') || '<li class="ss-empty">暂无章节信息</li>';
    output.innerHTML = `
      ${notice}
      <section class="ss-section">
        <div class="ss-title">总体概述</div>
        <p class="ss-text">${escapeHtml(result.summary || '暂无概述')}</p>
      </section>
      <section class="ss-section">
        <div class="ss-title">核心要点</div>
        <ul class="ss-list">${highlights}</ul>
      </section>
      <section class="ss-section">
        <div class="ss-title">章节导航</div>
        <ul class="ss-list">${chapters}</ul>
      </section>
    `;
  }

  async function loadTaskOptions(select) {
    try {
      const views = await api('/api/tasks');
      const entries = Array.isArray(views) ? views : Object.entries(views || {}).map(([id, view]) => ({ id, ...view }));
      entries.filter((view) => view.status === 'done').forEach((view) => {
        const option = document.createElement('option');
        option.value = view.id;
        const title = view.items?.[0]?.title || view.items?.[0]?.url || view.id.slice(0, 8);
        option.textContent = `已下载：${title}`.slice(0, 60);
        select.appendChild(option);
      });
    } catch (_) {
      // 未登录或旧接口不可用时，仅保留在线链接输入。
    }
  }

  let pollTimer = null;
  let polling = false;

  function pollTask(taskId) {
    if (pollTimer) clearInterval(pollTimer);
    setProgress(true, 0, '总结任务已创建');
    pollTimer = setInterval(async () => {
      if (polling) return;
      polling = true;
      try {
        const view = await api(`/api/summary/tasks/${taskId}`);
        setProgress(true, view.progress, view.message);
        if (view.status === 'done') {
          clearInterval(pollTimer);
          pollTimer = null;
          setProgress(false);
          renderResult(view.result, view.video_url);
        } else if (view.status === 'failed' || view.status === 'canceled') {
          clearInterval(pollTimer);
          pollTimer = null;
          setProgress(false);
          document.getElementById('ss-out').textContent = view.message || '总结任务未成功';
        }
      } catch (error) {
        clearInterval(pollTimer);
        pollTimer = null;
        setProgress(false);
        document.getElementById('ss-out').textContent = error.message;
      } finally {
        polling = false;
      }
    }, 1000);
  }

  async function submit() {
    if (typeof window.requireVip === 'function' && !window.requireVip('B站视频总结')) return;
    const url = document.getElementById('ss-url')?.value.trim() || '';
    const downloadTaskId = document.getElementById('ss-task')?.value || '';
    if (!url && !downloadTaskId) {
      toast('请输入 B 站链接，或选择已下载任务', true);
      return;
    }
    if (url && !BILIBILI_RE.test(url)) {
      toast('当前仅支持 B 站视频链接', true);
      return;
    }
    const button = document.getElementById('ss-submit');
    if (button) button.disabled = true;
    try {
      const payload = downloadTaskId ? { download_task_id: downloadTaskId } : { url };
      const response = await api('/api/summary/structured', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (response.mode === 'async') {
        pollTask(response.task_id);
        toast('长视频总结已开始，结果会显示在当前卡片');
      } else {
        setProgress(false);
        renderResult(response.result, response.video_url);
      }
    } catch (error) {
      setProgress(false);
      const output = document.getElementById('ss-out');
      if (output) output.textContent = error.message;
    } finally {
      if (button) button.disabled = false;
    }
  }

  function bind(card) {
    document.getElementById('ss-submit')?.addEventListener('click', submit);
    document.getElementById('ss-out')?.addEventListener('click', (event) => {
      const button = event.target.closest('.ss-time[data-seconds]');
      if (!button) return;
      const videoUrl = document.getElementById('ss-out')?.dataset.videoUrl;
      if (!videoUrl) {
        toast('当前结果没有可打开的源视频', true);
        return;
      }
      const separator = videoUrl.includes('?') ? '&' : '?';
      window.open(`${videoUrl}${separator}t=${button.dataset.seconds}`, '_blank', 'noopener');
    });
    const select = document.getElementById('ss-task');
    if (select) loadTaskOptions(select);
    void card;
  }

  function init() {
    const card = findTargetCard();
    if (!card || card.classList.contains('ss-card')) return;
    upgradeCard(card);
    bind(card);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

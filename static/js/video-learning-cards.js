/* 视频学习工具四卡片插件：独立于 app.js，复用 /api/learning/* 接口。 */
(() => {
  'use strict';

  const BILIBILI_RE = /(?:^|\/\/)(?:www\.|m\.)?bilibili\.com\/|b23\.tv\//i;
  const SOURCE_LABELS = {
    bilibili_direct: 'B站创作者字幕',
    bilibili_ai: 'B站 AI 字幕',
    yt_dlp: '公开手动字幕',
    local_task: '本地字幕',
    unknown: '未知来源',
  };
  const PRESET_QUESTIONS = [
    '这个视频主要讲了什么？',
    '有哪些关键结论？',
    '请按时间线梳理内容。',
  ];

  let lastAnalysis = null;
  const qaState = { contextId: '', history: [], records: [], videoUrl: '', busy: false };
  const messageTextByNode = new WeakMap();
  const lineByRow = new WeakMap();

  const cards = {
    summary: document.querySelector('[data-card="summary"]'),
    transcript: document.querySelector('[data-card="transcript"]'),
    mindmap: document.querySelector('[data-card="mindmap"]'),
    qa: document.querySelector('[data-card="qa"]'),
  };

  function esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[c]);
  }

  function fmtTime(seconds) {
    const total = Math.max(0, Math.floor(Number(seconds) || 0));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const pad = (n) => String(n).padStart(2, '0');
    return h ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
  }

  function srtTime(seconds) {
    const value = Math.max(0, Number(seconds) || 0);
    const totalMs = Math.floor(value * 1000);
    const h = Math.floor(totalMs / 3600000);
    const m = Math.floor((totalMs % 3600000) / 60000);
    const s = Math.floor((totalMs % 60000) / 1000);
    const ms = totalMs % 1000;
    const pad = (n) => String(n).padStart(2, '0');
    return `${pad(h)}:${pad(m)}:${pad(s)},${String(ms).padStart(3, '0')}`;
  }

  let toastTimer = null;
  function toast(message, isError = false) {
    if (typeof window.toast === 'function') return window.toast(message, isError);
    document.querySelector('.vlc-toast')?.remove();
    const node = document.createElement('div');
    node.className = `vlc-toast${isError ? ' is-error' : ''}`;
    node.textContent = message;
    document.body.appendChild(node);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.remove(), 3400);
  }

  async function api(path, options = {}) {
    const response = await fetch(path, {
      credentials: 'same-origin',
      ...options,
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    });
    let data = null;
    try { data = await response.json(); } catch (_) { data = null; }
    if (response.status === 401) {
      const modal = document.getElementById('loginModal');
      if (modal) modal.hidden = false;
      const error = new Error('请先登录后再使用学习功能');
      error.status = 401;
      throw error;
    }
    if (!response.ok) {
      const detail = data?.detail || data?.message || `请求失败（${response.status}）`;
      const error = new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
      error.status = response.status;
      throw error;
    }
    return data;
  }

  function part(card, role) {
    return card?.querySelector(`[data-role="${role}"]`) || null;
  }

  function setBusy(card, busy) {
    if (card?.dataset.card === 'qa' && busy) {
      const send = part(card, 'send');
      if (send) send.disabled = true;
    }
  }

  function timeButton(item) {
    const seconds = Number(item.seconds ?? item.start) || 0;
    const label = item.timestamp || fmtTime(seconds);
    return `<button class="vlc-time" type="button" data-seconds="${Math.floor(seconds)}">${esc(label)}</button>`;
  }

  function pageCookie() {
    return document.getElementById('cookieContent')?.value.trim() || '';
  }

  function maybeShowCookieBox(message) {
    if (/Cookie|cookie|登录|SESSDATA/i.test(String(message || ''))) {
      window.whaleShowCookieBox?.();
    }
  }

  function withCookie(payload) {
    const cookie = pageCookie();
    return cookie ? { ...payload, cookie_content: cookie } : payload;
  }

  function analysisKey(payload) {
    return payload.download_task_id
      ? `task:${payload.download_task_id}`
      : `url:${payload.url || ''}`;
  }

  function canUseCache(payload) {
    return !pageCookie() && !!lastAnalysis?.data && lastAnalysis.key === analysisKey(payload);
  }

  function rememberAnalysis(payload, data) {
    if (pageCookie() || !data) return;
    lastAnalysis = { key: analysisKey(payload), data };
  }

  function jumpTo(seconds, videoUrl) {
    if (!videoUrl) return toast('当前结果没有可打开的源视频链接', true);
    const separator = videoUrl.includes('?') ? '&' : '?';
    window.open(`${videoUrl}${separator}t=${Math.max(0, Math.floor(seconds))}`, '_blank', 'noopener');
  }

  function safeFilename(value) {
    const name = String(value || 'video')
      .replace(/[\\/:*?"<>|]+/g, '_')
      .replace(/\s+/g, '_')
      .slice(0, 60);
    return name || 'video';
  }

  function downloadFile(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function copyText(text, label) {
    try {
      await navigator.clipboard.writeText(String(text ?? ''));
      toast(`${label}已复制`);
    } catch (_) {
      toast('复制失败，请手动选择文本', true);
    }
  }

  function appendHighlighted(container, text, query) {
    const source = String(text ?? '');
    const needle = String(query ?? '').toLowerCase();
    if (!needle) {
      container.textContent = source;
      return;
    }
    const lower = source.toLowerCase();
    let from = 0;
    let index = lower.indexOf(needle, from);
    while (index !== -1) {
      container.appendChild(document.createTextNode(source.slice(from, index)));
      const mark = document.createElement('mark');
      mark.textContent = source.slice(index, index + needle.length);
      container.appendChild(mark);
      from = index + needle.length;
      index = lower.indexOf(needle, from);
    }
    container.appendChild(document.createTextNode(source.slice(from)));
  }

  function summaryMarkdown(data) {
    const result = data?.result || {};
    const lines = [
      '# 视频总结',
      '',
      result.summary || '暂无概述',
      '',
      `- 字幕来源：${SOURCE_LABELS[result.subtitle_source] || result.subtitle_source || '未知来源'}`,
      `- 源视频：${data?.video_url || '未提供'}`,
      '',
      '## 核心要点',
    ];
    if (result.notice) lines.splice(3, 0, `> ${result.notice}`, '');
    (result.highlights || []).forEach((item) => {
      const stamp = item.timestamp || fmtTime(item.seconds);
      lines.push(`- ${stamp} ${item.text || ''}`);
    });
    if (!(result.highlights || []).length) lines.push('- 暂无核心要点');
    lines.push('', '## 章节导航');
    (result.chapters || []).forEach((item) => {
      lines.push(`- ${item.timestamp || fmtTime(item.seconds)} ${item.title || ''}`);
    });
    if (!(result.chapters || []).length) lines.push('- 暂无章节信息');
    return `${lines.join('\n')}\n`;
  }

  function transcriptText(data) {
    return (data?.transcript || [])
      .map((line) => `[${line.timestamp || fmtTime(line.start ?? line.seconds)}] ${line.text || ''}`)
      .join('\n');
  }

  function transcriptSrt(data) {
    return (data?.transcript || []).map((line, index) => {
      const start = line.start ?? line.seconds ?? 0;
      const end = line.end ?? (Number(start) + 1);
      return `${index + 1}\n${srtTime(start)} --> ${srtTime(end)}\n${line.text || ''}\n`;
    }).join('\n');
  }

  function mindmapMarkdown(data) {
    const result = data?.result || {};
    const chapters = result.chapters || [];
    const highlights = result.highlights || [];
    const lines = ['# 视频思维导图', ''];
    chapters.forEach((chapter, index) => {
      const start = Number(chapter.seconds) || 0;
      const next = chapters[index + 1];
      const end = next ? (Number(next.seconds) || 0) : Infinity;
      lines.push(`## ${chapter.timestamp || fmtTime(chapter.seconds)} ${chapter.title || ''}`);
      const leaves = highlights.filter((item) => {
        const sec = Number(item.seconds) || 0;
        return sec >= start && sec < end;
      });
      if (!leaves.length) lines.push('- （暂无要点）');
      leaves.forEach((item) => {
        lines.push(`- ${item.timestamp || fmtTime(item.seconds)} ${item.text || ''}`);
      });
      lines.push('');
    });
    const unassigned = highlights.filter((item) => {
      const sec = Number(item.seconds) || 0;
      return !chapters.some((chapter, index) => {
        const start = Number(chapter.seconds) || 0;
        const next = chapters[index + 1];
        const end = next ? (Number(next.seconds) || 0) : Infinity;
        return sec >= start && sec < end;
      });
    });
    if (unassigned.length) {
      lines.push('## 核心要点');
      unassigned.forEach((item) => lines.push(`- ${item.text || ''}`));
    }
    if (!chapters.length && !unassigned.length) lines.push('暂无可生成导图的章节或要点。');
    return `${lines.join('\n')}\n`;
  }

  function qaMarkdown() {
    const lines = ['# AI 问答会话', '', `- 源视频：${qaState.videoUrl || '未提供'}`, ''];
    if (!qaState.records.length) lines.push('暂无问答记录。');
    qaState.records.forEach((record) => {
      lines.push(record.role === 'user' ? '## 我' : '## 助手');
      lines.push(record.content || '');
      if ((record.references || []).length) {
        lines.push('', '引用字幕：');
        record.references.forEach((ref) => {
          lines.push(`- ${ref.timestamp || fmtTime(ref.seconds)} ${ref.text || ''}`);
        });
      }
      lines.push('');
    });
    return `${lines.join('\n')}\n`;
  }

  function qaJson() {
    return JSON.stringify({
      video_url: qaState.videoUrl || null,
      exported_at: new Date().toISOString(),
      records: qaState.records,
    }, null, 2);
  }

  function toolbarSpec(kind) {
    if (kind === 'summary') return [['copy-summary', '复制 MD'], ['export-summary', '下载 MD']];
    if (kind === 'transcript') return [['export-transcript-txt', '下载 TXT'], ['export-transcript-srt', '下载 SRT']];
    if (kind === 'mindmap') return [['export-mindmap', '下载大纲']];
    return [['export-qa-md', '导出 MD'], ['export-qa-json', '导出 JSON']];
  }

  function ensureTools(card, kind) {
    if (!card || card.querySelector('[data-role="tools"]')) return;
    const bar = document.createElement('div');
    bar.className = 'vlc-tools';
    bar.dataset.role = 'tools';
    toolbarSpec(kind).forEach(([action, label]) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'vlc-tool';
      button.dataset.action = action;
      button.textContent = label;
      bar.appendChild(button);
    });
    const anchor = part(card, kind === 'qa' ? 'chat' : 'out');
    anchor?.parentNode?.insertBefore(bar, anchor);
  }

  function ensureQaPresets(card) {
    if (!card || card.querySelector('[data-role="presets"]')) return;
    const wrap = document.createElement('div');
    wrap.className = 'vlc-presets';
    wrap.dataset.role = 'presets';
    const label = document.createElement('span');
    label.className = 'vlc-presets__label';
    label.textContent = '试试问：';
    wrap.appendChild(label);
    PRESET_QUESTIONS.forEach((question) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'vlc-preset';
      button.dataset.action = 'preset';
      button.dataset.question = question;
      button.textContent = question;
      wrap.appendChild(button);
    });
    const chat = part(card, 'chat');
    chat?.parentNode?.insertBefore(wrap, chat);
  }

  /* ---------- 摘要 ---------- */
  function renderSummary(card, data) {
    const out = part(card, 'out');
    if (!out) return;
    const result = data?.result || {};
    const notice = result.notice ? `<div class="vlc-notice">${esc(result.notice)}</div>` : '';
    const source = `<div class="vlc-source">字幕来源：${esc(SOURCE_LABELS[result.subtitle_source] || result.subtitle_source || '未知来源')}</div>`;
    const highlights = (result.highlights || []).map((item) => `
      <div class="vlc-point">${timeButton(item)}<span>${esc(item.text)}</span></div>
    `).join('') || '<div class="vlc-point">暂无核心要点</div>';
    const chapters = (result.chapters || []).map((item) => `
      <div class="vlc-point">${timeButton(item)}<span>${esc(item.title)}</span></div>
    `).join('') || '<div class="vlc-point">暂无章节信息</div>';
    out.innerHTML = `
      ${notice}
      ${source}
      <div class="vlc-summary__lead">${esc(result.summary || '暂无概述')}</div>
      <div class="vlc-summary__title">核心要点</div>${highlights}
      <div class="vlc-summary__title">章节导航</div>${chapters}
    `;
  }

  /* ---------- 字幕 ---------- */
  function renderTranscript(card, data) {
    const out = part(card, 'out');
    if (!out) return;
    const lines = data?.transcript || [];
    if (!lines.length) {
      out.textContent = '当前任务没有可展示的字幕。';
      return;
    }
    const chapters = data?.result?.chapters || [];

    const bar = document.createElement('div');
    bar.className = 'vlc-transcript__bar';
    const search = document.createElement('input');
    search.type = 'search';
    search.className = 'vlc-search';
    search.placeholder = '搜索字幕…';
    const filter = document.createElement('select');
    filter.className = 'vlc-filter';
    filter.setAttribute('aria-label', '按章节筛选字幕');
    const allOption = document.createElement('option');
    allOption.value = '';
    allOption.textContent = '全部章节';
    filter.appendChild(allOption);
    chapters.forEach((chapter, index) => {
      const option = document.createElement('option');
      option.value = String(index);
      option.textContent = chapter.title || fmtTime(chapter.seconds);
      filter.appendChild(option);
    });
    const count = document.createElement('span');
    count.className = 'vlc-transcript__count';
    bar.append(search, filter, count);

    const wrap = document.createElement('div');
    wrap.className = 'vlc-lines';
    lines.forEach((line) => {
      const row = document.createElement('div');
      row.className = 'vlc-line';
      row.dataset.text = String(line.text || '').toLowerCase();
      row.dataset.seconds = String(Math.max(0, Math.floor(Number(line.seconds ?? line.start) || 0)));
      const btn = document.createElement('button');
      btn.className = 'vlc-time';
      btn.type = 'button';
      btn.dataset.seconds = row.dataset.seconds;
      btn.textContent = line.timestamp || fmtTime(line.seconds ?? line.start);
      const text = document.createElement('span');
      text.className = 'vlc-line__text';
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'vlc-copy-line';
      copy.dataset.action = 'copy-line';
      copy.title = '复制该条字幕';
      copy.textContent = '复制';
      lineByRow.set(row, line);
      row.append(btn, text, copy);
      wrap.appendChild(row);
    });

    function applyFilter() {
      const query = search.value.trim().toLowerCase();
      const chapterIndex = filter.value === '' ? -1 : Number(filter.value);
      let visible = 0;
      wrap.querySelectorAll('.vlc-line').forEach((row) => {
        const line = lineByRow.get(row);
        const sec = Number(line?.seconds ?? line?.start) || 0;
        let inChapter = true;
        if (chapterIndex >= 0 && chapters[chapterIndex]) {
          const start = Number(chapters[chapterIndex].seconds) || 0;
          const next = chapters[chapterIndex + 1];
          const end = next ? (Number(next.seconds) || 0) : Infinity;
          inChapter = sec >= start && sec < end;
        }
        const matches = !query || String(row.dataset.text || '').includes(query);
        row.classList.toggle('is-hidden', !(matches && inChapter));
        if (matches && inChapter) visible += 1;
        const textNode = row.querySelector('.vlc-line__text');
        if (textNode) appendHighlighted(textNode, line?.text || '', query);
      });
      count.textContent = `${visible}/${lines.length} 条`;
    }

    search.addEventListener('input', applyFilter);
    filter.addEventListener('change', applyFilter);
    out.innerHTML = '';
    out.append(bar, wrap);
    applyFilter();
  }

  /* ---------- 思维导图 ---------- */
  const MIND_COLORS = [
    '37, 99, 235', '124, 58, 237', '14, 165, 233',
    '5, 150, 105', '217, 119, 6', '225, 29, 72',
  ];
  let redrawMindmap = null;
  let mindmapObserver = null;

  function scheduleMindmapDraw() {
    if (redrawMindmap) requestAnimationFrame(redrawMindmap);
  }

  function treeNode(label, className, children, collapsible) {
    const li = document.createElement('li');
    li.className = `vlc-node ${className}${collapsible ? ' is-collapsed' : ''}`;
    const nodeLabel = document.createElement('div');
    nodeLabel.className = 'vlc-node__label';
    if (collapsible) {
      const toggle = document.createElement('span');
      toggle.className = 'vlc-node__toggle';
      toggle.textContent = '▾';
      nodeLabel.appendChild(toggle);
    }
    const text = document.createElement('span');
    text.className = 'vlc-node__text';
    text.textContent = label;
    nodeLabel.appendChild(text);
    li.appendChild(nodeLabel);
    if (children && children.length) {
      const ul = document.createElement('ul');
      children.forEach((child) => ul.appendChild(child));
      li.appendChild(ul);
      if (collapsible) {
        nodeLabel.addEventListener('click', (event) => {
          event.stopPropagation();
          li.classList.toggle('is-collapsed');
          scheduleMindmapDraw();
        });
      }
    }
    return li;
  }

  function drawMindmapLinks(svg, wrapper) {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    const width = Math.max(1, wrapper.scrollWidth);
    const height = Math.max(1, wrapper.scrollHeight);
    svg.setAttribute('width', String(width));
    svg.setAttribute('height', String(height));
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.style.width = `${width}px`;
    svg.style.height = `${height}px`;
    const svgRect = svg.getBoundingClientRect();
    wrapper.querySelectorAll('.vlc-node__label').forEach((label) => {
      const li = label.parentElement;
      const childUl = Array.from(li.children).find((node) => node.tagName === 'UL');
      if (!childUl || !label.offsetParent) return;
      Array.from(childUl.children).forEach((childLi) => {
        const childLabel = Array.from(childLi.children)
          .find((node) => node.classList?.contains('vlc-node__label'));
        if (!childLabel || !childLabel.offsetParent) return;
        const from = label.getBoundingClientRect();
        const to = childLabel.getBoundingClientRect();
        const x1 = from.right - svgRect.left;
        const y1 = from.top + from.height / 2 - svgRect.top;
        const x2 = to.left - svgRect.left;
        const y2 = to.top + to.height / 2 - svgRect.top;
        const bend = Math.max(18, (x2 - x1) * 0.45);
        const colorIndex = Number(childLi.closest('[data-mind-color]')?.dataset.mindColor || 0);
        const rgb = MIND_COLORS[colorIndex % MIND_COLORS.length];
        const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        path.setAttribute('d', `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`);
        path.setAttribute('fill', 'none');
        path.setAttribute('stroke', `rgba(${rgb}, 0.55)`);
        path.setAttribute('stroke-width', '1.8');
        path.setAttribute('stroke-linecap', 'round');
        svg.appendChild(path);
      });
    });
  }

  function renderMindmap(card, data) {
    const out = part(card, 'out');
    if (!out) return;
    const result = data?.result || {};
    const chapters = result.chapters || [];
    const highlights = result.highlights || [];
    out.innerHTML = '';
    if (!chapters.length && !highlights.length) {
      redrawMindmap = null;
      mindmapObserver?.disconnect();
      mindmapObserver = null;
      out.textContent = '暂无可生成导图的章节或要点。';
      return;
    }
    const branches = chapters.map((chapter, index) => {
      const start = Number(chapter.seconds) || 0;
      const end = index + 1 < chapters.length ? (Number(chapters[index + 1].seconds) || Infinity) : Infinity;
      const leaves = highlights.filter((item) => {
        const sec = Number(item.seconds) || 0;
        return sec >= start && sec < end;
      }).map((item) => treeNode(
        `${item.timestamp || fmtTime(item.seconds)} ${item.text}`,
        'vlc-node--leaf',
        [],
        false,
      ));
      return treeNode(
        `${chapter.timestamp || fmtTime(chapter.seconds)} ${chapter.title}`,
        'vlc-node--branch',
        leaves,
        true,
      );
    });
    const unassigned = highlights.filter((item) => {
      const sec = Number(item.seconds) || 0;
      return !chapters.some((chapter, index) => {
        const start = Number(chapter.seconds) || 0;
        const end = index + 1 < chapters.length ? (Number(chapters[index + 1].seconds) || Infinity) : Infinity;
        return sec >= start && sec < end;
      });
    });
    if (unassigned.length) {
      branches.push(treeNode(
        '核心要点',
        'vlc-node--branch',
        unassigned.map((item) => treeNode(item.text, 'vlc-node--leaf', [], false)),
        true,
      ));
    }
    branches.forEach((branch, index) => {
      const colorIndex = index % MIND_COLORS.length;
      branch.dataset.mindColor = String(colorIndex);
      branch.style.setProperty('--vlc-node-rgb', MIND_COLORS[colorIndex]);
    });
    const root = treeNode('视频内容', 'vlc-node--root', branches, true);
    root.classList.remove('is-collapsed');
    const wrapper = document.createElement('div');
    wrapper.className = 'vlc-mindmap';
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'vlc-mindmap__links');
    svg.setAttribute('aria-hidden', 'true');
    wrapper.appendChild(svg);
    const ul = document.createElement('ul');
    ul.className = 'vlc-tree';
    ul.appendChild(root);
    wrapper.appendChild(ul);
    out.appendChild(wrapper);
    const draw = () => drawMindmapLinks(svg, wrapper);
    redrawMindmap = draw;
    requestAnimationFrame(draw);
    mindmapObserver?.disconnect();
    if (typeof ResizeObserver !== 'undefined') {
      mindmapObserver = new ResizeObserver(() => requestAnimationFrame(draw));
      mindmapObserver.observe(wrapper);
    }
  }

  /* ---------- AI 问答 ---------- */
  function appendReferences(wrap, references) {
    if (!wrap || !references.length || wrap.querySelector('.vlc-refs')) return;
    const refs = document.createElement('div');
    refs.className = 'vlc-refs';
    const title = document.createElement('span');
    title.className = 'vlc-refs__title';
    title.textContent = '引用字幕';
    refs.appendChild(title);
    references.forEach((ref) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'vlc-time';
      button.dataset.seconds = String(Math.max(0, Math.floor(Number(ref.seconds ?? ref.start) || 0)));
      button.textContent = ref.timestamp || fmtTime(ref.seconds ?? ref.start);
      button.title = ref.text || '';
      refs.appendChild(button);
    });
    wrap.appendChild(refs);
  }

  function createMsgNode(role, content, meta = '', references = []) {
    const wrap = document.createElement('div');
    wrap.className = `vlc-msg vlc-msg--${role === 'user' ? 'user' : 'ai'}`;
    messageTextByNode.set(wrap, content);
    const bubble = document.createElement('div');
    bubble.className = 'vlc-msg__bubble';
    bubble.textContent = content;
    wrap.appendChild(bubble);
    if (role === 'ai') {
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'vlc-copy-msg';
      copy.dataset.action = 'copy-answer';
      copy.textContent = '复制回答';
      wrap.appendChild(copy);
    }
    if (meta) {
      const note = document.createElement('div');
      note.className = 'vlc-msg__meta';
      note.textContent = meta;
      wrap.appendChild(note);
    }
    appendReferences(wrap, references);
    return wrap;
  }

  function appendMsg(card, role, content, meta, references = []) {
    const msgs = part(card, 'msgs');
    if (!msgs) return null;
    msgs.querySelector('.vlc-chat__empty')?.remove();
    const wrap = createMsgNode(role, content, meta, references);
    msgs.appendChild(wrap);
    msgs.scrollTop = msgs.scrollHeight;
    return wrap;
  }

  async function readSse(response, onEvent) {
    if (!response.ok) {
      if (response.status === 401) {
        const modal = document.getElementById('loginModal');
        if (modal) modal.hidden = false;
      }
      let detail = `请求失败（${response.status}）`;
      try {
        const data = await response.json();
        if (data?.detail) detail = data.detail;
      } catch (_) {}
      const error = new Error(detail);
      error.status = response.status;
      throw error;
    }
    if (!response.body) throw new Error('浏览器不支持流式输出');
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let split = buffer.indexOf('\n\n');
      while (split >= 0) {
        const raw = buffer.slice(0, split);
        buffer = buffer.slice(split + 2);
        const line = raw.split('\n').find((item) => item.startsWith('data: '));
        if (line) {
          try { onEvent(JSON.parse(line.slice(6))); } catch (_) {}
        }
        split = buffer.indexOf('\n\n');
      }
    }
  }

  async function sendQuestion(card) {
    if (qaState.busy) return;
    const input = part(card, 'question');
    const question = input?.value.trim() || '';
    if (!question) return toast('请输入问题', true);
    if (!qaState.contextId) return toast('请先分析视频建立上下文', true);
    qaState.busy = true;
    const sendBtn = part(card, 'send');
    if (sendBtn) sendBtn.disabled = true;
    appendMsg(card, 'user', question);
    if (input) input.value = '';
    const history = qaState.history.slice();
    const msgs = part(card, 'msgs');
    msgs?.querySelector('.vlc-chat__empty')?.remove();
    const aiWrap = createMsgNode('ai', '', '正在回答…');
    aiWrap.classList.add('is-streaming');
    msgs?.appendChild(aiWrap);
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
    const bubble = aiWrap.querySelector('.vlc-msg__bubble');
    let answer = '';
    let references = [];
    let finished = false;
    const setAnswer = (text) => {
      answer = text;
      if (bubble) bubble.textContent = text;
      messageTextByNode.set(aiWrap, text);
      if (msgs) msgs.scrollTop = msgs.scrollHeight;
    };
    const finish = (source, notice) => {
      if (finished) return;
      finished = true;
      aiWrap.classList.remove('is-streaming');
      const note = aiWrap.querySelector('.vlc-msg__meta');
      if (note) note.textContent = source === 'local' ? '本地字幕参考' : 'AI 回答';
      appendReferences(aiWrap, references);
      qaState.history = [...history, { role: 'user', content: question }, { role: 'assistant', content: answer }];
      qaState.records.push(
        { role: 'user', content: question },
        { role: 'assistant', content: answer, source, notice, references },
      );
      const status = part(card, 'out');
      if (status) status.textContent = notice || (source === 'local' ? '当前为本地字幕参考模式。' : '上下文就绪。');
    };
    try {
      const response = await fetch('/api/learning/ask/stream', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ context_id: qaState.contextId, question, history }),
      });
      await readSse(response, (event) => {
        if (event.type === 'meta') {
          references = Array.isArray(event.references) ? event.references : [];
        } else if (event.type === 'delta') {
          setAnswer(answer + String(event.content || ''));
        } else if (event.type === 'done') {
          if (event.replace || event.source === 'local') setAnswer(String(event.answer || answer));
          finish(event.source || 'ai', event.notice);
        }
      });
      if (!finished) finish('ai', null);
    } catch (error) {
      maybeShowCookieBox(error.message);
      if (error.status === 404) {
        qaState.contextId = '';
        qaState.history = [];
        if (sendBtn) sendBtn.disabled = true;
        const status = part(card, 'out');
        if (status) status.textContent = '上下文已过期，请重新分析后提问。';
      }
      setAnswer(`提问失败：${error.message}`);
      finish('ai', error.message);
      toast(error.message, true);
    } finally {
      qaState.busy = false;
      if (sendBtn) sendBtn.disabled = !qaState.contextId;
    }
  }

  /* ---------- 调度 ---------- */
  function applyAnalysis(card, kind, data) {
    if (!card) return;
    card.__vlcData = data;
    card.dataset.videoUrl = data?.video_url || '';
    const out = part(card, 'out');
    if (out) out.dataset.videoUrl = data?.video_url || '';
    if (kind === 'summary') renderSummary(card, data);
    else if (kind === 'transcript') renderTranscript(card, data);
    else if (kind === 'mindmap') renderMindmap(card, data);
    else if (kind === 'qa') {
      qaState.contextId = data?.context_id || '';
      qaState.history = [];
      qaState.records = [];
      qaState.videoUrl = data?.video_url || '';
      const msgs = part(card, 'msgs');
      if (msgs) msgs.innerHTML = '<div class="vlc-chat__empty">上下文已就绪，请提问。</div>';
      const sendBtn = part(card, 'send');
      if (sendBtn) sendBtn.disabled = !qaState.contextId;
      if (out) out.textContent = data?.context_id ? '上下文已就绪，可开始提问。' : '未建立上下文。';
    }
  }

  async function autoAnalyze(url) {
    if (!url || !BILIBILI_RE.test(url)) return;
    const payload = { url };
    const entries = Object.entries(cards);
    if (canUseCache(payload)) {
      entries.forEach(([kind, card]) => applyAnalysis(card, kind, lastAnalysis.data));
      toast('已复用最近一次分析结果');
      return;
    }
    entries.forEach(([kind, card]) => {
      if (!card) return;
      setBusy(card, true);
      const out = part(card, 'out');
      if (out) out.textContent = '正在生成分析结果…';
      if (kind === 'qa') {
        const sendBtn = part(card, 'send');
        if (sendBtn) sendBtn.disabled = true;
      }
    });
    try {
      const data = await api('/api/learning/analyze', {
        method: 'POST',
        body: JSON.stringify(withCookie(payload)),
      });
      rememberAnalysis(payload, data);
      entries.forEach(([kind, card]) => applyAnalysis(card, kind, data));
      toast(data.message || '视频学习分析完成');
    } catch (error) {
      maybeShowCookieBox(error.message);
      entries.forEach(([, card]) => {
        if (!card) return;
        const out = part(card, 'out');
        if (out) out.textContent = error.message;
      });
      toast(error.message, true);
    } finally {
      entries.forEach(([, card]) => setBusy(card, false));
    }
  }

  function handleAction(card, kind, button) {
    const action = button.dataset.action;
    if (action === 'preset') {
      const input = part(card, 'question');
      if (input) {
        input.value = button.dataset.question || '';
        input.focus();
      }
      return;
    }
    if (action === 'copy-answer') {
      const msg = button.closest('.vlc-msg');
      void copyText(messageTextByNode.get(msg) || '', '回答');
      return;
    }
    if (action === 'copy-line') {
      const row = button.closest('.vlc-line');
      void copyText(lineByRow.get(row)?.text || '', '字幕');
      return;
    }
    const data = card?.__vlcData;
    if (!data) return toast('请先分析视频', true);
    const base = safeFilename(data.source_task_id || data.video_url || 'video');
    if (action === 'copy-summary') void copyText(summaryMarkdown(data), '总结 Markdown');
    else if (action === 'export-summary') downloadFile(`${base}-summary.md`, summaryMarkdown(data), 'text/markdown;charset=utf-8');
    else if (action === 'export-transcript-txt') downloadFile(`${base}-transcript.txt`, transcriptText(data), 'text/plain;charset=utf-8');
    else if (action === 'export-transcript-srt') downloadFile(`${base}-transcript.srt`, transcriptSrt(data), 'application/x-subrip;charset=utf-8');
    else if (action === 'export-mindmap') downloadFile(`${base}-mindmap.md`, mindmapMarkdown(data), 'text/markdown;charset=utf-8');
    else if (action === 'export-qa-md') downloadFile(`${base}-qa.md`, qaMarkdown(), 'text/markdown;charset=utf-8');
    else if (action === 'export-qa-json') downloadFile(`${base}-qa.json`, qaJson(), 'application/json;charset=utf-8');
  }

  function bindCard(card, kind) {
    if (!card) return;
    ensureTools(card, kind);
    if (kind === 'qa') ensureQaPresets(card);
    card.addEventListener('click', (event) => {
      const actionButton = event.target.closest('[data-action]');
      if (actionButton && card.contains(actionButton)) {
        handleAction(card, kind, actionButton);
        return;
      }
      const timeButtonNode = event.target.closest('[data-seconds]');
      if (timeButtonNode && card.contains(timeButtonNode)) {
        jumpTo(
          Number(timeButtonNode.dataset.seconds),
          card.dataset.videoUrl || part(card, 'out')?.dataset.videoUrl || qaState.videoUrl,
        );
      }
    });
    if (kind === 'qa') {
      part(card, 'send')?.addEventListener('click', () => { void sendQuestion(card); });
      part(card, 'question')?.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') { event.preventDefault(); void sendQuestion(card); }
      });
      part(card, 'clear')?.addEventListener('click', () => {
        qaState.history = [];
        qaState.records = [];
        const msgs = part(card, 'msgs');
        if (msgs) msgs.innerHTML = '<div class="vlc-chat__empty">会话已清空。</div>';
      });
    }
  }

  function init() {
    Object.entries(cards).forEach(([kind, card]) => bindCard(card, kind));
    window.vlcAutoAnalyze = (url) => { void autoAnalyze(url); };
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

<script setup>
import { store } from '../store'
import { openVipModal } from '../store'
</script>

<template>
  <section class="section container" id="pricing">
    <div class="section__head">
      <span class="eyebrow">MEMBERSHIP</span>
      <h2>少一点等待，多一点收藏</h2>
      <p>免费版足够日常使用；Pro 解锁批量、高清与智能工具。</p>
    </div>
    <div class="pricing-grid">
      <article class="price-card">
        <h3>免费版</h3>
        <p class="price-card__desc">先试试，顺手就能用</p>
        <div class="price"><span>¥</span>0<small> / 永久</small></div>
        <ul>
          <li><svg><use href="#i-check"/></svg> 单视频解析下载</li>
          <li><svg><use href="#i-check"/></svg> 标准清晰度</li>
          <li><svg><use href="#i-check"/></svg> 每日 10 次下载</li>
          <li class="is-off"><svg><use href="#i-close"/></svg> 批量与播放列表</li>
          <li class="is-off"><svg><use href="#i-close"/></svg> 智能字幕工具</li>
        </ul>
        <button class="btn btn--outline btn--block" type="button">{{ store.membership.isVip ? '已解锁 Pro' : '当前方案' }}</button>
      </article>
      <article class="price-card price-card--pro">
        <span class="price-card__badge">最受欢迎</span>
        <h3>Pro 会员</h3>
        <p class="price-card__desc">给真正爱收藏的人</p>
        <div class="price"><span>¥</span>9.9<small> / 永久</small></div>
        <p class="price-card__perk">一次买断 · 终身可用 · 无自动续费</p>
        <ul>
          <li><svg><use href="#i-check"/></svg> 4K 原画无限下载</li>
          <li><svg><use href="#i-check"/></svg> 批量与播放列表</li>
          <li><svg><use href="#i-check"/></svg> 字幕提取与翻译</li>
          <li><svg><use href="#i-check"/></svg> AI 视频总结</li>
          <li><svg><use href="#i-check"/></svg> 优先队列与打包下载</li>
        </ul>
        <button class="btn btn--primary btn--block" type="button" @click="openVipModal()">
          <svg><use href="#i-crown"/></svg> {{ store.membership.isVip ? 'Pro 权益已激活' : '立即解锁 Pro' }}
        </button>
      </article>
    </div>
    <!-- <p class="pricing-note">Pro 会员永久买断 ¥9.9，一次支付永久解锁。{{ store.membership.authenticated ? `今日剩余 AI 总结 ${store.membership.remaining} 次。` : '登录后可查看免费额度。' }}</p> -->
    <p class="pricing-note">Pro 会员永久买断 ¥9.9，一次支付永久解锁。</p>
  </section>
</template>

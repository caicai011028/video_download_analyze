<script setup>
import { store } from '../store'
</script>

<template>
  <footer class="footer">
    <div class="container footer__inner">
      <div><strong>鲸存 WhaleSave</strong><p>链接一贴，视频即存。</p></div>
      <div class="footer__links"><a href="#workbench">工作台</a><a href="#pricing">会员</a><a href="#faq">FAQ</a></div>
      <small>© 2026 WhaleSave · {{ store.config.compliance_notice || '请仅下载你有权保存的内容' }}</small>
    </div>
  </footer>
</template>

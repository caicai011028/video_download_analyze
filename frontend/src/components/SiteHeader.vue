<script setup>
import { store, openVipModal } from '../store'
import { toggleAuth } from '../actions'
</script>

<template>
  <header class="nav">
    <div class="container nav__inner">
      <a class="brand" href="#top" aria-label="鲸存首页">
        <span class="brand__mark"><svg><use href="#i-download"/></svg></span>
        <span class="brand__name">鲸存 <em>WhaleSave</em></span>
      </a>
      <nav class="nav__links" aria-label="主导航">
        <a href="#workbench">下载工作台</a>
        <a href="#features">功能亮点</a>
        <a href="#pricing">会员权益</a>
        <a href="#smart">智能工具</a>
        <a href="#faq">常见问题</a>
      </nav>
      <div class="nav__actions">
        <button class="btn btn--text btn--small" type="button" @click="toggleAuth">
          {{ !store.auth.passwordRequired ? '本地模式' : (store.auth.authenticated ? '退出登录' : '登录') }}
        </button>
        <button class="btn btn--primary btn--small" type="button" @click="openVipModal()">
          <svg><use href="#i-crown"/></svg> {{ store.membership.isVip ? 'Pro 已解锁' : (store.membership.authenticated ? '会员中心' : '升级会员') }}
        </button>
      </div>
    </div>
  </header>
</template>

<script setup>
import { store } from '../store'
import { login, memberLogin, startCheckout, memberLogout } from '../actions'
</script>

<template>
  <div class="modal" v-show="store.modals.login">
    <div class="modal__card">
      <button class="modal__close" type="button" aria-label="关闭" @click="store.modals.login = false"><svg><use href="#i-close"/></svg></button>
      <span class="modal__icon"><svg><use href="#i-shield"/></svg></span>
      <h3>访问验证</h3>
      <p>该站点已开启访问密码，请输入后继续使用。</p>
      <input v-model="store.modals.loginPassword" type="password" placeholder="访问密码" autocomplete="current-password" @keyup.enter="login" />
      <button class="btn btn--primary btn--block" type="button" @click="login">验证并进入</button>
      <span class="modal__error">{{ store.modals.loginError }}</span>
    </div>
  </div>

  <div class="modal" v-show="store.modals.vip">
    <div class="modal__card modal__card--vip">
      <button class="modal__close" type="button" aria-label="关闭" @click="store.modals.vip = false"><svg><use href="#i-close"/></svg></button>
      <span class="modal__icon"><svg><use href="#i-crown"/></svg></span>
      <h3>解锁 Pro 会员</h3>
      <span class="modal__feature-hint">{{ store.modals.vipFeatureHint }}</span>

      <template v-if="store.membership.authenticated">
        <p class="vip-account-line">当前账号：{{ store.membership.user?.email }}</p>
      </template>

      <template v-if="store.membership.isVip">
        <p>你已是 Pro 会员，全部权益已解锁。</p>
      </template>
      <template v-else-if="store.membership.authenticated">
        <p>永久买断 · 人民币 ¥9.9 · 一次支付永久解锁</p>
        <button class="btn btn--primary btn--block" type="button" :disabled="store.checkout.busy" @click="startCheckout">
          <svg><use href="#i-crown"/></svg> {{ store.checkout.busy ? '正在创建支付…' : '立即购买 Pro' }}
        </button>
      </template>
      <template v-else>
        <div class="modal__tabs">
          <button type="button" :class="{ 'is-active': store.modals.memberMode === 'login' }" @click="store.modals.memberMode = 'login'">登录</button>
          <button type="button" :class="{ 'is-active': store.modals.memberMode === 'register' }" @click="store.modals.memberMode = 'register'">注册</button>
        </div>
        <input v-model="store.modals.memberEmail" type="email" placeholder="邮箱" autocomplete="email" />
        <input v-model="store.modals.memberPassword" type="password" :placeholder="store.modals.memberMode === 'register' ? '设置密码（至少 8 位）' : '密码'" :autocomplete="store.modals.memberMode === 'register' ? 'new-password' : 'current-password'" @keyup.enter="memberLogin" />
        <button class="btn btn--primary btn--block" type="button" @click="memberLogin">{{ store.modals.memberMode === 'register' ? '注册并继续' : '登录并继续' }}</button>
      </template>
      <button v-if="store.membership.authenticated" class="btn btn--text btn--block vip-logout" type="button" @click="memberLogout">退出会员账号</button>
      <span class="modal__error">{{ store.modals.vipError }}</span>
    </div>
  </div>

  <div class="modal" v-show="store.modals.cookieGuide">
    <div class="modal__card">
      <button class="modal__close" type="button" aria-label="关闭" @click="store.modals.cookieGuide = false"><svg><use href="#i-close"/></svg></button>
      <span class="modal__icon"><svg><use href="#i-shield"/></svg></span>
      <h3>如何获取视频平台 Cookie</h3>
      <ol class="guide-steps">
        <li>在浏览器扩展商店安装一个 Cookie 插件，例如 Cookie-Editor 或 cookies.txt。</li>
        <li>打开对应的 B站 或抖音网页并登录你的账号。</li>
        <li>点击插件，选择“复制 Cookie”或“导出为 Netscape 格式”。</li>
        <li>回到本站，把复制的内容粘贴到“视频平台 Cookie”输入框，再解析视频。</li>
      </ol>
      <p class="guide-note">Cookie 只用于本次解析和学习分析，不会显示、保存或发送给第三方。刷新页面后需要重新粘贴。</p>
      <button class="btn btn--primary btn--block" type="button" @click="store.modals.cookieGuide = false">知道了</button>
    </div>
  </div>
</template>

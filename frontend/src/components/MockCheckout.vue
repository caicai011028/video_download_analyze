<script setup>
import { ref } from 'vue'
import { showToast } from '../store'
import { api } from '../api'
import { confirmMockPayment } from '../actions'

const orderId = ref(new URLSearchParams(window.location.search).get('order_id') || '')
const busy = ref(false)
const done = ref(false)

async function pay() {
  busy.value = true
  const ok = await confirmMockPayment(orderId.value)
  busy.value = false
  if (ok) {
    done.value = true
    setTimeout(() => { window.location.href = '/' }, 1200)
  }
}

async function cancel() {
  try {
    await api.mockCancel(orderId.value)
    window.location.href = '/'
  } catch (error) {
    showToast(error.message, true)
  }
}
</script>

<template>
  <div class="mock-checkout">
    <div class="mock-checkout__card">
      <span class="modal__icon"><svg><use href="#i-crown"/></svg></span>
      <h2>模拟支付（本地测试模式）</h2>
      <p>订单号：<code>{{ orderId }}</code></p>
      <div class="mock-checkout__price"><span>¥</span>9.90 <small>永久买断</small></div>
      <p class="mock-checkout__note">当前为离线 Mock 支付模式，不会产生真实扣款。点击下方按钮模拟支付成功以开通 Pro 权益。</p>
      <button class="btn btn--primary btn--block" type="button" :disabled="busy || done" @click="pay">
        {{ done ? '支付成功，正在返回…' : (busy ? '处理中…' : '模拟支付成功') }}
      </button>
      <button class="btn btn--text btn--block" type="button" @click="cancel">取消支付</button>
    </div>
  </div>
</template>

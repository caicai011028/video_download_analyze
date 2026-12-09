<script setup>
import { useApp } from './composables/useApp'
import { store } from './store'
import SiteHeader from './components/SiteHeader.vue'
import HeroSection from './components/HeroSection.vue'
import FeatureSection from './components/FeatureSection.vue'
import WorkbenchSection from './components/WorkbenchSection.vue'
import PricingSection from './components/PricingSection.vue'
import LearningCards from './components/LearningCards.vue'
import FaqSection from './components/FaqSection.vue'
import SiteFooter from './components/SiteFooter.vue'
import ModalStack from './components/ModalStack.vue'
import MobileBar from './components/MobileBar.vue'
import MockCheckout from './components/MockCheckout.vue'

useApp()
const query = new URLSearchParams(window.location.search)
const isMockCheckout = query.get('mock_checkout') === '1' && query.has('order_id')
</script>

<template>
  <svg class="svg-sprite" aria-hidden="true">
    <symbol id="i-download" viewBox="0 0 24 24"><path d="M12 3v12m0 0 4-4m-4 4-4-4M4 17v3h16v-3"/></symbol>
    <symbol id="i-link" viewBox="0 0 24 24"><path d="M10 13a5 5 0 0 0 7.5.5l2-2a5 5 0 0 0-7-7l-1 1M14 11a5 5 0 0 0-7.5-.5l-2 2a5 5 0 0 0 7 7l1-1"/></symbol>
    <symbol id="i-spark" viewBox="0 0 24 24"><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Zm7 11 .8 2.2L22 17l-2.2.8L19 20l-.8-2.2L16 17l2.2-.8L19 14Z"/></symbol>
    <symbol id="i-layers" viewBox="0 0 24 24"><path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/></symbol>
    <symbol id="i-phone" viewBox="0 0 24 24"><rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/></symbol>
    <symbol id="i-subs" viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 10h10M7 14h6"/></symbol>
    <symbol id="i-shield" viewBox="0 0 24 24"><path d="M12 3 5 6v6c0 4.5 3 7.7 7 9 4-1.3 7-4.5 7-9V6l-7-3Z"/><path d="m9 12 2 2 4-4"/></symbol>
    <symbol id="i-crown" viewBox="0 0 24 24"><path d="m3 7 4 4 5-6 5 6 4-4-2 12H5L3 7Z"/></symbol>
    <symbol id="i-close" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></symbol>
    <symbol id="i-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></symbol>
    <symbol id="i-check" viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"/></symbol>
    <symbol id="i-arrow" viewBox="0 0 24 24"><path d="M5 12h14m0 0-5-5m5 5-5 5"/></symbol>
  </svg>

  <div class="scanline" aria-hidden="true"></div>
  <div class="blob blob--left" aria-hidden="true"></div>
  <div class="blob blob--right" aria-hidden="true"></div>

  <template v-if="isMockCheckout">
    <MockCheckout />
    <div class="toast" v-show="store.toast.visible" :class="{ 'is-error': store.toast.error }">{{ store.toast.text }}</div>
  </template>
  <template v-else>
    <SiteHeader />
    <main id="top">
      <HeroSection />
      <FeatureSection />
      <WorkbenchSection />
      <PricingSection />
      <LearningCards />
      <FaqSection />
    </main>
    <SiteFooter />
    <ModalStack />
    <div class="toast" v-show="store.toast.visible" :class="{ 'is-error': store.toast.error }">{{ store.toast.text }}</div>
    <MobileBar />
  </template>
</template>

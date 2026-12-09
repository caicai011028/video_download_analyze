<script setup>
import { scrollTo } from '../actions'
</script>

<template>
  <div class="mobile-bar">
    <button type="button" @click="scrollTo('#workbench')"><svg><use href="#i-download"/></svg><span>工作台</span></button>
    <button type="button" @click="scrollTo('#pricing')"><svg><use href="#i-crown"/></svg><span>会员</span></button>
    <button type="button" @click="scrollTo('#top')"><svg><use href="#i-arrow"/></svg><span>顶部</span></button>
  </div>
</template>

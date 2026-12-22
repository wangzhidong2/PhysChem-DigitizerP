<script setup>
import { computed } from 'vue'
import { StackPanel, TextBlock } from 'winuionweb'
import ChannelRow from './ChannelRow.vue'

const props = defineProps({
  win: { type: Object, required: true },
})
const channels = computed(() => {
  if (Array.isArray(props.win.channels) && props.win.channels.length) return props.win.channels
  return props.win.snapshot?.channels || []
})
</script>

<template>
  <StackPanel class="channel-list" Spacing="8">
    <template v-if="channels.length">
      <ChannelRow v-for="ch in channels" :key="ch.id ?? ch.name" :win="win" :ch="ch" />
    </template>
    <TextBlock
      v-else
      Style="{StaticResource CaptionTextBlockStyle}"
      Foreground="{ThemeResource TextFillColorSecondaryBrush}"
      TextWrapping="Wrap"
      Text="暂无通道" />
  </StackPanel>
</template>

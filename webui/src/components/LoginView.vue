<script setup>
import { ref, watch } from 'vue'
import {
  TextBlock, StackPanel, Border, PasswordBox, Button, InfoBar, FontIcon,
} from 'winuionweb'
import { state, doLogin } from '../store.js'

const token = ref('')
const shake = ref(false)

watch(() => state.loginError, (v) => {
  if (!v) return
  shake.value = false
  requestAnimationFrame(() => { shake.value = true })
  setTimeout(() => { shake.value = false }, 320)
})

function onInput(v) {
  token.value = v
  if (state.loginError) state.loginError = ''
}

function submit() {
  if (state.loginBusy) return
  doLogin(token.value)
}
</script>

<template>
  <div class="login-overlay" :class="{ shake }" aria-label="访问密钥登录" @keydown.enter="submit">
    <Border
      class="login-card"
      Background="{ThemeResource SolidBackgroundFillColorSecondaryBrush}"
      BorderBrush="{ThemeResource SurfaceStrokeColorDefaultBrush}"
      BorderThickness="1"
      CornerRadius="{StaticResource OverlayCornerRadius}"
      Padding="28,26,28,24"
      MaxWidth="400"
      HorizontalAlignment="Center"
      VerticalAlignment="Center">
      <StackPanel Spacing="14">
        <Border
          Width="44"
          Height="44"
          HorizontalAlignment="Left"
          Background="{ThemeResource AccentFillColorDefaultBrush}"
          CornerRadius="{StaticResource OverlayCornerRadius}">
          <FontIcon Glyph="&#xE7F8;" FontSize="20" Foreground="{ThemeResource TextOnAccentFillColorPrimaryBrush}" />
        </Border>
        <StackPanel Spacing="4">
          <TextBlock Style="{StaticResource SubtitleTextBlockStyle}" Text="PhysChem 实验仪表盘" />
          <TextBlock
            Style="{StaticResource BodyTextBlockStyle}"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            TextWrapping="Wrap"
            Text="来自局域网的访问需要密钥，请输入后登录（本机回环访问无需密钥）。" />
        </StackPanel>

        <InfoBar
          v-if="state.loginError"
          :IsOpen="true"
          :IsClosable="false"
          Severity="Error"
          :Message="state.loginError" />

        <StackPanel Orientation="Horizontal" Spacing="8">
          <PasswordBox
            :Password="token"
            PlaceholderText="访问密钥"
            Width="248"
            @update:Password="onInput" />
          <Button
            Content="登录"
            Style="{StaticResource AccentButtonStyle}"
            :IsEnabled="!state.loginBusy"
            @click="submit" />
        </StackPanel>

        <TextBlock
          Style="{StaticResource CaptionTextBlockStyle}"
          Foreground="{ThemeResource TextFillColorSecondaryBrush}"
          TextWrapping="Wrap"
          Text="密钥可在设置页查看状态或重新生成；本机访问始终免密钥。" />
      </StackPanel>
    </Border>
  </div>
</template>

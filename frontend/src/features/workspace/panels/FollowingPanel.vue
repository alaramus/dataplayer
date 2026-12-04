<script setup lang="ts">
import { AppSpinner } from "@/shared/ui"

// What a followed reference's tab shows until the source has said which rows
// the key leads to; the rows then open in its place (D537).
</script>

<template>
  <div
    class="following-panel"
    data-testid="following-panel"
  >
    <AppSpinner />
  </div>
</template>

<style scoped>
.following-panel {
  height: 100%;
}
</style>

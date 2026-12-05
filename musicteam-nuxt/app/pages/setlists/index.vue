<template>
  <div>
    <Head><Title>Set Lists - MusicTeam</Title></Head>

    <div class="flex flex-row gap-2">
      <h1 class="grow">Set Lists</h1>
      <NuxtLink class="btn-gray" to="/lyrics">Latest Lyrics</NuxtLink>
      <NuxtLink v-if="canLead" class="btn-blue" to="/setlists/new">New...</NuxtLink>
    </div>

    <MtTable
      :columns="columns"
      :data="setlists.data?.setlists"
      :error="setlists.isError"
      :row-click="async (row) => await navigateTo(`/setlists/${row.id}`)"
      :style-row="
        (row) => {
          if (!row.service_date) return []
          const rowDate = asDate(row.service_date)
          const sunday = asDate(nextSunday())
          if (rowDate > sunday) return ['text-gray-500', 'italic']
          if (rowDate > new Date()) return ['font-medium']
          return []
        }
      "
    >
      <template #service-date="{ row }">
        <NuxtLink :to="`/setlists/${row.id}`" class="hover:underline">
          {{ localdate(row.service_date) }}
        </NuxtLink>
      </template>
      <template #leader="{ row }">
        {{ row.leader_name }}
      </template>
      <template #title="{ row }">
        {{ row.title }}
      </template>
      <template #team="{ row }">
        <span v-for="name in row.participants" :key="name" class="spn-tag">
          {{ name }}
        </span>
      </template>
      <template #tags="{ row }">
        <span v-for="tag in row.tags" :key="tag" class="spn-tag">{{ tag }}</span>
      </template>
      <template #recording="{ row }">
        <Icon
          v-if="row.recording"
          :name="
            row.recording === 'uploaded'
              ? 'solar-record-circle-line-duotone'
              : 'solar:record-circle-bold'
          "
          class="text-blue-700 text-2xl"
        />
      </template>
    </MtTable>
  </div>
</template>

<script setup lang="ts">
import { useSetlistlistStore } from "@/stores/setlists"
import { useUserStore } from "@/stores/users"
import { localdate, asDate, nextSunday } from "@/utils"

import type { TableColumn } from "@/types/mt"

const setlists = useSetlistlistStore()
const user = useUserStore()

const { canLead } = useRole()

const allColumns: TableColumn[] = [
  { name: "service-date", title: "Service Date" },
  { name: "leader", title: "Leader" },
  { name: "title", title: "Title", active: window.innerWidth > 400 },
  { name: "team", title: "Participants", active: window.innerWidth > 500 },
  { name: "tags", title: "Tags", active: window.innerWidth > 800 },
  {
    name: "recording",
    title: window.innerWidth > 1024 ? "Recording" : "Rec",
    active: window.innerWidth > 800,
  },
]

const columns = computed(() => allColumns.filter((c) => c.active ?? true))
</script>

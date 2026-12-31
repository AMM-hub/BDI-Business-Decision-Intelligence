<template>
  <section
    class="flex flex-col overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-[0_4px_24px_-8px_rgba(15,23,42,0.08)]"
    :class="fullHeight ? 'h-full rounded-none border-0 shadow-none' : ''"
  >
    <!-- Executive Dark AI Header -->
    <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 px-5 py-3.5 text-white">
      <div class="flex items-center gap-3 min-w-0">
        <div class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-indigo-400/30 bg-indigo-500/20 text-indigo-200">
          <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
            <path stroke-linecap="round" stroke-linejoin="round" d="M9.813 15.904L9 18.75l-.813-2.846a4.5 4.5 0 00-3.09-3.09L2.25 12l2.846-.813a4.5 4.5 0 003.09-3.09L9 5.25l.813 2.846a4.5 4.5 0 003.09 3.09L15.75 12l-2.846.813a4.5 4.5 0 00-3.09 3.09zM18.259 8.715L18 9.75l-.259-1.035a3.375 3.375 0 00-2.455-2.456L14.25 6l1.036-.259a3.375 3.375 0 002.455-2.456L18 2.25l.259 1.035a3.375 3.375 0 002.456 2.456L21.75 6l-1.035.259a3.375 3.375 0 00-2.456 2.456z" />
          </svg>
        </div>
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <h2 class="text-sm font-semibold tracking-tight text-white">
              {{ title || 'BDI Case Analyst' }}
            </h2>
            <span
              class="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold"
              :class="liveLlmEnabled
                ? 'border-emerald-400/30 bg-emerald-500/15 text-emerald-300'
                : 'border-amber-400/30 bg-amber-500/15 text-amber-200'"
            >
              <span class="h-1.5 w-1.5 rounded-full" :class="liveLlmEnabled ? 'bg-emerald-400' : 'bg-amber-300'" />
              {{ liveLlmEnabled ? 'Live LLM · Postgres Grounded' : 'Keyword-Based Q&A (Offline)' }}
            </span>
            <span class="rounded border border-slate-700 bg-slate-800/80 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-200">
              {{ scenarioId }}<template v-if="departmentScope"> · {{ departmentScope }}</template>
            </span>
          </div>
          <p class="mt-0.5 truncate text-[11px] text-slate-300">
            {{ subtitle || 'Ask questions about root causes, rep fairness, campaigns, competitors, or boardroom actions.' }}
          </p>
        </div>
      </div>

      <div class="flex items-center gap-2">
        <button
          v-if="messages.length"
          type="button"
          class="rounded-md border border-slate-700 bg-slate-800/80 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition hover:bg-slate-700"
          @click="clearThread"
        >
          Clear
        </button>
        <slot name="header-actions" />
      </div>
    </div>

    <!-- Conversation Thread -->
    <div
      ref="scrollBox"
      class="flex-1 space-y-4 overflow-y-auto bg-slate-50/70 px-5 py-4"
      :class="fullHeight ? '' : (compact ? 'max-h-[360px] min-h-[160px]' : 'max-h-[500px] min-h-[220px]')"
    >
      <!-- Empty Welcome State with Tailored Quick Prompts -->
      <div v-if="!messages.length" class="space-y-3">
        <div class="rounded-xl border border-dashed border-slate-300 bg-white/90 p-4">
          <p class="text-xs font-medium text-slate-700">
            Ask anything about <strong class="font-semibold text-slate-900">{{ scenarioId }}</strong><template v-if="departmentScope"> ({{ departmentScope }})</template>. Every metric comes from deterministic SQL and every cited record ID is verified live against PostgreSQL.
          </p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button
              v-for="prompt in starterPrompts"
              :key="prompt"
              type="button"
              class="rounded-full border border-indigo-200/80 bg-indigo-50/60 px-3 py-1.5 text-left text-[11.5px] font-medium text-indigo-900 transition hover:border-indigo-400 hover:bg-indigo-100"
              @click="submitQuestion(prompt)"
            >
              {{ prompt }}
            </button>
          </div>
        </div>
      </div>

      <!-- Messages -->
      <template v-else>
        <div
          v-for="msg in messages"
          :key="msg.id"
          class="flex"
          :class="msg.role === 'user' ? 'justify-end' : 'justify-start'"
        >
          <!-- Scenario Divider -->
          <div v-if="msg.role === 'system'" class="my-1 w-full text-center">
            <span class="rounded-full border border-slate-200 bg-white px-3 py-0.5 font-mono text-[10px] font-medium text-slate-500">
              {{ msg.content }}
            </span>
          </div>

          <!-- User Prompt Bubble -->
          <div
            v-else-if="msg.role === 'user'"
            class="max-w-[85%] rounded-2xl rounded-br-sm bg-slate-900 px-4 py-2.5 text-xs leading-relaxed text-white shadow-sm"
          >
            {{ msg.content }}
          </div>

          <!-- Grounded AI Analyst Card -->
          <article
            v-else
            class="w-full max-w-[96%] rounded-2xl rounded-bl-sm border border-slate-200/90 border-l-[3px] bg-white p-4 shadow-sm"
            :class="tierBorder(msg.data?.evidence_tier)"
          >
            <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="rounded border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide" :class="tierBadge(msg.data?.evidence_tier)">
                  {{ formatTierLabel(msg.data?.evidence_tier) }}
                </span>
                <span
                  v-if="msg.data?.verified_postgres"
                  class="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-800"
                >
                  ✓ Postgres Verified
                </span>
                <span class="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-slate-500">
                  {{ msg.data?.provider_used }} · {{ msg.data?.model_used }}
                </span>
              </div>
              <span class="font-mono text-[10px] text-slate-400">{{ msg.data?.scenario_id }}</span>
            </div>

            <!-- Safe Structured Rich Text -->
            <div class="space-y-1.5 text-xs leading-relaxed text-slate-700">
              <template v-for="(block, bIdx) in parseBlocks(msg.content)" :key="bIdx">
                <ul v-if="block.type === 'list'" class="list-disc space-y-1 pl-4">
                  <li v-for="(item, iIdx) in block.items" :key="iIdx">
                    <template v-for="(tok, tIdx) in tokenizeInline(item)" :key="tIdx">
                      <strong v-if="tok.kind === 'bold'" class="font-semibold text-slate-900">{{ tok.text }}</strong>
                      <code v-else-if="tok.kind === 'code'" class="rounded bg-slate-100 px-1 py-0.5 font-mono text-[10.5px] text-slate-800">{{ tok.text }}</code>
                      <span v-else>{{ tok.text }}</span>
                    </template>
                  </li>
                </ul>
                <p v-else>
                  <template v-for="(tok, tIdx) in tokenizeInline(block.text)" :key="tIdx">
                    <strong v-if="tok.kind === 'bold'" class="font-semibold text-slate-900">{{ tok.text }}</strong>
                    <code v-else-if="tok.kind === 'code'" class="rounded bg-slate-100 px-1 py-0.5 font-mono text-[10.5px] text-slate-800">{{ tok.text }}</code>
                    <span v-else>{{ tok.text }}</span>
                  </template>
                </p>
              </template>
            </div>

            <!-- Metric Proof Strip -->
            <div v-if="msg.data?.cited_metrics?.length" class="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <div
                v-for="m in msg.data.cited_metrics"
                :key="m.label"
                class="rounded-lg border border-slate-200 bg-slate-50/90 px-2.5 py-2 tabular-nums"
              >
                <p class="truncate text-[10px] font-semibold uppercase tracking-wide text-slate-500">{{ m.label }}</p>
                <p class="mt-0.5 text-xs font-bold text-slate-900">{{ m.current }}</p>
                <p class="text-[10px] text-slate-500">
                  vs {{ m.baseline }} · <span class="font-semibold text-slate-700">{{ m.delta }}</span>
                  <span v-if="m.stat" class="font-mono text-slate-500"> ({{ m.stat }})</span>
                </p>
              </div>
            </div>

            <!-- Clickable PostgreSQL Record Chips -->
            <div v-if="msg.data?.cited_records?.length" class="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-2.5">
              <span class="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Evidence:</span>
              <button
                v-for="ref in msg.data.cited_records"
                :key="ref.table"
                type="button"
                class="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 py-1 font-mono text-[10.5px] font-semibold text-slate-800 transition hover:border-slate-900 hover:bg-slate-900 hover:text-white"
                @click="inspectRef(ref, msg.data)"
              >
                <span>{{ ref.table }} ({{ ref.ids.length }})</span>
                <span aria-hidden="true">→</span>
              </button>
            </div>

            <!-- One-Tap Follow-Up Prompts -->
            <div v-if="msg.data?.follow_up_prompts?.length" class="mt-2.5 flex flex-wrap gap-1.5">
              <button
                v-for="fp in msg.data.follow_up_prompts"
                :key="fp"
                type="button"
                class="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[10.5px] font-medium text-slate-600 transition hover:border-indigo-300 hover:bg-indigo-50 hover:text-indigo-900"
                @click="submitQuestion(fp)"
              >
                ↳ {{ fp }}
              </button>
            </div>
          </article>
        </div>

        <!-- Thinking Indicator -->
        <div v-if="sending" class="flex justify-start">
          <div class="inline-flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600 shadow-sm">
            <span class="inline-flex gap-1">
              <span class="h-1.5 w-1.5 animate-bounce rounded-full bg-indigo-500 [animation-delay:-0.2s]" />
              <span class="h-1.5 w-1.5 animate-bounce rounded-full bg-indigo-500 [animation-delay:-0.1s]" />
              <span class="h-1.5 w-1.5 animate-bounce rounded-full bg-indigo-500" />
            </span>
            <span>Querying PostgreSQL evidence &amp; verifying citations…</span>
          </div>
        </div>
      </template>
    </div>

    <!-- Error Notice -->
    <div v-if="errorMsg" class="border-t border-rose-200 bg-rose-50 px-5 py-2 text-xs text-rose-800">
      {{ errorMsg }}
    </div>

    <!-- Composer Text Area -->
    <form class="border-t border-slate-200 bg-white p-3.5" @submit.prevent="submitQuestion(draftText)">
      <div class="flex items-end gap-2.5 rounded-xl border border-slate-300 bg-slate-50/60 p-2 transition focus-within:border-indigo-500 focus-within:bg-white focus-within:ring-2 focus-within:ring-indigo-100">
        <textarea
          v-model="draftText"
          :rows="compact ? 2 : 2"
          :placeholder="`Ask AI about ${scenarioId}${departmentScope ? ` (${departmentScope})` : ''} — e.g., why did metrics move, rejected news, or counter-strategy…`"
          class="max-h-32 flex-1 resize-none bg-transparent px-2 py-1 text-xs leading-relaxed text-slate-900 placeholder:text-slate-400 focus:outline-none"
          @keydown.enter.exact.prevent="submitQuestion(draftText)"
        />
        <button
          type="submit"
          :disabled="sending || !draftText.trim()"
          class="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-600 disabled:opacity-40 disabled:hover:bg-slate-900"
        >
          <span>Ask AI</span>
          <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
            <path stroke-linecap="round" stroke-linejoin="round" d="M6 12L3.269 3.126A59.768 59.768 0 0121.485 12 59.77 59.77 0 013.27 20.876L5.999 12zm0 0h7.5" />
          </svg>
        </button>
      </div>
      <div class="mt-1.5 flex items-center justify-between px-1 text-[10.5px] text-slate-400">
        <span>Press <kbd class="rounded border border-slate-200 bg-slate-100 px-1 py-0.5 font-mono text-[9.5px] text-slate-600">Enter</kbd> to send · <kbd class="rounded border border-slate-200 bg-slate-100 px-1 py-0.5 font-mono text-[9.5px] text-slate-600">Shift+Enter</kbd> for newline</span>
        <span>Zero AI arithmetic · verified IDs only</span>
      </div>
    </form>
  </section>
</template>

<script setup lang="ts">
interface ThreadMsg {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  data?: any
}

const props = withDefaults(defineProps<{
  scenarioId: string
  departmentScope?: string | null
  compact?: boolean
  fullHeight?: boolean
  title?: string
  subtitle?: string
}>(), {
  departmentScope: null,
  compact: false,
  fullHeight: false,
  title: '',
  subtitle: '',
})

const { askCaseAi, openEvidenceDrawer, getSuggestedPrompts, askPendingPrompt, liveLlmEnabled } = useBdiApi()

const draftText = ref('')
const sending = ref(false)
const errorMsg = ref('')
const messages = ref<ThreadMsg[]>([])
const scrollBox = ref<HTMLElement | null>(null)
let msgSeq = 0

const starterPrompts = computed(() => getSuggestedPrompts(props.scenarioId, props.departmentScope))

const scrollToBottom = async () => {
  await nextTick()
  if (scrollBox.value) {
    scrollBox.value.scrollTop = scrollBox.value.scrollHeight
  }
}

const clearThread = () => {
  messages.value = []
  errorMsg.value = ''
}

const submitQuestion = async (raw: string) => {
  const q = raw.trim()
  if (!q || sending.value) return
  errorMsg.value = ''
  draftText.value = ''

  const history = messages.value
    .filter(m => m.role === 'user' || m.role === 'assistant')
    .slice(-6)
    .map(m => ({ role: m.role as 'user' | 'assistant', content: m.content }))

  messages.value.push({ id: `u-${++msgSeq}`, role: 'user', content: q })
  await scrollToBottom()

  sending.value = true
  try {
    const res = await askCaseAi(props.scenarioId, {
      question: q,
      department_scope: props.departmentScope,
      history,
    })
    messages.value.push({
      id: `a-${++msgSeq}`,
      role: 'assistant',
      content: res.answer,
      data: res,
    })
  } catch (e: any) {
    errorMsg.value = e?.data?.detail || e?.message || 'Unable to query the AI Case Analyst endpoint.'
  } finally {
    sending.value = false
    await scrollToBottom()
  }
}

const inspectRef = (refObj: { table: string; ids: string[] }, data: any) => {
  openEvidenceDrawer(
    {
      evidence_tier: data?.evidence_tier === 'normal_seasonality' ? 'unknown' : 'confirmed_cause',
      root_cause_code: `${data?.scenario_id || props.scenarioId} Case Analyst Citation`,
      statement: `PostgreSQL records cited in response to: "${data?.question || ''}"`,
      metric_citations: [],
      record_citations: [{ table: refObj.table, ids: refObj.ids, sample_count: refObj.ids.length }],
    },
    `Case Evidence — ${refObj.table} (${props.scenarioId})`,
  )
}

watch(
  () => props.scenarioId,
  (nextId, prevId) => {
    if (prevId && nextId !== prevId && messages.value.length) {
      messages.value.push({
        id: `s-${++msgSeq}`,
        role: 'system',
        content: `Switched context to ${nextId}`,
      })
      scrollToBottom()
    }
  },
)

watch(
  () => askPendingPrompt.value,
  (prompt) => {
    if (props.fullHeight && prompt) {
      askPendingPrompt.value = ''
      submitQuestion(prompt)
    }
  },
  { immediate: true },
)

const tierBadge = (tier?: string) => {
  if (tier === 'confirmed_cause') return 'border-rose-200 bg-rose-50 text-rose-800'
  if (tier === 'normal_seasonality') return 'border-emerald-200 bg-emerald-50 text-emerald-800'
  if (tier === 'contributing_factor') return 'border-amber-200 bg-amber-50 text-amber-800'
  if (tier === 'out_of_scope') return 'border-slate-300 bg-slate-100 text-slate-700'
  return 'border-indigo-200 bg-indigo-50 text-indigo-800'
}

const tierBorder = (tier?: string) => {
  if (tier === 'confirmed_cause') return 'border-l-rose-500'
  if (tier === 'normal_seasonality') return 'border-l-emerald-500'
  if (tier === 'contributing_factor') return 'border-l-amber-500'
  if (tier === 'out_of_scope') return 'border-l-slate-400'
  return 'border-l-indigo-500'
}

const formatTierLabel = (tier?: string) => {
  if (tier === 'confirmed_cause') return 'Confirmed Cause'
  if (tier === 'normal_seasonality') return 'Normal Seasonality'
  if (tier === 'contributing_factor') return 'Contributing Factor'
  if (tier === 'out_of_scope') return 'Out of Scope'
  return 'Diagnostic Context'
}

// Safe lightweight Markdown block/inline parser (zero v-html / zero XSS).
const parseBlocks = (text: string) => {
  const blocks: Array<{ type: 'p'; text: string } | { type: 'list'; items: string[] }> = []
  let listBuf: string[] = []
  const flushList = () => {
    if (listBuf.length) {
      blocks.push({ type: 'list', items: listBuf })
      listBuf = []
    }
  }
  for (const rawLine of (text || '').split('\n')) {
    const line = rawLine.trim()
    if (!line) {
      flushList()
      continue
    }
    if (line.startsWith('- ') || line.startsWith('* ')) {
      listBuf.push(line.slice(2))
    } else {
      flushList()
      blocks.push({ type: 'p', text: line })
    }
  }
  flushList()
  return blocks
}

const tokenizeInline = (text: string) => {
  const tokens: Array<{ kind: 'text' | 'bold' | 'code'; text: string }> = []
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g
  let last = 0
  let match: RegExpExecArray | null
  while ((match = re.exec(text)) !== null) {
    if (match.index > last) {
      tokens.push({ kind: 'text', text: text.slice(last, match.index) })
    }
    const raw = match[0]
    if (raw.startsWith('**')) {
      tokens.push({ kind: 'bold', text: raw.slice(2, -2) })
    } else {
      tokens.push({ kind: 'code', text: raw.slice(1, -1) })
    }
    last = re.lastIndex
  }
  if (last < text.length) {
    tokens.push({ kind: 'text', text: text.slice(last) })
  }
  return tokens
}
</script>

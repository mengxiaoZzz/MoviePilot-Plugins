<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'

const props = defineProps({
  api: {
    type: Object,
    default: () => ({}),
  },
  pluginId: {
    type: String,
    default: 'MediaTitleLock',
  },
})

const emit = defineEmits(['close'])
const frontendVersion = '1.0.12'
const frontendRevision = '20261207-ui-filters'

const sourceItems = [
  { title: 'TMDB', value: 'themoviedb' },
  { title: '豆瓣', value: 'douban' },
  { title: 'Bangumi', value: 'bangumi' },
  { title: 'AniList', value: 'anilist' },
]

const originItems = [
  { title: '首次下载', value: 'download' },
  { title: '首次整理', value: 'automatic' },
  { title: '人工维护', value: 'manual' },
  { title: '历史导入', value: 'emby' },
]

const sourceLabelMap = {
  themoviedb: 'TMDB',
  douban: '豆瓣',
  bangumi: 'Bangumi',
  anilist: 'AniList',
}

const headers = [
  { title: '媒体身份', key: 'identity', sortable: false },
  { title: '固定标题', key: 'canonical_title' },
  { title: '年份', key: 'year' },
  { title: '分类', key: 'category' },
  { title: '来源', key: 'origin_text' },
  { title: '更新时间', key: 'updated_at' },
  { title: '操作', key: 'actions', sortable: false },
].map(header => ({ ...header, sortable: false }))

const enabled = ref(false)
const savedEnabled = ref(false)
const configDirty = computed(() => versionChecked.value && enabled.value !== savedEnabled.value)
const bindings = ref([])
const categories = ref([])
const total = ref(0)
const listLoading = ref(false)
const refreshing = ref(false)
const loading = computed(() => listLoading.value || refreshing.value)
const savingConfig = ref(false)
const submitting = ref(false)
const bindingDialog = ref(false)
const deleteDialog = ref(false)
const deletingItem = ref(null)
const editing = ref(false)
const formError = ref('')
const page = ref(1)
const itemsPerPage = ref(25)
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / itemsPerPage.value)))
const rangeStart = computed(() => (total.value === 0 ? 0 : (page.value - 1) * itemsPerPage.value + 1))
const rangeEnd = computed(() => Math.min(total.value, (page.value - 1) * itemsPerPage.value + bindings.value.length))
const backendVersion = ref('')
const backendRevision = ref('')
const versionChecked = ref(false)
const versionWarning = computed(() => {
  if (!versionChecked.value) return ''
  if (!backendVersion.value || !backendRevision.value) return '后端未提供完整版本信息，无法核对；请确认插件后端已更新。'
  if (backendVersion.value !== frontendVersion || backendRevision.value !== frontendRevision) {
    return '前后端版本或界面构建不一致，请更新插件、重启 MP 并强制刷新浏览器。'
  }
  return ''
})
const categoryError = ref('')
const diagnosticsOpen = ref(false)
const diagnosticsLoading = ref(false)
const diagnosticsError = ref('')
const diagnostics = ref({ items: [], last_applied_at: '' })
const categoryScopeText = computed(() => diagnostics.value.category_scope === 'downloads_and_transfers'
  ? '新下载及整理入库前应用有效绑定分类；失效或读取失败时沿用识别分类。不移动已入库文件，不改写已冻结的整理计划。'
  : '整理前置适配未启用，目前仅新下载任务可固定分类；请检查插件启用状态和诊断错误。')
const notice = reactive({ text: '', type: 'info' })
const form = reactive({
  media_source: 'themoviedb',
  media_id: '',
  canonical_title: '',
  canonical_year: '',
  media_category: '',
})
const filters = reactive({
  tmdbid: '',
  title: '',
  category: '',
  origin: '',
  no_chinese: false,
  no_year: false,
})
const appliedFilters = reactive({
  tmdbid: '',
  title: '',
  category: '',
  origin: '',
  no_chinese: false,
  no_year: false,
})
const categoryFilterItems = computed(() => [
  ...categories.value.map(item => ({ title: item, value: item })),
  { title: '待补充（无分类）', value: '__empty__' },
])
const hasActiveFilters = computed(() => Boolean(
  appliedFilters.tmdbid
  || appliedFilters.title
  || appliedFilters.category
  || appliedFilters.origin
  || appliedFilters.no_chinese
  || appliedFilters.no_year,
))
const hasFilterInput = computed(() => Boolean(
  String(filters.tmdbid || '').trim()
  || String(filters.title || '').trim()
  || String(filters.category || '').trim()
  || String(filters.origin || '').trim()
  || filters.no_chinese
  || filters.no_year,
))

let noticeTimer
let bindingsRequestId = 0
const pluginBase = computed(() => `plugin/${props.pluginId || 'MediaTitleLock'}`)

function unwrapResponse(response) {
  if (response && typeof response === 'object' && 'success' in response) return response
  if (response?.data && typeof response.data === 'object' && 'success' in response.data) return response.data
  return response
}

function showMessage(text, type = 'info') {
  clearTimeout(noticeTimer)
  notice.text = text
  notice.type = type
  noticeTimer = setTimeout(() => {
    if (notice.text === text) notice.text = ''
  }, 4000)
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString('zh-CN')
}

function sourceLabel(source) {
  return sourceLabelMap[source] || source || '-'
}

function sourceClass(source) {
  if (source === 'themoviedb') return 'mtl-source--tmdb'
  if (source === 'douban') return 'mtl-source--douban'
  if (source === 'bangumi') return 'mtl-source--bangumi'
  if (source === 'anilist') return 'mtl-source--anilist'
  return 'mtl-source--default'
}

function originText(origin) {
  return {
    download: '首次下载',
    automatic: '首次整理',
    manual: '人工维护',
    emby: '历史导入',
  }[origin] || origin || '-'
}

function originIcon(origin) {
  return {
    download: 'mdi-download-outline',
    automatic: 'mdi-auto-fix',
    manual: 'mdi-account-edit-outline',
    emby: 'mdi-database-import-outline',
  }[origin] || 'mdi-tag-outline'
}

function originClass(origin) {
  if (origin === 'download') return 'mtl-origin--download'
  if (origin === 'automatic') return 'mtl-origin--automatic'
  if (origin === 'manual') return 'mtl-origin--manual'
  if (origin === 'emby') return 'mtl-origin--emby'
  return 'mtl-origin--default'
}

function categoryFilterLabel(value) {
  return value === '__empty__' ? '待补充（无分类）' : value
}

function categoryChipColor(status) {
  if (status === 'valid') return 'primary'
  if (status === 'invalid') return 'warning'
  return 'secondary'
}

function categoryIcon(status) {
  if (status === 'valid') return 'mdi-folder-outline'
  if (status === 'invalid') return 'mdi-alert-circle-outline'
  return 'mdi-help-circle-outline'
}

function normalizeRow(item) {
  return item?.raw || item || {}
}

function resetBindingForm() {
  formError.value = ''
  form.media_source = 'themoviedb'
  form.media_id = ''
  form.canonical_title = ''
  form.canonical_year = ''
  form.media_category = ''
}

function addBinding() {
  resetBindingForm()
  editing.value = false
  bindingDialog.value = true
}

async function loadConfig() {
  const result = unwrapResponse(await props.api.get(`${pluginBase.value}/config`))
  if (!result?.success) throw new Error(result?.message || '配置加载失败')
  enabled.value = Boolean(result.data?.enabled)
  savedEnabled.value = enabled.value
  backendVersion.value = result.data?.backend_version || ''
  backendRevision.value = result.data?.ui_revision || ''
  versionChecked.value = true
}

async function loadBindings(targetPage = page.value, search = appliedFilters, pageSize = itemsPerPage.value) {
  const requestId = ++bindingsRequestId
  listLoading.value = true
  const query = new URLSearchParams()
  const tmdbid = String(search.tmdbid || '').trim()
  const title = String(search.title || '').trim()
  const category = String(search.category || '').trim()
  const origin = String(search.origin || '').trim()
  const noChinese = Boolean(search.no_chinese)
  const noYear = Boolean(search.no_year)
  query.set('page', targetPage)
  query.set('page_size', pageSize)
  if (tmdbid) query.set('tmdbid', tmdbid)
  if (title) query.set('title', title)
  if (category) query.set('category', category)
  if (origin) query.set('origin', origin)
  if (noChinese) query.set('no_chinese', 'true')
  if (noYear) query.set('no_year', 'true')
  try {
    const result = unwrapResponse(await props.api.get(`${pluginBase.value}/bindings?${query}`))
    if (requestId !== bindingsRequestId) return
    if (!result?.success) throw new Error(result?.message || '绑定列表加载失败')
    if (!result.data?.page || !result.data?.page_size) throw new Error('后端尚不支持按页查询，请更新插件后端后重试')
    bindings.value = (result.data.items || []).map(item => ({
      ...item,
      identity: `${item.media_source} / ${item.media_id}`,
      year: item.canonical_year || '-',
      category: item.media_category || '待补充',
      origin_text: originText(item.origin),
    }))
    total.value = Number(result.data.total || 0)
    page.value = Number(result.data.page)
    itemsPerPage.value = Number(result.data.page_size)
    categoryError.value = result.data.category_error || ''
    Object.assign(appliedFilters, {
      tmdbid,
      title,
      category,
      origin,
      no_chinese: noChinese,
      no_year: noYear,
    })
  } catch (error) {
    if (requestId === bindingsRequestId) throw error
  } finally {
    if (requestId === bindingsRequestId) listLoading.value = false
  }
}

async function changePage(targetPage) {
  try {
    await loadBindings(targetPage)
  } catch (error) {
    showMessage(error?.message || '翻页失败，请重试', 'error')
  }
}

async function changePageSize(size) {
  try {
    await loadBindings(1, appliedFilters, size)
  } catch (error) {
    showMessage(error?.message || '切换每页条数失败', 'error')
  }
}

async function loadCategories() {
  const result = unwrapResponse(await props.api.get(`${pluginBase.value}/categories`))
  if (!result?.success) throw new Error(result?.message || '分类加载失败')
  categories.value = result.data?.items || []
}

async function refreshPage() {
  refreshing.value = true
  try {
    await Promise.all([loadConfig(), loadCategories(), loadBindings(), ...(diagnosticsOpen.value ? [loadDiagnostics()] : [])])
  } catch (error) {
    showMessage(error?.message || '页面加载失败', 'error')
  } finally {
    refreshing.value = false
  }
}

async function applyFilters() {
  try {
    await loadBindings(1, filters)
  } catch (error) {
    showMessage(error?.message || '筛选失败', 'error')
  }
}

async function removeFilter(field) {
  filters[field] = (field === 'no_chinese' || field === 'no_year') ? false : ''
  await applyFilters()
}

async function toggleQuickFilter(field) {
  filters[field] = !filters[field]
  await applyFilters()
}

async function loadDiagnostics() {
  diagnosticsLoading.value = true
  diagnosticsError.value = ''
  try {
    const result = unwrapResponse(await props.api.get(`${pluginBase.value}/diagnostics`))
    if (!result?.success) throw new Error(result?.message || '诊断加载失败')
    diagnostics.value = result.data || { items: [] }
  } catch (error) {
    diagnosticsError.value = error?.message || '诊断加载失败'
  } finally {
    diagnosticsLoading.value = false
  }
}

async function toggleDiagnostics() {
  diagnosticsOpen.value = !diagnosticsOpen.value
  if (diagnosticsOpen.value) await loadDiagnostics()
}

function stageText(stage) {
  return { download: '下载分类', download_binding: '下载绑定', transfer_category: '整理分类', rename: '标题渲染', transfer: '文件整理' }[stage] || stage
}

function categoryProviderText(source) {
  return {
    v2_media_chain: 'MP V2 MediaChain',
    v3_sdk: 'MP V3 分类 SDK',
    v3_resolver: 'MP V3 分类解析器',
    v3_policy_fallback: 'MP V3 策略兜底',
    unavailable: '读取异常',
    unknown: '尚未检测',
  }[source] || source || '尚未检测'
}

function categoryProviderColor(source) {
  if (source === 'v3_sdk' || source === 'v2_media_chain') return 'success'
  if (source === 'v3_resolver' || source === 'v3_policy_fallback') return 'info'
  if (source === 'unavailable') return 'error'
  return 'secondary'
}

function statusColor(status) {
  return { applied: 'primary', success: 'success', fallback: 'warning', failed: 'error', error: 'error' }[status] || 'secondary'
}

async function clearFilters() {
  filters.tmdbid = ''
  filters.title = ''
  filters.category = ''
  filters.origin = ''
  filters.no_chinese = false
  filters.no_year = false
  await applyFilters()
}

async function saveConfig() {
  savingConfig.value = true
  try {
    const result = unwrapResponse(
      await props.api.post(`${pluginBase.value}/config`, { enabled: enabled.value }),
    )
    if (!result?.success) throw new Error(result?.message || '配置保存失败')
    enabled.value = Boolean(result.data?.enabled)
    savedEnabled.value = enabled.value
    showMessage(result.message || '配置已保存', 'success')
  } catch (error) {
    showMessage(error?.message || '配置保存失败', 'error')
  } finally {
    savingConfig.value = false
  }
}

async function submitBinding() {
  formError.value = ''
  const mediaId = String(form.media_id || '').trim()
  const canonicalTitle = String(form.canonical_title || '').trim()
  const mediaCategory = String(form.media_category || '').trim()
  if (!mediaId) {
    formError.value = '来源内 ID 不能为空'
    return
  }
  if (!canonicalTitle) {
    formError.value = '固定标题不能为空'
    return
  }
  if (!mediaCategory) {
    formError.value = '分类不能为空'
    return
  }

  submitting.value = true
  try {
    const payload = {
      media_source: form.media_source,
      media_id: mediaId,
      canonical_title: canonicalTitle,
      canonical_year: String(form.canonical_year || '').trim(),
      media_category: mediaCategory,
    }
    const result = unwrapResponse(await props.api.post(`${pluginBase.value}/bindings`, payload))
    if (!result?.success) throw new Error(result?.message || '操作失败')
    bindingDialog.value = false
    resetBindingForm()
    showMessage(result.message || '标题绑定已保存', 'success')
    try {
      await loadBindings()
    } catch (error) {
      showMessage('绑定已保存，列表刷新失败，请点击刷新重试', 'warning')
    }
  } catch (error) {
    formError.value = error?.message || '保存失败'
  } finally {
    submitting.value = false
  }
}

function editBinding(item) {
  const row = normalizeRow(item)
  formError.value = ''
  editing.value = true
  form.media_source = row.media_source || 'themoviedb'
  form.media_id = row.media_id || ''
  form.canonical_title = row.canonical_title || ''
  form.canonical_year = row.canonical_year || ''
  form.media_category = row.media_category || ''
  bindingDialog.value = true
}

function deleteBinding(item) {
  deletingItem.value = normalizeRow(item)
  deleteDialog.value = true
}

function closeDeleteDialog() {
  if (submitting.value) return
  deleteDialog.value = false
  deletingItem.value = null
}

async function confirmDeleteBinding() {
  const row = deletingItem.value
  if (!row) return
  submitting.value = true
  try {
    const result = unwrapResponse(
      await props.api.post(`${pluginBase.value}/bindings/delete`, {
        media_source: row.media_source,
        media_id: row.media_id,
      }),
    )
    if (!result?.success) throw new Error(result?.message || '删除失败')
    deleteDialog.value = false
    deletingItem.value = null
    await loadBindings()
    showMessage(result.message || '标题绑定已删除', 'success')
  } catch (error) {
    showMessage(error?.message || '删除失败', 'error')
  } finally {
    submitting.value = false
  }
}

onMounted(refreshPage)
onBeforeUnmount(() => clearTimeout(noticeTimer))
</script>

<template>
  <div class="mtl-page">
    <!-- Header Bar -->
    <div class="mtl-header">
      <div class="mtl-header-left">
        <div class="mtl-brand-icon">
          <VIcon icon="mdi-lock-outline" color="primary" size="20" />
        </div>
        <div class="mtl-brand-meta">
          <div class="mtl-brand-title-row">
            <h2 class="mtl-brand-title">媒体标题固定</h2>
            <span
              class="mtl-status-pill"
              :class="savedEnabled ? 'mtl-status-pill--active' : 'mtl-status-pill--idle'"
            >
              <span class="mtl-status-dot" />
              {{ savedEnabled ? '运行中' : '已停用' }}
            </span>
            <span class="mtl-version-tag" :class="{ 'mtl-version-tag--warn': Boolean(versionWarning) }">
              v{{ frontendVersion }}
            </span>
          </div>
          <div class="mtl-brand-subtitle">下载接收后自动建档，整理前沿用固定标题与分类，避免元数据变动产生重复目录</div>
        </div>
      </div>
      <div class="mtl-header-actions">
        <VBtn
          :variant="diagnosticsOpen ? 'tonal' : 'text'"
          :color="diagnosticsOpen ? 'primary' : undefined"
          size="small"
          rounded="lg"
          prepend-icon="mdi-information-outline"
          :aria-expanded="diagnosticsOpen"
          @click="toggleDiagnostics"
        >
          {{ diagnosticsOpen ? '收起诊断' : '运行诊断' }}
        </VBtn>
        <VBtn
          icon="mdi-refresh"
          variant="text"
          size="small"
          rounded="lg"
          :loading="loading"
          title="刷新"
          aria-label="刷新"
          @click="refreshPage"
        />
        <VBtn
          icon="mdi-close"
          variant="text"
          size="small"
          rounded="lg"
          title="关闭"
          aria-label="关闭"
          @click="emit('close')"
        />
      </div>
    </div>

    <div class="mtl-body">
      <!-- Notifications -->
      <VAlert
        v-if="notice.text"
        :type="notice.type"
        variant="tonal"
        density="compact"
        rounded="lg"
        closable
        class="mb-4"
        @click:close="notice.text = ''"
      >
        {{ notice.text }}
      </VAlert>

      <VAlert
        v-if="versionWarning"
        type="warning"
        variant="tonal"
        density="compact"
        rounded="lg"
        class="mb-4"
      >
        <div class="font-weight-medium">{{ versionWarning }}</div>
        <div class="text-caption mt-1">
          前端 {{ frontendVersion }} ({{ frontendRevision }}) · 后端 {{ backendVersion || '未知' }} ({{ backendRevision || '未知' }})
        </div>
      </VAlert>

      <!-- Overview & Controls Strip -->
      <div class="mtl-overview mb-4">
        <VCard variant="outlined" class="mtl-control-card">
          <div class="mtl-control-inner">
            <div class="mtl-control-copy">
              <div class="mtl-control-heading">
                <VIcon
                  :icon="enabled ? 'mdi-shield-check-outline' : 'mdi-shield-off-outline'"
                  :color="enabled ? 'success' : 'medium-emphasis'"
                  size="18"
                />
                <span class="mtl-section-title">标题与分类固定</span>
                <VChip
                  v-if="configDirty"
                  size="x-small"
                  color="warning"
                  variant="tonal"
                >
                  未保存
                </VChip>
              </div>
              <div class="mtl-control-desc">
                下载器接收任务后自动记录，整理前沿用绑定；手动整理成功后自动补充记录。
              </div>
            </div>
            <div class="mtl-control-actions">
              <div class="mtl-switch-pill">
                <VSwitch
                  v-model="enabled"
                  :label="enabled ? '已启用' : '未启用'"
                  color="success"
                  density="compact"
                  hide-details
                  inset
                />
              </div>
              <VBtn
                color="primary"
                :variant="configDirty ? 'flat' : 'tonal'"
                size="small"
                rounded="lg"
                prepend-icon="mdi-content-save-outline"
                :loading="savingConfig"
                @click="saveConfig"
              >
                保存设置
              </VBtn>
            </div>
          </div>
        </VCard>

        <div class="mtl-stat-group">
          <VCard variant="outlined" class="mtl-stat-card">
            <div class="mtl-stat-icon mtl-stat-icon--primary">
              <VIcon icon="mdi-bookmark-check-outline" color="primary" size="18" />
            </div>
            <div class="mtl-stat-body">
              <div class="mtl-stat-label">{{ hasActiveFilters ? '筛选命中' : '固定绑定' }}</div>
              <div class="mtl-stat-value">{{ formatNumber(total) }}<span class="mtl-stat-unit">条</span></div>
            </div>
          </VCard>

          <VCard variant="outlined" class="mtl-stat-card">
            <div class="mtl-stat-icon" :class="categoryError ? 'mtl-stat-icon--warning' : 'mtl-stat-icon--info'">
              <VIcon
                :icon="categoryError ? 'mdi-folder-alert-outline' : 'mdi-folder-multiple-outline'"
                :color="categoryError ? 'warning' : 'info'"
                size="18"
              />
            </div>
            <div class="mtl-stat-body">
              <div class="mtl-stat-label">可用分类</div>
              <div class="mtl-stat-value">{{ formatNumber(categories.length) }}<span class="mtl-stat-unit">个</span></div>
            </div>
          </VCard>
        </div>
      </div>

      <!-- Collapsible Diagnostics Panel -->
      <VCard v-if="diagnosticsOpen" variant="outlined" class="mtl-card mtl-diagnostics mb-4">
        <div class="mtl-card-header">
          <div class="d-flex align-center ga-2">
            <VIcon icon="mdi-clipboard-pulse-outline" color="primary" size="18" />
            <span class="mtl-section-title">运行诊断</span>
            <VChip size="x-small" variant="tonal" color="secondary">
              最近 {{ diagnostics.items?.length || 0 }} / 100 条
            </VChip>
          </div>
          <div class="d-flex align-center ga-2">
            <VBtn
              variant="tonal"
              size="small"
              rounded="lg"
              prepend-icon="mdi-refresh"
              :loading="diagnosticsLoading"
              @click="loadDiagnostics"
            >
              刷新诊断
            </VBtn>
            <VBtn
              icon="mdi-chevron-up"
              variant="text"
              size="small"
              rounded="lg"
              title="收起诊断"
              aria-label="收起诊断"
              @click="diagnosticsOpen = false"
            />
          </div>
        </div>
        <VDivider />
        <VCardText class="pa-4">
          <div class="mtl-diag-meta-grid mb-3">
            <div class="mtl-diag-meta-item">
              <div class="mtl-diag-meta-label">前端版本</div>
              <div class="mtl-diag-meta-val mtl-mono">{{ frontendVersion }} / {{ frontendRevision }}</div>
            </div>
            <div class="mtl-diag-meta-item">
              <div class="mtl-diag-meta-label">后端版本</div>
              <div class="mtl-diag-meta-val mtl-mono">{{ backendVersion || '未知' }} / {{ backendRevision || '未知' }}</div>
            </div>
            <div class="mtl-diag-meta-item">
              <div class="mtl-diag-meta-label">最近应用（含预览）</div>
              <div class="mtl-diag-meta-val mtl-mono">{{ diagnostics.last_applied_at || '本次运行暂无记录' }}</div>
            </div>
            <div class="mtl-diag-meta-item">
              <div class="mtl-diag-meta-label">分类生效范围</div>
              <div class="mtl-diag-meta-val">
                <VChip
                  size="x-small"
                  variant="tonal"
                  :color="diagnostics.category_scope === 'downloads_and_transfers' ? 'success' : 'warning'"
                >
                  {{ diagnostics.category_scope === 'downloads_and_transfers' ? '下载与整理入库前' : '仅新下载任务' }}
                </VChip>
              </div>
            </div>
            <div class="mtl-diag-meta-item">
              <div class="mtl-diag-meta-label">分类接口来源</div>
              <div class="mtl-diag-meta-val">
                <VChip
                  size="x-small"
                  variant="tonal"
                  :color="categoryProviderColor(diagnostics.category_provider)"
                >
                  {{ categoryProviderText(diagnostics.category_provider) }}
                </VChip>
              </div>
            </div>
          </div>

          <VAlert type="info" variant="tonal" density="compact" rounded="lg" class="mb-3">
            {{ categoryScopeText }}
            文件整理成功不代表 Emby 已识别，本插件不查询 Emby 状态。
          </VAlert>

          <VAlert v-if="diagnosticsError" type="error" variant="tonal" density="compact" rounded="lg" class="mb-3">
            {{ diagnosticsError }}
          </VAlert>

          <div class="text-caption text-medium-emphasis mb-2">
            仅保留本次运行内存中的最近 100 条记录，插件重载后清空；标题渲染记录可能来自预览。
          </div>

          <div class="mtl-diagnostic-list">
            <div v-for="(record, index) in diagnostics.items" :key="index" class="mtl-diagnostic-entry">
              <div class="d-flex align-center flex-wrap ga-2">
                <VChip size="x-small" variant="tonal" :color="statusColor(record.status)">
                  {{ stageText(record.stage) }}
                </VChip>
                <span class="text-caption text-medium-emphasis mtl-mono">{{ record.timestamp }}</span>
                <span v-if="record.media_source || record.media_id" class="mtl-diag-id mtl-mono">
                  {{ record.media_source || '-' }} / {{ record.media_id || '-' }}
                </span>
              </div>
              <div class="text-body-2 mt-1">{{ record.message }}</div>
              <div v-if="record.original_title || record.effective_title" class="mtl-diag-diff text-caption mt-1">
                <span class="text-medium-emphasis">标题：</span>
                <span>{{ record.original_title || '未提供' }}</span>
                <VIcon icon="mdi-arrow-right" size="13" class="mx-1 text-medium-emphasis" />
                <span class="font-weight-medium">{{ record.effective_title || '未提供' }}</span>
              </div>
              <div v-if="record.original_category || record.effective_category" class="mtl-diag-diff text-caption mt-1">
                <span class="text-medium-emphasis">分类：</span>
                <span>{{ record.original_category || '未提供' }}</span>
                <VIcon icon="mdi-arrow-right" size="13" class="mx-1 text-medium-emphasis" />
                <span class="font-weight-medium">{{ record.effective_category || '未识别分类，交由 MP 处理' }}</span>
              </div>
            </div>
            <div v-if="!diagnostics.items?.length" class="mtl-empty-inline">
              <VIcon icon="mdi-text-box-search-outline" size="20" class="me-2 text-medium-emphasis" />
              <span class="text-body-2 text-medium-emphasis">本次运行暂无执行记录</span>
            </div>
          </div>
        </VCardText>
      </VCard>

      <!-- Main Bindings Table Card -->
      <VCard variant="outlined" class="mtl-card mtl-bindings">
        <div class="mtl-card-header">
          <div class="d-flex align-center flex-wrap ga-2">
            <span class="mtl-section-title">标题绑定</span>
            <VChip size="small" variant="tonal" color="primary" class="mtl-mono">
              {{ formatNumber(total) }} 条
            </VChip>
            <VChip
              v-if="appliedFilters.tmdbid"
              size="small"
              variant="tonal"
              color="info"
              closable
              @click:close="removeFilter('tmdbid')"
            >
              TMDB ID: {{ appliedFilters.tmdbid }}
            </VChip>
            <VChip
              v-if="appliedFilters.title"
              size="small"
              variant="tonal"
              color="info"
              closable
              @click:close="removeFilter('title')"
            >
              标题: {{ appliedFilters.title }}
            </VChip>
            <VChip
              v-if="appliedFilters.category"
              size="small"
              variant="tonal"
              color="info"
              closable
              @click:close="removeFilter('category')"
            >
              分类: {{ categoryFilterLabel(appliedFilters.category) }}
            </VChip>
            <VChip
              v-if="appliedFilters.origin"
              size="small"
              variant="tonal"
              color="info"
              closable
              @click:close="removeFilter('origin')"
            >
              来源: {{ originText(appliedFilters.origin) }}
            </VChip>
            <VChip
              v-if="appliedFilters.no_chinese"
              size="small"
              variant="tonal"
              color="warning"
              closable
              @click:close="removeFilter('no_chinese')"
            >
              标题无中文
            </VChip>
            <VChip
              v-if="appliedFilters.no_year"
              size="small"
              variant="tonal"
              color="warning"
              closable
              @click:close="removeFilter('no_year')"
            >
              无年份
            </VChip>
          </div>
          <VBtn
            color="primary"
            variant="flat"
            rounded="lg"
            prepend-icon="mdi-plus"
            :disabled="loading || submitting"
            @click="addBinding"
          >
            新增绑定
          </VBtn>
        </div>

        <!-- Filter Toolbar -->
        <div class="mtl-filters">
          <VRow dense align="center">
            <VCol cols="12" sm="6" md="2">
              <VTextField
                v-model="filters.tmdbid"
                label="TMDB ID"
                placeholder="例如 272947"
                prepend-inner-icon="mdi-pound"
                variant="outlined"
                density="compact"
                rounded="lg"
                clearable
                hide-details
                @keyup.enter="applyFilters"
              />
            </VCol>
            <VCol cols="12" sm="6" md="4">
              <VTextField
                v-model="filters.title"
                label="固定标题"
                placeholder="关键词搜索"
                prepend-inner-icon="mdi-magnify"
                variant="outlined"
                density="compact"
                rounded="lg"
                clearable
                hide-details
                @keyup.enter="applyFilters"
              />
            </VCol>
            <VCol cols="12" sm="6" md="3">
              <VSelect
                v-model="filters.category"
                :items="categoryFilterItems"
                item-title="title"
                item-value="value"
                label="分类"
                placeholder="全部分类"
                prepend-inner-icon="mdi-folder-outline"
                variant="outlined"
                density="compact"
                rounded="lg"
                clearable
                hide-details
                no-data-text="暂无可用分类"
              />
            </VCol>
            <VCol cols="12" sm="6" md="3">
              <VSelect
                v-model="filters.origin"
                :items="originItems"
                item-title="title"
                item-value="value"
                label="来源"
                placeholder="全部来源"
                prepend-inner-icon="mdi-tag-outline"
                variant="outlined"
                density="compact"
                rounded="lg"
                clearable
                hide-details
              />
            </VCol>
          </VRow>

          <div class="mtl-filter-footer">
            <div class="mtl-quick-filters">
              <span class="mtl-quick-label">快捷筛选：</span>
              <button
                type="button"
                class="mtl-quick-chip"
                :class="{ 'mtl-quick-chip--active': filters.no_chinese }"
                :aria-pressed="filters.no_chinese"
                :disabled="loading"
                @click="toggleQuickFilter('no_chinese')"
              >
                <VIcon :icon="filters.no_chinese ? 'mdi-check' : 'mdi-translate-off'" size="14" />
                <span>标题无中文</span>
              </button>
              <button
                type="button"
                class="mtl-quick-chip"
                :class="{ 'mtl-quick-chip--active': filters.no_year }"
                :aria-pressed="filters.no_year"
                :disabled="loading"
                @click="toggleQuickFilter('no_year')"
              >
                <VIcon :icon="filters.no_year ? 'mdi-check' : 'mdi-calendar-remove-outline'" size="14" />
                <span>无年份</span>
              </button>
            </div>

            <div class="mtl-filter-actions">
              <VBtn
                variant="tonal"
                size="small"
                rounded="lg"
                :disabled="loading || (!hasActiveFilters && !hasFilterInput)"
                @click="clearFilters"
              >
                重置
              </VBtn>
              <VBtn
                color="primary"
                variant="flat"
                size="small"
                rounded="lg"
                prepend-icon="mdi-filter-outline"
                :loading="loading"
                @click="applyFilters"
              >
                筛选
              </VBtn>
            </div>
          </div>
        </div>

        <VAlert
          v-if="categoryError"
          type="warning"
          variant="tonal"
          density="compact"
          rounded="lg"
          class="mx-5 my-3"
        >
          {{ categoryError }}
        </VAlert>

        <!-- Non-overlapping Top Loading Strip -->
        <div class="mtl-progress-track" aria-hidden="true">
          <div v-if="loading" class="mtl-progress-bar" />
        </div>

        <!-- Semantic Table with Guaranteed Opaque Sticky Header -->
        <div class="mtl-table-wrap">
          <table class="mtl-table" aria-label="标题绑定列表">
            <thead>
              <tr>
                <th
                  v-for="header in headers"
                  :key="header.key"
                  scope="col"
                  :class="header.key === 'actions' ? 'mtl-col-actions' : `mtl-col-${header.key}`"
                >
                  {{ header.title }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!loading && bindings.length === 0" class="mtl-empty-row">
                <td :colspan="headers.length">
                  <div class="mtl-empty-state">
                    <div class="mtl-empty-icon">
                      <VIcon
                        :icon="hasActiveFilters ? 'mdi-filter-off-outline' : 'mdi-lock-open-variant-outline'"
                        size="28"
                        color="primary"
                      />
                    </div>
                    <div class="mtl-empty-title">
                      {{ hasActiveFilters ? '没有匹配的绑定记录' : '暂无标题绑定记录' }}
                    </div>
                    <div class="mtl-empty-desc">
                      {{
                        hasActiveFilters
                          ? '可以调整 TMDB ID 或标题关键词，或重置筛选查看全部绑定。'
                          : '启用插件后将在下载接收或整理完成时自动建档，也可以手动新增绑定。'
                      }}
                    </div>
                    <div class="d-flex ga-2 mt-3">
                      <VBtn v-if="hasActiveFilters" variant="tonal" color="primary" size="small" rounded="lg" @click="clearFilters">
                        重置筛选
                      </VBtn>
                      <VBtn v-else variant="flat" color="primary" size="small" rounded="lg" prepend-icon="mdi-plus" @click="addBinding">
                        新增绑定
                      </VBtn>
                    </div>
                  </div>
                </td>
              </tr>

              <tr v-else-if="loading && bindings.length === 0" class="mtl-empty-row">
                <td :colspan="headers.length">
                  <div class="mtl-empty-state">
                    <div class="text-body-2 text-medium-emphasis">正在加载绑定记录…</div>
                  </div>
                </td>
              </tr>

              <tr
                v-for="row in bindings"
                v-else
                :key="`${row.media_source}-${row.media_id}`"
                class="mtl-data-row"
              >
                <td class="mtl-col-identity">
                  <div class="mtl-identity-cell">
                    <span class="mtl-source-badge" :class="sourceClass(row.media_source)">
                      {{ sourceLabel(row.media_source) }}
                    </span>
                    <span class="mtl-media-id mtl-mono">{{ row.media_id }}</span>
                  </div>
                </td>
                <td class="mtl-col-canonical_title">
                  <span class="mtl-title">{{ row.canonical_title }}</span>
                </td>
                <td class="mtl-col-year">
                  <span class="mtl-year mtl-mono" :class="{ 'text-medium-emphasis': row.year === '-' }">
                    {{ row.year }}
                  </span>
                </td>
                <td class="mtl-col-category">
                  <div class="mtl-category-cell">
                    <VChip
                      size="small"
                      variant="tonal"
                      :color="categoryChipColor(row.category_status)"
                      :prepend-icon="categoryIcon(row.category_status)"
                      class="mtl-category-chip"
                    >
                      {{ row.category }}
                    </VChip>
                    <div v-if="row.category_status === 'invalid'" class="mtl-category-hint text-warning">
                      已失效 · 沿用识别分类
                    </div>
                    <div v-else-if="row.category_status === 'unknown'" class="mtl-category-hint text-medium-emphasis">
                      暂无法校验
                    </div>
                  </div>
                </td>
                <td class="mtl-col-origin_text">
                  <span class="mtl-origin-pill" :class="originClass(row.origin)">
                    <VIcon :icon="originIcon(row.origin)" size="14" />
                    <span>{{ row.origin_text }}</span>
                  </span>
                </td>
                <td class="mtl-col-updated_at">
                  <span class="mtl-time mtl-mono">{{ row.updated_at || '-' }}</span>
                </td>
                <td class="mtl-col-actions">
                  <div class="mtl-row-actions">
                    <VBtn
                      icon="mdi-pencil-outline"
                      size="x-small"
                      variant="text"
                      color="primary"
                      rounded="lg"
                      title="编辑"
                      aria-label="编辑"
                      :disabled="submitting"
                      @click="editBinding(row)"
                    />
                    <VBtn
                      icon="mdi-delete-outline"
                      size="x-small"
                      variant="text"
                      color="error"
                      rounded="lg"
                      title="删除"
                      aria-label="删除"
                      :disabled="submitting"
                      @click="deleteBinding(row)"
                    />
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <!-- Pagination Bar -->
        <div class="mtl-pagination">
          <div class="mtl-pagination-summary">
            <span class="text-caption text-medium-emphasis">每页</span>
            <VSelect
              :model-value="itemsPerPage"
              :disabled="loading"
              :items="[10, 25, 50, 100]"
              aria-label="每页条数"
              variant="outlined"
              density="compact"
              rounded="lg"
              hide-details
              class="mtl-page-size"
              @update:model-value="changePageSize"
            />
            <span class="text-caption text-medium-emphasis mtl-mono">
              <template v-if="total > 0">
                显示第 {{ formatNumber(rangeStart) }}–{{ formatNumber(rangeEnd) }} 条，共 {{ formatNumber(total) }} 条
              </template>
              <template v-else>
                共 0 条
              </template>
            </span>
          </div>
          <div class="mtl-page-navigation">
            <span class="text-caption text-medium-emphasis mtl-mono" aria-live="polite">
              第 {{ page }} / {{ pageCount }} 页
            </span>
            <VPagination
              :model-value="page"
              :length="pageCount"
              :total-visible="5"
              :disabled="loading || bindings.length === 0"
              density="compact"
              rounded="lg"
              active-color="primary"
              aria-label="绑定列表分页"
              previous-aria-label="上一页"
              next-aria-label="下一页"
              page-aria-label="第 {0} 页"
              current-page-aria-label="第 {0} 页，当前页"
              @update:model-value="changePage"
            />
          </div>
        </div>
      </VCard>
    </div>

    <!-- Add / Edit Binding Dialog -->
    <VDialog v-model="bindingDialog" max-width="640" :persistent="submitting" scrollable>
      <VCard class="mtl-dialog-card">
        <div class="mtl-dialog-header">
          <div class="d-flex align-center ga-3">
            <div class="mtl-dialog-icon">
              <VIcon :icon="editing ? 'mdi-pencil-outline' : 'mdi-lock-plus-outline'" color="primary" size="20" />
            </div>
            <div>
              <div class="text-subtitle-1 font-weight-bold">{{ editing ? '编辑标题绑定' : '新增标题绑定' }}</div>
              <div class="text-caption text-medium-emphasis">按媒体来源与 ID 固定整理标题和媒体分类</div>
            </div>
          </div>
          <VBtn
            icon="mdi-close"
            variant="text"
            size="small"
            rounded="lg"
            aria-label="关闭表单"
            :disabled="submitting"
            @click="bindingDialog = false"
          />
        </div>
        <VDivider />
        <VCardText class="pa-5">
          <VAlert v-if="formError" type="error" variant="tonal" density="compact" rounded="lg" class="mb-4">
            {{ formError }}
          </VAlert>
          <VForm id="mtl-binding-form" :disabled="submitting" @submit.prevent="submitBinding">
            <VRow dense>
              <VCol cols="12" sm="4">
                <VSelect
                  v-model="form.media_source"
                  :items="sourceItems"
                  label="媒体来源"
                  prepend-inner-icon="mdi-database-outline"
                  variant="outlined"
                  density="compact"
                  rounded="lg"
                  hide-details="auto"
                />
              </VCol>
              <VCol cols="12" sm="8">
                <VTextField
                  v-model="form.media_id"
                  label="来源内 ID *"
                  placeholder="例如 TMDB ID 272947"
                  prepend-inner-icon="mdi-pound"
                  variant="outlined"
                  density="compact"
                  rounded="lg"
                  hide-details="auto"
                />
              </VCol>
              <VCol cols="12">
                <VTextField
                  v-model="form.canonical_title"
                  label="固定标题 *"
                  placeholder="整理与目录命名将沿用此标题"
                  prepend-inner-icon="mdi-format-title"
                  variant="outlined"
                  density="compact"
                  rounded="lg"
                  hide-details="auto"
                />
              </VCol>
              <VCol cols="12" sm="4">
                <VTextField
                  v-model="form.canonical_year"
                  label="固定年份"
                  placeholder="可留空"
                  prepend-inner-icon="mdi-calendar-outline"
                  variant="outlined"
                  density="compact"
                  rounded="lg"
                  hide-details="auto"
                />
              </VCol>
              <VCol cols="12" sm="8">
                <VSelect
                  v-model="form.media_category"
                  :items="categories"
                  label="分类 *"
                  prepend-inner-icon="mdi-folder-outline"
                  variant="outlined"
                  density="compact"
                  rounded="lg"
                  hide-details="auto"
                  no-data-text="MoviePilot 暂无可用分类"
                />
              </VCol>
            </VRow>
          </VForm>
        </VCardText>
        <VDivider />
        <VCardActions class="px-5 py-3">
          <span class="text-caption text-medium-emphasis">带 * 为必填项</span>
          <VSpacer />
          <VBtn variant="text" rounded="lg" :disabled="submitting" @click="bindingDialog = false">取消</VBtn>
          <VBtn
            type="submit"
            form="mtl-binding-form"
            color="primary"
            variant="flat"
            rounded="lg"
            prepend-icon="mdi-check"
            :loading="submitting"
          >
            保存绑定
          </VBtn>
        </VCardActions>
      </VCard>
    </VDialog>

    <!-- Delete Confirmation Dialog -->
    <VDialog v-model="deleteDialog" max-width="440" :persistent="submitting">
      <VCard class="mtl-dialog-card">
        <div class="mtl-dialog-header">
          <div class="d-flex align-center ga-3">
            <div class="mtl-dialog-icon mtl-dialog-icon--error">
              <VIcon icon="mdi-delete-alert-outline" color="error" size="20" />
            </div>
            <div class="text-subtitle-1 font-weight-bold">确认删除标题绑定</div>
          </div>
          <VBtn
            icon="mdi-close"
            variant="text"
            size="small"
            rounded="lg"
            aria-label="关闭确认框"
            :disabled="submitting"
            @click="closeDeleteDialog"
          />
        </div>
        <VDivider />
        <VCardText class="pa-5">
          <div v-if="deletingItem" class="mtl-delete-preview mb-3">
            <div class="font-weight-bold text-body-1">{{ deletingItem.canonical_title }}</div>
            <div class="text-caption text-medium-emphasis mt-1 mtl-mono">
              {{ sourceLabel(deletingItem.media_source) }} / {{ deletingItem.media_id }}
              <template v-if="deletingItem.media_category"> · {{ deletingItem.media_category }}</template>
            </div>
          </div>
          <div class="text-body-2 text-medium-emphasis">
            删除后该媒体在后续下载或整理时将重新按 MoviePilot 识别结果处理，不会移动或修改已入库文件。
          </div>
        </VCardText>
        <VDivider />
        <VCardActions class="px-5 py-3">
          <VSpacer />
          <VBtn variant="text" rounded="lg" :disabled="submitting" @click="closeDeleteDialog">取消</VBtn>
          <VBtn
            color="error"
            variant="flat"
            rounded="lg"
            prepend-icon="mdi-delete-outline"
            :loading="submitting"
            @click="confirmDeleteBinding"
          >
            确认删除
          </VBtn>
        </VCardActions>
      </VCard>
    </VDialog>
  </div>
</template>

<style scoped>
.mtl-page {
  display: flex;
  flex-direction: column;
  max-height: 86vh;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
}

.mtl-mono {
  font-variant-numeric: tabular-nums;
}

/* Header */
.mtl-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 20px;
  border-bottom: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  background: rgb(var(--v-theme-surface));
}

.mtl-header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.mtl-brand-icon {
  flex: 0 0 auto;
  width: 38px;
  height: 38px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(var(--v-theme-primary), 0.12);
  border: 1px solid rgba(var(--v-theme-primary), 0.18);
}

.mtl-brand-meta {
  min-width: 0;
}

.mtl-brand-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.mtl-brand-title {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.01em;
}

.mtl-brand-subtitle {
  margin-top: 2px;
  font-size: 0.78rem;
  line-height: 1.4;
  color: rgba(var(--v-theme-on-surface), 0.62);
}

.mtl-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 600;
  line-height: 1.5;
}

.mtl-status-pill--active {
  color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.12);
}

.mtl-status-pill--idle {
  color: rgba(var(--v-theme-on-surface), 0.65);
  background: rgba(var(--v-theme-on-surface), 0.08);
}

.mtl-status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.mtl-version-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 6px;
  font-size: 0.72rem;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  color: rgba(var(--v-theme-on-surface), 0.58);
  background: rgba(var(--v-theme-on-surface), 0.06);
}

.mtl-version-tag--warn {
  color: rgb(var(--v-theme-warning));
  background: rgba(var(--v-theme-warning), 0.14);
}

.mtl-header-actions {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 4px;
}

/* Body */
.mtl-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  padding: 18px 20px 20px;
  scrollbar-width: thin;
  scrollbar-color: rgba(var(--v-theme-on-surface), 0.22) transparent;
  background: linear-gradient(
    rgba(var(--v-theme-on-surface), 0.018),
    rgba(var(--v-theme-on-surface), 0.018)
  ), rgb(var(--v-theme-surface));
}

/* Overview & Control Strip */
.mtl-overview {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 14px;
  align-items: stretch;
}

.mtl-control-card,
.mtl-stat-card,
.mtl-card,
.mtl-dialog-card {
  border-radius: 14px;
  border-color: rgba(var(--v-border-color), var(--v-border-opacity));
  background: rgb(var(--v-theme-surface));
}

.mtl-control-inner {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px;
  padding: 14px 18px;
}

.mtl-control-copy {
  min-width: 0;
  flex: 1 1 240px;
}

.mtl-control-heading {
  display: flex;
  align-items: center;
  gap: 8px;
}

.mtl-section-title {
  font-size: 0.95rem;
  font-weight: 600;
  line-height: 1.35;
}

.mtl-control-desc {
  margin-top: 4px;
  font-size: 0.78rem;
  line-height: 1.45;
  color: rgba(var(--v-theme-on-surface), 0.62);
}

.mtl-control-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.mtl-switch-pill {
  padding: 2px 12px 2px 10px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.035);
  border: 1px solid rgba(var(--v-border-color), calc(var(--v-border-opacity) * 0.8));
}

.mtl-stat-group {
  display: grid;
  grid-template-columns: repeat(2, minmax(132px, 1fr));
  gap: 12px;
}

.mtl-stat-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
}

.mtl-stat-icon {
  flex: 0 0 auto;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.mtl-stat-icon--primary {
  background: rgba(var(--v-theme-primary), 0.12);
}

.mtl-stat-icon--info {
  background: rgba(var(--v-theme-info), 0.12);
}

.mtl-stat-icon--warning {
  background: rgba(var(--v-theme-warning), 0.14);
}

.mtl-stat-body {
  min-width: 0;
}

.mtl-stat-label {
  font-size: 0.74rem;
  color: rgba(var(--v-theme-on-surface), 0.6);
  white-space: nowrap;
}

.mtl-stat-value {
  margin-top: 2px;
  font-size: 1.2rem;
  font-weight: 700;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}

.mtl-stat-unit {
  margin-left: 3px;
  font-size: 0.74rem;
  font-weight: 500;
  color: rgba(var(--v-theme-on-surface), 0.56);
}

/* Cards & Diagnostics */
.mtl-card {
  overflow: hidden;
}

.mtl-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 14px 20px;
}

.mtl-diag-meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  gap: 10px;
}

.mtl-diag-meta-item {
  padding: 10px 12px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border: 1px solid rgba(var(--v-border-color), calc(var(--v-border-opacity) * 0.7));
}

.mtl-diag-meta-label {
  font-size: 0.72rem;
  color: rgba(var(--v-theme-on-surface), 0.58);
  margin-bottom: 4px;
}

.mtl-diag-meta-val {
  font-size: 0.82rem;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.mtl-diagnostic-list {
  max-height: 260px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.mtl-diagnostic-entry {
  padding: 10px 12px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.025);
  border: 1px solid rgba(var(--v-border-color), calc(var(--v-border-opacity) * 0.75));
  overflow-wrap: anywhere;
}

.mtl-diag-id {
  padding: 1px 7px;
  border-radius: 6px;
  font-size: 0.72rem;
  color: rgba(var(--v-theme-on-surface), 0.7);
  background: rgba(var(--v-theme-on-surface), 0.06);
}

.mtl-diag-diff {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}

.mtl-empty-inline {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px 12px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.02);
}

/* Filter Toolbar */
.mtl-filters {
  padding: 12px 20px;
  border-top: 1px solid rgba(var(--v-border-color), calc(var(--v-border-opacity) * 0.8));
  border-bottom: 1px solid rgba(var(--v-border-color), calc(var(--v-border-opacity) * 0.8));
  background: rgba(var(--v-theme-on-surface), 0.02);
}

.mtl-filter-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 14px;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed rgba(var(--v-border-color), calc(var(--v-border-opacity) * 0.75));
}

.mtl-quick-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.mtl-filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 0 0 auto;
  margin-left: auto;
}

.mtl-quick-label {
  font-size: 0.76rem;
  color: rgba(var(--v-theme-on-surface), 0.6);
  white-space: nowrap;
}

.mtl-quick-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 11px;
  border-radius: 999px;
  border: 1px solid rgba(var(--v-border-color), calc(var(--v-border-opacity) * 1.1));
  background: rgb(var(--v-theme-surface));
  color: rgba(var(--v-theme-on-surface), 0.76);
  font: inherit;
  font-size: 0.78rem;
  font-weight: 500;
  line-height: 1.4;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}

.mtl-quick-chip:hover:not(:disabled) {
  border-color: rgba(var(--v-theme-primary), 0.45);
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.05);
}

.mtl-quick-chip--active {
  border-color: rgba(var(--v-theme-primary), 0.55);
  background: rgba(var(--v-theme-primary), 0.12);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}

.mtl-quick-chip:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

/* Top Progress Bar (never overlaps table header) */
.mtl-progress-track {
  position: relative;
  height: 2px;
  width: 100%;
  overflow: hidden;
  background: transparent;
}

.mtl-progress-bar {
  position: absolute;
  inset: 0 auto 0 0;
  width: 40%;
  background: rgb(var(--v-theme-primary));
  border-radius: 999px;
  animation: mtl-indeterminate 1.2s ease-in-out infinite;
}

@keyframes mtl-indeterminate {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(350%);
  }
}

/* Bulletproof Scrollable Table with Opaque Sticky Header */
.mtl-table-wrap {
  position: relative;
  overflow: auto;
  max-height: clamp(320px, 48vh, 540px);
  background: rgb(var(--v-theme-surface));
  scrollbar-width: thin;
  scrollbar-color: rgba(var(--v-theme-on-surface), 0.22) transparent;
}

.mtl-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  text-align: left;
}

.mtl-table thead th {
  position: sticky;
  top: 0;
  z-index: 4;
  background-color: rgb(var(--v-theme-surface)) !important;
  background-image: linear-gradient(
    rgba(var(--v-theme-on-surface), 0.045),
    rgba(var(--v-theme-on-surface), 0.045)
  ) !important;
  border-bottom: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  padding: 11px 12px;
  font-size: 0.78rem;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: rgba(var(--v-theme-on-surface), 0.66);
  white-space: nowrap;
  user-select: none;
}

.mtl-table thead th:first-child,
.mtl-table tbody td:first-child {
  padding-left: 18px;
}

.mtl-table thead th:last-child,
.mtl-table tbody td:last-child {
  padding-right: 16px;
}

.mtl-table tbody td {
  position: relative;
  z-index: 1;
  padding: 10px 12px;
  font-size: 0.875rem;
  vertical-align: middle;
  border-bottom: 1px solid rgba(var(--v-border-color), calc(var(--v-border-opacity) * 0.65));
  transition: background-color 0.14s ease;
}

.mtl-table tbody tr.mtl-data-row:hover td {
  background-color: rgba(var(--v-theme-primary), 0.04);
}

.mtl-table tbody tr:last-child td {
  border-bottom: none;
}

.mtl-col-identity {
  white-space: nowrap;
}

.mtl-col-canonical_title {
  min-width: 130px;
}

.mtl-col-year {
  width: 1%;
  white-space: nowrap;
}

.mtl-col-category {
  white-space: nowrap;
}

.mtl-col-origin_text {
  width: 1%;
  white-space: nowrap;
}

.mtl-col-updated_at {
  width: 1%;
  white-space: nowrap;
}

.mtl-col-actions {
  width: 1%;
  text-align: right !important;
  white-space: nowrap;
}

/* Cell Components */
.mtl-identity-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.mtl-source-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px 8px;
  border-radius: 6px;
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.02em;
  line-height: 1.45;
}

.mtl-source--tmdb {
  color: rgb(var(--v-theme-info));
  background: rgba(var(--v-theme-info), 0.12);
}

.mtl-source--douban {
  color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.12);
}

.mtl-source--bangumi {
  color: rgb(var(--v-theme-error));
  background: rgba(var(--v-theme-error), 0.11);
}

.mtl-source--anilist {
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.12);
}

.mtl-source--default {
  color: rgba(var(--v-theme-on-surface), 0.72);
  background: rgba(var(--v-theme-on-surface), 0.08);
}

.mtl-media-id {
  font-size: 0.84rem;
  font-weight: 500;
  color: rgba(var(--v-theme-on-surface), 0.78);
}

.mtl-title {
  display: block;
  font-weight: 600;
  line-height: 1.45;
  color: rgba(var(--v-theme-on-surface), 0.92);
  overflow-wrap: anywhere;
}

.mtl-year {
  font-size: 0.84rem;
  color: rgba(var(--v-theme-on-surface), 0.76);
}

.mtl-category-cell {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
}

.mtl-category-chip {
  font-weight: 500;
  white-space: nowrap;
}

.mtl-category-hint {
  font-size: 0.72rem;
  line-height: 1.3;
  padding-left: 2px;
  white-space: nowrap;
}

.mtl-origin-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 500;
  line-height: 1.3;
}

.mtl-origin--download {
  color: rgb(var(--v-theme-info));
  background: rgba(var(--v-theme-info), 0.1);
}

.mtl-origin--automatic {
  color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.1);
}

.mtl-origin--manual {
  color: rgb(var(--v-theme-primary));
  background: rgba(var(--v-theme-primary), 0.11);
}

.mtl-origin--emby {
  color: rgb(var(--v-theme-warning));
  background: rgba(var(--v-theme-warning), 0.12);
}

.mtl-origin--default {
  color: rgba(var(--v-theme-on-surface), 0.72);
  background: rgba(var(--v-theme-on-surface), 0.08);
}

.mtl-time {
  font-size: 0.78rem;
  color: rgba(var(--v-theme-on-surface), 0.64);
}

.mtl-row-actions {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 2px;
}

/* Empty State */
.mtl-empty-row td {
  border-bottom: none !important;
}

.mtl-empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 44px 20px;
}

.mtl-empty-icon {
  width: 56px;
  height: 56px;
  border-radius: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(var(--v-theme-primary), 0.1);
  margin-bottom: 12px;
}

.mtl-empty-title {
  font-size: 0.95rem;
  font-weight: 600;
}

.mtl-empty-desc {
  margin-top: 4px;
  max-width: 360px;
  font-size: 0.8rem;
  color: rgba(var(--v-theme-on-surface), 0.6);
  line-height: 1.5;
}

/* Pagination */
.mtl-pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px 16px;
  padding: 12px 20px;
  border-top: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  background: rgba(var(--v-theme-on-surface), 0.015);
}

.mtl-pagination-summary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.mtl-page-size {
  flex: 0 0 84px;
  width: 84px;
}

.mtl-page-navigation {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

/* Dialogs */
.mtl-dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
}

.mtl-dialog-icon {
  flex: 0 0 auto;
  width: 38px;
  height: 38px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(var(--v-theme-primary), 0.12);
}

.mtl-dialog-icon--error {
  background: rgba(var(--v-theme-error), 0.12);
}

.mtl-dialog-card :deep(.v-col) {
  padding-bottom: 12px;
}

.mtl-delete-preview {
  padding: 12px 14px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.035);
  border: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
}

@media (max-width: 900px) {
  .mtl-overview {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 600px) {
  .mtl-header {
    padding: 12px 14px;
    align-items: flex-start;
  }

  .mtl-brand-subtitle {
    display: none;
  }

  .mtl-body {
    padding: 12px;
  }

  .mtl-control-inner,
  .mtl-card-header,
  .mtl-filters,
  .mtl-pagination {
    padding: 12px 14px;
  }

  .mtl-table thead th,
  .mtl-table tbody td {
    padding: 10px 12px;
  }

  .mtl-page-navigation {
    width: 100%;
    justify-content: center;
    gap: 6px;
  }
}
</style>

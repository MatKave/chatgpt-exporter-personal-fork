#!/usr/bin/env python3
"""Fail-closed source patcher for pionxzh/chatgpt-exporter (clean checkout).
Runs against a clean checkout of upstream (not a prebuilt old userscript).
"""
from pathlib import Path
import json, sys

base=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path('upstream').resolve()
if not (base/'src/exporter/markdown.ts').is_file():
    raise SystemExit('Expected upstream repository checkout as first argument')
root=Path(__file__).resolve().parents[1]

def edit(rel, transforms):
    path=base/rel
    body=path.read_text(encoding='utf-8')
    for old,new in transforms:
        n=body.count(old)
        if n!=1:
            raise RuntimeError(f'Upstream mismatch in {rel}: expected 1 anchor, got {n}: {old[:100]!r}')
        body=body.replace(old,new)
    path.write_text(body,encoding='utf-8')
    print('patched',rel)

def patch(rel, old, new):edit(rel,[(old,new)])

personal=base/'src/personal'
personal.mkdir(exist_ok=True)
(personal/'beijing.ts').write_text((root/'patches/beijing.ts').read_text(encoding='utf-8'),encoding='utf-8')
(personal/'mdReferences.ts').write_text((root/'patches/mdReferences.ts').read_text(encoding='utf-8'),encoding='utf-8')
(personal/'creation.ts').write_text((root/'patches/creation.ts').read_text(encoding='utf-8'),encoding='utf-8')

# Keep API conversation creation time reliable across numeric, ISO and missing fields.
edit('src/api.ts', [
    ("import urlcatImport from 'urlcat'", "import urlcatImport from 'urlcat'\nimport { conversationCreateTime, conversationUpdateTime } from './personal/creation'"),
    ("const createTime = conversation.create_time\n    const updateTime = conversation.update_time", "const createTime = conversationCreateTime(conversation)\n    const updateTime = conversationUpdateTime(conversation)"),
])

edit('src/utils/utils.ts', [
("export function noop() {}", "import { formatBeijing, formatBeijingFileTime } from '../personal/beijing'\n\nexport function noop() {}"),
("""export function dateStr(date: Date = new Date()) {
    const year = date.getFullYear()
    const month = String(date.getMonth() + 1).padStart(2, '0')
    const day = String(date.getDate()).padStart(2, '0')
    return `${year}-${month}-${day}`
}

export function timestamp() {
    return new Date().toISOString().replace(/:/g, '-').replace(/\\..+/, '')
}""", """export function dateStr(date: Date = new Date()) {
    return formatBeijing(date).slice(0, 10)
}

export function timestamp() {
    return formatBeijingFileTime(new Date())
}""")
])
edit('src/utils/download.ts', [
("import { dateStr, timestamp, unixTimestampToISOString } from './utils'", "import { dateStr, timestamp } from './utils'\nimport { formatBeijingFileTime } from '../personal/beijing'\nimport { toUnixSeconds } from '../personal/creation'"),
("const _createTime = unixTimestampToISOString(createTime).replace(/:/g, '-')\n    const _updateTime = unixTimestampToISOString(updateTime).replace(/:/g, '-')", "const _createTime = toUnixSeconds(createTime) ? formatBeijingFileTime(new Date(toUnixSeconds(createTime) * 1000)) : 'unknown-time'\n    const _updateTime = toUnixSeconds(updateTime) ? formatBeijingFileTime(new Date(toUnixSeconds(updateTime) * 1000)) : 'unknown-time'"),
("createTime = Math.floor(Date.now() / 1000),\n    updateTime = Math.floor(Date.now() / 1000),", "createTime = 0,\n    updateTime = 0,"),

("""const blob = content instanceof Blob ? content : new Blob([content], { type })""", """const blob = content instanceof Blob ? content : new Blob([typeof content === 'string' && /^text\\/(?:plain|html|markdown)(?:;|$)/i.test(type) ? '\\uFEFF' : '', content], { type })"""),
("a.download = filename\n    document.body.appendChild(a)\n    a.click()\n    document.body.removeChild(a)\n    setTimeout", "a.download = sanitizeFileName(filename) || 'Untitled'\n    document.body.appendChild(a)\n    a.click()\n    document.body.removeChild(a)\n    setTimeout"),
])
# Keep metadata timezone-aware ISO 8601, not the filename-safe representation.
edit('src/exporter/meta.ts', [
    ("import { dateStr, timestamp, unixTimestampToISOString } from '../utils/utils'", "import { dateStr, timestamp } from '../utils/utils'\nimport { formatBeijingAttribute } from '../personal/beijing'"),
    ("create_time: unixTimestampToISOString(createTime),", "create_time: createTime ? formatBeijingAttribute(new Date(createTime * 1000)) : '',"),
    ("update_time: unixTimestampToISOString(updateTime),", "update_time: updateTime ? formatBeijingAttribute(new Date(updateTime * 1000)) : '',")
])
edit('src/ui/SettingContext.tsx',[
("const defaultFormat = 'ChatGPT-{title}'", "export const defaultFormat = '{title}-{create_time}'"),
("const [format, setFormat] = useGMStorage(KEY_FILENAME_FORMAT, defaultFormat)", """const [storedFormat, setFormat] = useGMStorage(KEY_FILENAME_FORMAT, defaultFormat)
    // Migrate previously shipped defaults; leave other custom formats unchanged.
    const format = (storedFormat === 'ChatGPT-{title}' || storedFormat === '{title}-{update_time}') ? defaultFormat : storedFormat"""),
("""export type ImageMode = 'embed' | 'omit' | 'files'""", """export type ImageMode = 'embed' | 'omit' | 'files' | 'reference'"""),
("""export const defaultImageMode: ImageMode = 'embed'""", """export const defaultImageMode: ImageMode = 'reference'""")
])
patch('src/utils/imageFiles.ts', "return ScriptStorage.get<ImageMode>(KEY_IMAGE_MODE) ?? 'embed'", "return ScriptStorage.get<ImageMode>(KEY_IMAGE_MODE) ?? 'reference'")
# Keep the filename's conversation creation time accurate for single JSON-like exports.
# Upstream previously omitted timestamps, so a filename token fell back to download time.
edit('src/exporter/json.ts', [
    ("""        title: rawConversation.title || 'ChatGPT Conversation',
        chatId,
    })""", """        title: rawConversation.title || 'ChatGPT Conversation',
        chatId,
        createTime: conversationCreateTime(rawConversation),
        updateTime: conversationUpdateTime(rawConversation),
    })"""),
    ("""getFileNameWithFormat(`${fileNameFormat}.tavern`, 'jsonl', { title: conversation.title, chatId })""",
     """getFileNameWithFormat(`${fileNameFormat}.tavern`, 'jsonl', { title: conversation.title, chatId, createTime: conversation.createTime, updateTime: conversation.updateTime })"""),
    ("""getFileNameWithFormat(`${fileNameFormat}.ooba`, 'json', { title: conversation.title, chatId })""",
     """getFileNameWithFormat(`${fileNameFormat}.ooba`, 'json', { title: conversation.title, chatId, createTime: conversation.createTime, updateTime: conversation.updateTime })"""),
])

# Use real conversation times for JSON-like single and batch exports.
edit('src/exporter/json.ts', [
    ("import { runBatchExport } from '../utils/exportTarget'", "import { runBatchExport } from '../utils/exportTarget'\nimport { conversationCreateTime, conversationUpdateTime } from '../personal/creation'"),
    ("createTime: prepared.create_time,\n                updateTime: prepared.update_time,", "createTime: conversationCreateTime(prepared),\n                updateTime: conversationUpdateTime(prepared),"),
])

# PNG capture needs the conversation creation time too, not the screenshot time.
edit('src/exporter/image.ts', [
    ("import { createZip, getSnapdom } from '../utils/libraries'", "import { createZip, getSnapdom } from '../utils/libraries'\nimport { fetchConversation, getCurrentChatId } from '../api'\nimport { conversationCreateTime, conversationUpdateTime } from '../personal/creation'"),
    ("const chatId = getChatIdFromUrl() || undefined\n    const fileName = getFileNameWithFormat(fileNameFormat, 'png', { chatId })", """const chatId = getChatIdFromUrl() || ''
    let fileInfo = { chatId, title: document.title, createTime: 0, updateTime: 0 }
    try {
        const id = await getCurrentChatId()
        const conversation = await fetchConversation(id)
        fileInfo = {
            chatId: id,
            title: conversation.title || document.title,
            createTime: conversationCreateTime(conversation),
            updateTime: conversationUpdateTime(conversation),
        }
    }
    catch (error) {
        console.warn('[Exporter] Screenshot metadata unavailable; not substituting export time', error)
    }
    const fileName = getFileNameWithFormat(fileNameFormat, 'png', fileInfo)"""),
    ("downloadFile(getFileNameWithFormat(fileNameFormat, 'zip', { chatId }), 'application/zip', blob)",
     "downloadFile(getFileNameWithFormat(fileNameFormat, 'zip', fileInfo), 'application/zip', blob)"),
])

edit('src/ui/SettingDialog.tsx', [
    ("import { sanitizeTitle } from '../utils/filename'", "import { sanitizeTitle } from '../utils/filename'\nimport { useEffect, useState } from 'preact/hooks'\nimport { fetchConversation, getCurrentChatId } from '../api'\nimport { conversationCreateTime, conversationUpdateTime } from '../personal/creation'"),
    ("import type { ImageMode } from './SettingContext'", "import { defaultFormat } from './SettingContext'\nimport type { ImageMode } from './SettingContext'"),
    ("import { timestamp as _timestamp, dateStr, unixTimestampToISOString } from '../utils/utils'", "import { timestamp as _timestamp, dateStr } from '../utils/utils'\nimport { formatBeijingAttribute } from '../personal/beijing'"),
    ("""    const now = Date.now() / 1000
    const createTime = now
    const updateTime = now
    const preview = getFileNameWithFormat(format, '{ext}', { title, chatId, createTime, updateTime })""", """    // This preview must use the conversation, not the time the settings dialog opened.
    const [previewData, setPreviewData] = useState<{ id: string, title: string, createTime: number, updateTime: number } | null>(null)
    const [previewError, setPreviewError] = useState(false)
    useEffect(() => {
        if (!open || !getChatIdFromUrl()) {
            setPreviewData(null)
            return
        }
        let cancelled = false
        setPreviewData(null)
        setPreviewError(false)
        getCurrentChatId()
            .then(id => fetchConversation(id))
            .then(conversation => {
                if (!cancelled) setPreviewData({
                    id: conversation.id,
                    title: conversation.title,
                    createTime: conversationCreateTime(conversation),
                    updateTime: conversationUpdateTime(conversation),
                })
            })
            .catch(error => {
                if (!cancelled) {
                    setPreviewError(true)
                    console.warn('[Exporter] Failed to fetch filename preview metadata', error)
                }
            })
        return () => { cancelled = true }
    }, [open, chatId])
    const createTime = previewData?.createTime ?? 0
    const updateTime = previewData?.updateTime ?? 0
    const preview = previewData?.id === chatId
        ? getFileNameWithFormat(format, '{ext}', {
                title: previewData.title || title, chatId, createTime, updateTime,
            })
        : previewError ? '无法读取对话创建时间' : '请在对话页面查看实际创建时间'"""),
    ("title={unixTimestampToISOString(createTime)}", "title={createTime ? formatBeijingAttribute(new Date(createTime * 1000)) : '未知'}"),
    ("title={unixTimestampToISOString(updateTime)}", "title={updateTime ? formatBeijingAttribute(new Date(updateTime * 1000)) : '未知'}"),
    ("""<input className="ce-input ce-setting-filename" id="filename" value={format} onChange={e => setFormat(e.currentTarget.value)} />""", """<input className="ce-input ce-setting-filename" id="filename" value={format} onChange={e => setFormat(e.currentTarget.value)} />
                                <button type="button" className="ce-setting-desc" style={{ marginTop: '6px', cursor: 'pointer', textDecoration: 'underline' }} onClick={() => setFormat(defaultFormat)}>恢复本版默认命名（对话创建时间）</button>"""),
])
patch('src/ui/SettingDialog.tsx', '<option value="embed">{t(\'Images Embed\')}</option>', '<option value="reference">单文件 Markdown（图片短引用，推荐）</option>\n                                    <option value="embed">{t(\'Images Embed\')}</option>')
edit('src/exporter/markdown.ts',[
("import { runBatchExport } from '../utils/exportTarget'", "import { runBatchExport } from '../utils/exportTarget'\nimport { formatBeijingAttribute, formatBeijingDateTime, getTimestampDisplayFormatter } from '../personal/beijing'\nimport { compactImageReferences } from '../personal/mdReferences'"),
("""const content = conversationNodes.map(({ message, thinking }) => {""", """const formatTimestampDisplay = getTimestampDisplayFormatter(!timeStamp24H)
    const content = conversationNodes.map(({ message, thinking }) => {"""),
("""const conversationTime = date.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: !timeStamp24H })
            timestampHtml = `<time datetime="${date.toISOString()}" title="${date.toLocaleString()}">${conversationTime}</time>\\n\\n`""", """const conversationTime = formatTimestampDisplay(date)
            timestampHtml = `<time datetime="${formatBeijingAttribute(date)}" title="${formatBeijingDateTime(date, !timeStamp24H)}">${conversationTime}</time>\\n\\n`"""),
("""const markdown = `${frontMatter}# ${title}\\n\\n${content}`""", """const created = conversation.createTime ? `Created at ${formatBeijingDateTime(new Date(conversation.createTime * 1000))}\\n\\n` : ''
    const markdown = `${frontMatter}# ${title}\\n\\n${created}${content}`""")
])
patch('src/exporter/markdown.ts', '    return markdown\n}', "    return imageMode === 'reference' ? compactImageReferences(markdown) : markdown\n}")
edit('src/exporter/html.ts',[
("import { runBatchExport } from '../utils/exportTarget'", "import { runBatchExport } from '../utils/exportTarget'\nimport { formatBeijingAttribute, formatBeijingDateTime, getTimestampDisplayFormatter } from '../personal/beijing'"),
("""const conversationHtml = conversationNodes.map(({ message, thinking }) => {""", """const formatTimestampDisplay = getTimestampDisplayFormatter(!timeStamp24H)
    const conversationHtml = conversationNodes.map(({ message, thinking }) => {"""),
("""conversationTime = date.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: !timeStamp24H })
            timestampHtml = `<time class="time" datetime="${date.toISOString()}" title="${date.toLocaleString()}">${conversationTime}</time>`""", """conversationTime = formatTimestampDisplay(date)
            timestampHtml = `<time class="time" datetime="${formatBeijingAttribute(date)}" title="${formatBeijingDateTime(date, !timeStamp24H)}">${conversationTime}</time>`"""),
("""        title: escapeHtml(title),
        date,""", """        title: escapeHtml(title),
        create_time_display: conversation.createTime ? formatBeijingDateTime(new Date(conversation.createTime * 1000)) : '',
        date,""")
])
patch('src/template.html', '''<p>Exported by
                <a href="https://github.com/pionxzh/chatgpt-exporter.git">ChatGPT Exporter</a>
                at {{time}}</p>''', '''<p>Created at {{create_time_display}}</p>''')

edit('src/main.tsx',[
("import { render } from 'preact'", "import { render } from 'preact'\nimport { dateKey, formatBeijingAttribute, formatBeijingDateTime, formatBeijingTime } from './personal/beijing'"),
("""unit.append(createTimestamp(createTime))""", """unit.append(createTimestamp(createTime))
        refreshTimestampLabels()"""),
("""timestamp.dateTime = date.toISOString()
    timestamp.title = date.toLocaleString()""", """timestamp.dateTime = formatBeijingAttribute(date)
    timestamp.title = formatBeijingDateTime(date)
    timestamp.dataset.epoch = String(createTime)"""),
("""hour12.textContent = date.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })""", """hour12.textContent = formatBeijingTime(date, true)"""),
("""hour24.textContent = date.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false })""", """hour24.textContent = formatBeijingTime(date, false)"""),
("""function getMenuContainer() {""", """/** Re-evaluate dates after virtualized message blocks mount. */
function refreshTimestampLabels() {
    let previous = ''
    for (const stamp of Array.from(document.querySelectorAll<HTMLElement>('time[data-ce-timestamp]'))) {
        const date = new Date(Number(stamp.dataset.epoch) * 1000)
        if (!Number.isFinite(date.getTime())) continue
        const key = dateKey(date)
        const firstOfDay = previous !== key
        previous = key
        for (const format of ['12', '24'] as const) {
            const text = stamp.querySelector<HTMLElement>(`[data-time-format="${format}"]`)
            if (text) text.textContent = (firstOfDay ? `${key} ` : '') + formatBeijingTime(date, format === '12')
        }
    }
}

function getMenuContainer() {""")
])

# Keep official coverage, adjust assertions to the intentional personal formats.
# Upstream prompt-heading tests compare complete Markdown documents.
# Preserve upstream's heading assertions while accounting for our intentional
# conversation-created-at line, rather than removing that user-facing feature.
edit('tests/prompt-headings.test.ts', [
    ("""            '# Chat',
            '',
            '#### You:',""", """            '# Chat',
            '',
            'Created at 1970-01-01 08:00:01',
            '',
            '#### You:',"""),
    ("""            '# Chat',
            '',
            '# How do I export a chat?',""", """            '# Chat',
            '',
            'Created at 1970-01-01 08:00:01',
            '',
            '# How do I export a chat?',"""),
])

patch('tests/filename-and-batch-export.test.ts',
      "expect(name).toBe('Title-2023-11-14T22-13-20.000Z-chat123456.json')",
      "expect(name).toBe('Title-2023-11-15_06-13-20-chat123456.json')")
edit('tests/meta.test.ts', [
    ("create_time: '1970-01-01T00:00:01.000Z',", "create_time: '1970-01-01T08:00:01+08:00',"),
    (r"expect(variables.timestamp).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}$/)",
     r"expect(variables.timestamp).toMatch(/^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$/)")
])
edit('tests/html-template.test.ts', [
    ("const names = ['title', 'date', 'time', 'source', 'lang', 'theme', 'avatar', 'details', 'content']",
     "const names = ['title', 'date', 'time', 'source', 'lang', 'theme', 'avatar', 'details', 'content', 'create_time_display']")
])
edit('tests/image-modes.test.ts', [
    ("""    it('embeds data uris by default', async () => {
        const zip = await exportZip([conversation('a', { upload: PNG })])
        expect(await zip.file('a.md')!.async('string')).toContain(`![image](${PNG})`)
    })""", """    it('uses compact single-file image references by default', async () => {
        const zip = await exportZip([conversation('a', { upload: PNG })])
        const markdown = await zip.file('a.md')!.async('string')
        expect(markdown).toContain('![image][img-001]')
        expect(markdown).toContain(`[img-001]: ${PNG}`)
    })

    it('still supports the original inline base64 image option', async () => {
        settings.imageMode = 'embed'
        const zip = await exportZip([conversation('a', { upload: PNG })])
        expect(await zip.file('a.md')!.async('string')).toContain(`![image](${PNG})`)
    })""")
])

# Regression: ISO metadata and Windows-safe filenames must remain independent.
(base/'tests/personal-filetime.test.ts').write_text("""import { describe, expect, it } from 'vitest'
import { unixTimestampToISOString } from '../src/utils/utils'
import { getFileNameWithFormat } from '../src/utils/download'
import { readFileSync } from 'node:fs'

describe('Personal date and filename compatibility', () => {
    it('defaults to conversation creation time, not last-update time', () => {
        const defaultFormat = '{title}-{create_time}'
        const source = readFileSync(new URL('../src/ui/SettingContext.tsx', import.meta.url), 'utf8')
        expect(source).toContain("export const defaultFormat = '{title}-{create_time}'")
        expect(source).toContain("storedFormat === 'ChatGPT-{title}' || storedFormat === '{title}-{update_time}'")
        const main = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
        expect(main).toContain("data-chatgpt-search-message-ids")
        expect(main).toContain('findCreateTime(await createTimes, ids)')
        expect(main).not.toContain('conversationNodes[index')
        const markdown = readFileSync(new URL('../src/exporter/markdown.ts', import.meta.url), 'utf8')
        const html = readFileSync(new URL('../src/exporter/html.ts', import.meta.url), 'utf8')
        expect(markdown).toContain('formatTimestampDisplay(date)')
        expect(html).toContain('formatTimestampDisplay(date)')
        const name = getFileNameWithFormat(defaultFormat, 'md', {
            title: 'example', createTime: 1, updateTime: 3661,
        })
        expect(name).toBe('example-1970-01-01_08-00-01.md')
    })
    it('preserves standard ISO timestamps used in metadata', () => {
        expect(unixTimestampToISOString(1)).toBe('1970-01-01T00:00:01.000Z')
        expect(unixTimestampToISOString(0)).toBe('')
    })
    it('uses Windows-safe local times only for filename substitutions', () => {
        const name = getFileNameWithFormat('{create_time}--{update_time}', 'md', {
            title: 'x', createTime: 1, updateTime: 1,
        })
        expect(name).toBe('1970-01-01_08-00-01--1970-01-01_08-00-01.md')
    })
    it('never uses export time for absent conversation timestamps', () => {
        const name = getFileNameWithFormat('{title}-{create_time}', 'md', { title: 'old' })
        expect(name).toBe('old-unknown-time.md')
    })
    it('reads the actual timestamp from conversation metadata', async () => {
        const { conversationCreateTime } = await import('../src/personal/creation')
        const created = conversationCreateTime({ create_time: '2026-03-15T06:54:44Z' })
        const name = getFileNameWithFormat('{title}-{create_time}', 'md', { title: 'chatgpt exporter', createTime: created })
        expect(name).toBe('chatgpt_exporter-2026-03-15_14-54-44.md')
    })
})
""", encoding='utf-8')

# Package identity must not downgrade or impersonate the official GreasyFork script.
pkg=base/'package.json'
p=json.loads(pkg.read_text(encoding='utf-8'))
p['title']=p['title:zh-CN']=p['title:zh-TW']='ChatGPT Exporter Personal'
p['author']='ChatGPT Exporter Personal Community Fork'
p['description']='Upstream ChatGPT Exporter with optional Beijing timestamps and single-file Markdown image references'
p['description:zh-CN']='基于官方版；保留北京时间、创建时间和 Markdown 单文件图片短引用等定制'
p['description:zh-TW']=p['description:zh-CN']
pkg.write_text(json.dumps(p,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('Source patches OK; official tests & pnpm build must still pass.')
# Optional loopback sink. On normal tabs the original menu, formats and loading limit are unchanged.
(personal/'manager.ts').write_text((root/'patches/manager.ts').read_text(encoding='utf-8-sig'), encoding='utf-8')
patch('vite.config.ts', "'namespace': packageJson.author,", "'namespace': packageJson.author,\n                'connect': ['127.0.0.1'],")
edit('src/ui/Menu.tsx', [
    ("import { useCallback,", "import { claimDesktopRequest } from '../personal/manager'\nimport { useCallback,"),
    ("    const [exportOpen, setExportOpen] = useState(false)", """    const [exportOpen, setExportOpen] = useState(false)
    useEffect(() => { void claimDesktopRequest().then(ok => { if (ok) setExportOpen(true) }) }, [])"""),
])
edit('src/ui/ExportDialog.tsx', [
    ("import { exportAllToJson,", "import { managerActive, desktop, createRecordDelivery, localFormat } from '../personal/manager'\nimport { exportAllToJson,"),
    ("const { enableMeta, exportMetaList, exportAllLimit, imageMode } = useSettingContext()", """const { enableMeta, exportMetaList, exportAllLimit: normalLimit, imageMode } = useSettingContext()
    // Same maximum as the native bulk export slider, only for an explicit desktop request.
    const exportAllLimit = managerActive ? 20000 : normalLimit
    const managerDelivery = useMemo(() => createRecordDelivery(record => desktop('record', record)), [])
    const startDelivery = useRef(false)"""),
    ("{ label: 'Markdown', callback: exportAllToMarkdown, folder: true },","...(managerActive ? [{ label: localFormat, callback: managerDelivery.batch, folder: false }] : []),\n        { label: 'Markdown', callback: exportAllToMarkdown, folder: true },"),
    ("                    const leaveOutImages =", """                    if (managerActive && exportType === localFormat) {
                        try { await managerDelivery.save(conversation) }
                        catch { console.warn('[Exporter] Local delivery unconfirmed; retrying at the end of this batch.') }
                    }
                    const leaveOutImages ="""),
    ("const skipImages = exportType === 'JSON'","const skipImages = exportType === localFormat || exportType === 'JSON'"),
    ("if (result.succeeded.length > 0) {", "if (exportType !== localFormat && result.succeeded.length > 0) {"),
    ("        setExportReport(report)", """        if (exportType === localFormat) {
            const failed = report.cancelled || !!report.abortedReason || report.failed.length > 0 || report.succeeded !== report.total
            setDeliveryState(failed ? 'failed' : 'done')
            if (failed) void desktop('error', { message: '正文交付中断，已保存的正文可用于下次增量同步。' }).catch(() => {})
        }
        setExportReport(report)"""),
    ("    // Fetch projects on mount","""    useEffect(() => {
        if (startDelivery.current && selected.length > 0 && exportType === localFormat && !processing) {
            startDelivery.current = false
            exportAllFromApi()
        }
    }, [selected, exportType, processing, exportAllFromApi])

    // Fetch projects on mount"""),
    ("""        const loadHiddenProjectConversations = async (mainIds: Set<string>) => {
            const projects = await fetchProjects()
            if (!alive()) return
            await fetchHiddenProjectConversations(projects, id => mainIds.has(id), exportAllLimit, (batch) => {
                if (alive()) setHiddenConversations(prev => [...prev, ...batch])
            })""", """        const projectNames = new Map<string, string>()
        const pageMembership = new Map<string, Set<string>>()
        const observeProjectPage = (projectId: string, items: ApiConversationItem[]) => {
            if (!projectNames.has(projectId)) return
            for (const item of items) {
                const ids = pageMembership.get(item.id) ?? new Set<string>()
                ids.add(projectId)
                pageMembership.set(item.id, ids)
            }
        }
        const projectFields = (id: string, candidates: unknown[]) => {
            const ids = new Set(pageMembership.get(id))
            for (const value of candidates) {
                if (typeof value === 'string' && projectNames.has(value)) ids.add(value)
            }
            if (ids.size !== 1) return {}
            const [projectId] = ids
            return { project_id: projectId, project_name: projectNames.get(projectId) }
        }
        const loadHiddenProjectConversations = async (mainIds: Set<string>) => {
            const projects = await fetchProjects()
            if (!alive()) return
            if (managerActive) {
                for (const project of projects) {
                    if (typeof project.id === 'string' && project.display?.name?.trim())
                        projectNames.set(project.id, project.display.name.trim())
                }
            }
            return await fetchHiddenProjectConversations(projects, id => mainIds.has(id), exportAllLimit, (batch) => {
                if (alive()) setHiddenConversations(prev => [...prev, ...batch])
            }, managerActive ? observeProjectPage : undefined)"""),
    ("const cache = selectedProjectId === null && listCache?", "const cache = !managerActive && selectedProjectId === null && listCache?"),
    ("                    await loadHiddenProjectConversations(new Set(items.map(c => c.id)))","""                    const extra = await loadHiddenProjectConversations(new Set(items.map(c => c.id)))
                    if (managerActive && alive() && extra) {
                        if (loadedHasMore || extra.length >= exportAllLimit) throw new Error('原生清单达到容量上限，保留上次索引')
                        const visible = [...new Map([...items, ...extra].map(row => [row.id, row])).values()]
                        const rows = visible.map(({ id, title, create_time, update_time, ...flags }) => ({
                            id, title, create_time, update_time,
                            ...projectFields(id, [flags.gizmo_id, Reflect.get(flags, 'project_id')]),
                            is_archived: Reflect.get(flags, 'is_archived'), is_deleted: Reflect.get(flags, 'is_deleted'),
                            is_visible: Reflect.get(flags, 'is_visible'), status: Reflect.get(flags, 'status'),
                            deleted_at: Reflect.get(flags, 'deleted_at'), is_temporary_chat: flags.is_temporary_chat,
                        }))
                        const { wanted } = await desktop<{ wanted: string[] }>('catalog', { rows })
                        if (wanted.length && alive()) {
                            const byId = new Map(visible.map(row => [row.id, row]))
                            startDelivery.current = true
                            setExportType(localFormat)
                            setSelected([...new Set(wanted)].flatMap(id => byId.get(id) ?? []))
                        }
                    }"""),
    ("                loadFailed = true", "                loadFailed = true\n                if (managerActive) void desktop('error', { message: 'Exporter 未能读完列表，保留上次索引。' }).catch(() => {})"),
    ("console.error('Error fetching conversations:', err)", "if (managerActive) void desktop('error', { message: '清单读取或本地交付失败，请查看 Exporter 窗口。' }).catch(() => {})\n                console.error('Error fetching conversations:', err)"),
])

# Reject a truncated native listing before it can replace the last local account snapshot.
edit('src/api.ts', [
    ("""    onBatch?: (batch: ApiConversationItem[]) => void,
): Promise<ApiConversationItem[]> {
    const found: ApiConversationItem[] = []""", """    onBatch?: (batch: ApiConversationItem[]) => void,
    observeProjectPage?: (projectId: string, items: ApiConversationItem[]) => void,
): Promise<ApiConversationItem[]> {
    const found: ApiConversationItem[] = []"""),
    ("""            const items = page.items ?? []
            const missing = items.filter(c => !inMainList(c.id))""", """            const items = page.items ?? []
            observeProjectPage?.(project.id, items)
            const missing = items.filter(c => !inMainList(c.id))"""),
    ("            if (!result.items) {", '''            if (checkManagerFlag && (!Array.isArray(result.items) || result.has_missing_conversations ||
                (typeof result.total === 'number' && result.items.length < limit && conversations.length + (result.items?.length ?? 0) < result.total))) {
                throw new Error('Exporter returned an incomplete list')
            }
            if (!result.items) {'''),
])
api_file=base/'src/api.ts'
api_file.write_text("import { managerActive as checkManagerFlag } from './personal/manager'\n" + api_file.read_text(encoding='utf-8'),encoding='utf-8')
(base/'tests/manager-dialog.test.tsx').write_text((root/'tests/manager-dialog.test.tsx').read_text(encoding='utf-8-sig'), encoding='utf-8')

# Keep Exporter's queue mounted in a nonmodal status panel on dedicated sync tabs.
edit('src/ui/ExportDialog.tsx', [
    ("import { managerActive, desktop,", """import { createPortal } from 'preact/compat'
import { managerActive, closeDesktopRequest, desktop,"""),
    ("    const startDelivery = useRef(false)", """    const startDelivery = useRef(false)
    const [deliveryState, setDeliveryState] = useState<'listing' | 'exporting' | 'done' | 'failed'>('listing')"""),
    ("                        if (wanted.length && alive()) {", """                        if (alive()) setDeliveryState(wanted.length ? 'exporting' : 'done')
                        if (wanted.length && alive()) {"""),
    ("    const probeLabel = probeStatus", """    const latestProgress = useRef(progress)
    latestProgress.current = progress
    useEffect(() => {
        if (!managerActive || deliveryState !== 'exporting') return
        const report = () => {
            const { completed, currentStatus, rateLimitWaitSecs } = latestProgress.current
            void desktop('progress', { completed, currentStatus, rateLimitWaitSecs }).catch(() => {})
        }
        const timer = setInterval(report, 10000)
        return () => clearInterval(timer)
    }, [deliveryState])

    if (managerActive) {
        const finished = deliveryState === 'done'
        const failed = !!error || deliveryState === 'failed'
        const summary = failed ? (error || '部分正文交付失败，可以回会话簿重试')
            : finished ? '同步完成，可以关闭此标签页'
                : deliveryState === 'listing' ? '正在读取会话清单'
                    : progress.currentStatus === 'rate_limited'
                        ? '正在按 Exporter 的速率限制等待' + (progress.rateLimitWaitSecs == null ? '' : '（' + progress.rateLimitWaitSecs + ' 秒）')
                        : '已读取正文 ' + progress.completed + ' / ' + progress.total
        return (
            <aside aria-label="会话簿同步" style={{position:'fixed', bottom:16, right:16, zIndex:2147483646, padding:'10px 14px', border:'1px solid #bbc9bd', borderRadius:8, background:'#f7faf7', color:'#203c2b', font:'14px system-ui', display:'flex', alignItems:'center', gap:12}}>
                <span role="status">{summary}</span>
                <button type="button" className="ce-button ce-button-neutral" onClick={() => {
                    if (!finished && !failed) {
                        cancelExport()
                        void desktop('error', {message:'已取消，已保存的正文可用于下次增量同步。'}).catch(() => {})
                    }
                    closeDesktopRequest()
                    onClose()
                }}>{finished || failed ? '收起' : '取消同步'}</button>
            </aside>
        )
    }

    const probeLabel = probeStatus"""),
    ("    const onChange = (value: boolean) => {", """    if (managerActive) return open ? createPortal(<DialogContent format={format} onClose={() => onOpenChange(false)} />, document.body) : null
    const onChange = (value: boolean) => {"""),
])

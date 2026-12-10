// @vitest-environment happy-dom
import { render } from 'preact'
import { act } from 'preact/test-utils'
import { expect, it, vi } from 'vitest'
import type { ApiConversationItem, ApiConversationWithId } from '../src/api'

const { catalog, normalExport, full, detail, projectPages, mode } = vi.hoisted(() => {
    const row = (id: string, gizmo_id?: string) => ({ id, title: id, create_time: 1, update_time: 2, gizmo_id })
    const rows = [row('existing', 'project-a'), row('changed'), row('regular-gpt', 'custom-gpt'), row('conflict', 'project-a')]
    return {
        catalog: vi.fn(async (_action: string, _payload: {rows: Record<string, unknown>[]}) => ({ wanted: ['changed'] })),
        mode: { manager: true },
        normalExport: vi.fn(async (_format: string, records: { id: string }[]) => ({ succeeded: records, failed: [] })),
        full: vi.fn(async (_project: unknown, _limit: number, onBatch: (items: ApiConversationItem[]) => void) => {
            onBatch(rows)
            return rows
        }),
        detail: vi.fn(async (id: string) => ({ id, mapping: {}, update_time: 2 })),
        projectPages: vi.fn(async (_projects: unknown, _inMain: unknown, _limit: unknown, _batch: unknown,
            observe?: (projectId: string, items: ApiConversationItem[]) => void) => {
            const hidden = row('hidden')
            observe?.('project-b', [row('changed'), hidden, row('conflict')])
            return [hidden]
        }),
    }
})
vi.mock('../src/personal/manager', async importOriginal => ({
    ...await importOriginal<typeof import('../src/personal/manager')>(),
    get managerActive() { return mode.manager }, desktop: catalog,
}))
vi.mock('../src/exporter/json', async importOriginal => ({
    ...await importOriginal<typeof import('../src/exporter/json')>(),
    exportAllToOfficialJson: normalExport,
}))
vi.mock('../src/api', async importOriginal => ({
    ...await importOriginal<typeof import('../src/api')>(),
    fetchProjects: async () => [
        {id:'project-a', display:{name:'Course'}}, {id:'project-b', display:{name:'Tournament'}},
    ],
    fetchHiddenProjectConversations: projectPages,
    fetchAllConversations: full, fetchConversation: detail,
}))
vi.mock('vite-plugin-monkey/dist/client', () => ({
    unsafeWindow: globalThis, monkeyWindow: globalThis, GM_info: {}, GM_getValue: undefined,
    GM_deleteValue: undefined, GM_setValue: undefined, GM_xmlhttpRequest: undefined,
}))
it('delivers the full catalog and automatically exports only revisions requested by the desktop', async () => {
    const { ExportDialog } = await import('../src/ui/ExportDialog')
    const root = document.createElement('div')
    document.body.append(root)
    try {
        await act(async () => render(<ExportDialog format="json" open onOpenChange={() => {}} />, root))
        await vi.waitFor(() => expect(document.body.textContent).toContain('同步完成'), { timeout: 5000 })
        expect(document.querySelector('dialog')).toBeNull()
        expect(document.querySelectorAll('input[type=checkbox], select')).toHaveLength(0)
        expect(document.querySelector('aside[aria-label="会话簿同步"]')).toBeTruthy()
        const entry = catalog.mock.calls.find(([action]) => action === 'catalog')
        expect(entry).toBeDefined()
        const byId = new Map(entry![1].rows.map(r => [r.id, r]))
        expect(byId.size).toBe(5)
        expect(byId.get('existing')).toMatchObject({ project_id:'project-a', project_name:'Course' })
        for (const id of ['changed','hidden'])
            expect(byId.get(id)).toMatchObject({ project_id:'project-b', project_name:'Tournament' })
        for (const id of ['regular-gpt','conflict']) {
            expect(byId.get(id)).not.toHaveProperty('project_id')
            expect(byId.get(id)).not.toHaveProperty('project_name')
        }
        expect(projectPages).toHaveBeenCalledTimes(1)
        expect(detail.mock.calls).toEqual([['changed']])
        expect(catalog.mock.calls.filter(([action]) => action === 'record')).toEqual([['record', expect.objectContaining({ id: 'changed' })]])
    } finally { render(null, root); root.remove() }
})

it('observes native project membership before filtering out chats already in the main list', async () => {
    const api = await vi.importActual<typeof import('../src/api')>('../src/api')
    const observed = vi.fn()
    let projectRequests = 0
    const item = {id:'also-in-main',title:'chat',create_time:1}
    vi.stubGlobal('fetch', async (input: string | URL) => {
        const url = String(input)
        if (url.includes('/api/auth/session')) return Response.json({accessToken:'fixture'})
        if (url.includes('/accounts/check/')) return Response.json({accounts:{}})
        if (url.includes('/conversations')) {
            projectRequests++
            return Response.json({items:[item],cursor:null})
        }
        throw new Error('Unexpected request in the isolated project listing')
    })
    try {
        const project = {id:'p',organization_id:'fixture',display:{name:'Course',description:''}}
        const hidden = await api.fetchHiddenProjectConversations([project], () => true, 10, undefined, observed)
        expect(hidden).toEqual([])
        expect(observed).toHaveBeenCalledWith('p', [item])
        expect(projectRequests).toBe(1)
    } finally { vi.unstubAllGlobals() }
})

it('saves cached and fresh bodies in the desktop priority order before a later 429 pauses the native queue', async () => {
    const { ExportDialog } = await import('../src/ui/ExportDialog')
    const { RateLimitError } = await import('../src/api')
    const root = document.createElement('div')
    document.body.append(root)
    try {
        // Prime the native cache in this test so the assertion also holds when run on its own.
        await act(async () => render(<ExportDialog key="prime" format="json" open onOpenChange={() => {}} />, root))
        await vi.waitFor(() => expect(document.body.textContent).toContain('同步完成'))
        catalog.mockClear()
        detail.mockClear()
        const saved: string[] = []
        catalog.mockImplementation(async (action, payload) => {
            if (action === 'record') saved.push((payload as unknown as { id: string }).id)
            return { wanted: ['changed', 'hidden', 'existing'] }
        })
        detail.mockImplementation(async id => {
            if (id === 'existing') throw new RateLimitError('75')
            return { id, mapping: {}, update_time: 2 }
        })
        await act(async () => render(<ExportDialog key="limited" format="json" open onOpenChange={() => {}} />, root))
        await vi.waitFor(() => expect(document.body.textContent).toMatch(/等待（\d+ 秒）/))
        expect(saved).toEqual(['changed', 'hidden'])
        expect(detail.mock.calls).toEqual([['hidden'], ['existing']])
        expect(document.body.textContent).not.toContain('同步完成')
        await act(async () => document.querySelector<HTMLButtonElement>('aside button')!.click())
    } finally {
        catalog.mockReset()
        detail.mockReset()
        render(null, root)
        root.remove()
    }
})

it('retries an unconfirmed ACK at the batch boundary and reports an isolated permanent delivery failure', async () => {
    const { createRecordDelivery } = await import('../src/personal/manager')
    const record = (id: string) => ({ id, title: id }) as ApiConversationWithId
    const stored = new Set<string>()
    const writes = vi.fn(async (row: ApiConversationWithId) => {
        if (row.id === 'offline') throw new Error('unavailable')
        const first = !stored.has(row.id)
        stored.add(row.id)
        if (row.id === 'no-ack' && first) throw new Error('lost ACK after storing')
    })
    const delivery = createRecordDelivery(writes)
    const rows = ['ok', 'no-ack', 'offline'].map(record)
    await delivery.save(rows[0])
    await expect(delivery.save(rows[1])).rejects.toThrow('lost ACK')
    const result = await delivery.batch('local', rows)
    expect(result.succeeded.map(row => row.id)).toEqual(['ok', 'no-ack'])
    expect(result.failed.map(row => row.id)).toEqual(['offline'])
    expect(writes.mock.calls.map(([row]) => row.id)).toEqual(['ok', 'no-ack', 'no-ack', 'offline'])
    expect([...stored]).toEqual(['ok', 'no-ack'])
})

it('keeps a normal user-selected JSON export on the native download path with zero desktop deliveries', async () => {
    mode.manager = false
    catalog.mockClear()
    const { ExportDialog } = await import('../src/ui/ExportDialog')
    const root = document.createElement('div')
    document.body.append(root)
    try {
        await act(async () => render(<ExportDialog format="json" open onOpenChange={() => {}} />, root))
        const check = '.ce-select-list .ce-select-item input[type=checkbox]'
        await vi.waitFor(() => expect(document.querySelector(check)).toBeTruthy())
        const box = document.querySelector<HTMLInputElement>(check)!
        const select = document.querySelector<HTMLSelectElement>('select.ce-select:has(option[value="JSON"])')!
        expect([...select.options].map(option => option.value)).not.toContain('Conversation Manager')
        box.checked = true
        select.value = 'JSON'
        await act(async () => {
            box.dispatchEvent(new Event('change', { bubbles: true }))
            select.dispatchEvent(new Event('change', { bubbles: true }))
        })
        const button = document.querySelector<HTMLButtonElement>('.ce-action-buttons .ce-button-green')!
        expect(button.disabled).toBe(false)
        await act(async () => button.click())
        await vi.waitFor(() => expect(normalExport).toHaveBeenCalledTimes(1))
        expect(catalog).not.toHaveBeenCalled()
    } finally { render(null, root); root.remove(); mode.manager = true }
})

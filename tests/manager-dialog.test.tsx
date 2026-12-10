// @vitest-environment happy-dom
import { render } from 'preact'
import { act } from 'preact/test-utils'
import { expect, it, vi } from 'vitest'

const { catalog, record, full, detail } = vi.hoisted(() => {
    const rows = ['existing', 'changed'].map(id => ({ id, title: id, create_time: 1, update_time: 2 }))
    return {
        catalog: vi.fn(async () => ({ wanted: ['changed'] })),
        record: vi.fn(async (_format: string, records: { id: string }[]) => ({ succeeded: records, failed: [] })),
        full: vi.fn(async () => rows),
        detail: vi.fn(async (id: string) => ({ id, mapping: {}, update_time: 2 })),
    }
})
vi.mock('../src/personal/manager', () => ({
    managerActive: true, localFormat: 'Conversation Manager', desktop: catalog,
    deliverRecords: record,
}))
vi.mock('../src/api', async importOriginal => ({
    ...await importOriginal<typeof import('../src/api')>(),
    fetchProjects: async () => [], fetchHiddenProjectConversations: async () => [],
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
        await vi.waitFor(() => expect(record).toHaveBeenCalledTimes(1), { timeout: 5000 })
        expect(document.querySelector('dialog')).toBeNull()
        expect(document.querySelectorAll('input[type=checkbox], select')).toHaveLength(0)
        expect(document.querySelector('aside[aria-label="会话簿同步"]')).toBeTruthy()
        expect(catalog).toHaveBeenCalledWith('catalog', { rows: expect.arrayContaining([
            expect.objectContaining({ id: 'existing' }), expect.objectContaining({ id: 'changed' }),
        ]) })
        expect(detail.mock.calls).toEqual([['changed']])
        expect(record.mock.calls[0]).toEqual(expect.arrayContaining([[expect.objectContaining({ id: 'changed' })]]))
    } finally { render(null, root); root.remove() }
})

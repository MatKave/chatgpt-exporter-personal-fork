import type { ApiConversationWithId } from '../api'
import type { BatchExportResult } from '../utils/exportTarget'
import { GM_xmlhttpRequest } from 'vite-plugin-monkey/dist/client'

// A ticket is created by the desktop button and is never sent to a remote host.
const page = typeof location === 'undefined' ? null : location
const fragment = page?.hash?.match(/^#cm-export=([0-9a-f]{64})$/)
const managerTicket = page?.origin === 'https://chatgpt.com' && page.pathname === '/' && page.search === '?conversation-manager=1' ? fragment?.[1] : undefined
export const localFormat = 'Conversation Manager'
export let managerActive = false
let claimed = false

export async function desktop<T>(action: 'hello' | 'catalog' | 'record' | 'progress' | 'error', payload: unknown): Promise<T> {
    if (!managerTicket) throw new Error('没有本机同步任务')
    return new Promise((resolve, reject) => {
        GM_xmlhttpRequest({
            method: 'POST',
            url: 'http://127.0.0.1:43129/exporter/' + action,
            headers: { 'Content-Type': 'application/json', 'X-CM-Ticket': managerTicket },
            data: JSON.stringify(payload),
            anonymous: true,
            timeout: 90000,
            onload(response) {
                try {
                    const result = JSON.parse(response.responseText)
                    if (response.status !== 200) throw new Error(result.error || '会话簿未接受交付')
                    resolve(result as T)
                } catch (error) { reject(error) }
            },
            onerror() { reject(new Error('无法连接本机会话簿')) },
            ontimeout() { reject(new Error('本机交付超时')) },
        })
    })
}

export async function claimDesktopRequest() {
    if (!managerTicket || claimed) return false
    claimed = true
    try { await desktop('hello', {}); managerActive = true; return true } catch { return false }
}

export function createRecordDelivery(send: (record: ApiConversationWithId) => Promise<unknown>) {
    const acknowledged = new Set<string>()
    async function save(record: ApiConversationWithId) {
        if (acknowledged.has(record.id)) return
        await send(record)
        acknowledged.add(record.id)
    }
    async function batch(_format: string, records: ApiConversationWithId[]): Promise<BatchExportResult> {
        const result: BatchExportResult = { succeeded: [], failed: [] }
        for (const record of records) {
            try {
                await save(record)
                result.succeeded.push(record)
            } catch (error) {
                result.failed.push({ id: record.id, title: record.title || record.id, reason: String(error) })
            }
        }
        return result
    }
    return { save, batch }
}

export function closeDesktopRequest() {
    managerActive = false
}

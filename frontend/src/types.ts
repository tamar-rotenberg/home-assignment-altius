export interface Citation {
  filename: string
  reporting_period: string | null
  source_page_url: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations?: Citation[]
}

export type SyncPhaseStatus = 'idle' | 'running' | 'success' | 'failed'

export interface SyncStatus {
  status: SyncPhaseStatus
  phase: string
  started_at: string | null
  finished_at: string | null
  pages_visited: number
  documents_discovered: number
  documents_downloaded: number
  documents_skipped: number
  documents_failed: number
  error: string | null
}

import { useEffect, useRef, useState } from 'react'
import { SyncAlreadyRunningError, getSyncStatus, startSync } from '../api'
import type { SyncStatus } from '../types'

const POLL_INTERVAL_MS = 1500

function formatCounts(status: SyncStatus): string {
  const parts = [`${status.documents_downloaded} downloaded`]
  if (status.documents_skipped > 0) parts.push(`${status.documents_skipped} already known`)
  if (status.documents_failed > 0) parts.push(`${status.documents_failed} failed`)
  return parts.join(' · ')
}

export function SyncBar() {
  const [status, setStatus] = useState<SyncStatus | null>(null)
  const intervalRef = useRef<number | null>(null)

  const stopPolling = () => {
    if (intervalRef.current !== null) {
      window.clearInterval(intervalRef.current)
      intervalRef.current = null
    }
  }

  const refreshStatus = async () => {
    try {
      const next = await getSyncStatus()
      setStatus(next)
      if (next.status !== 'running') {
        stopPolling()
      }
    } catch (error) {
      console.error('Failed to fetch sync status:', error)
    }
  }

  useEffect(() => {
    refreshStatus()
    return stopPolling
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const startPolling = () => {
    stopPolling()
    intervalRef.current = window.setInterval(refreshStatus, POLL_INTERVAL_MS)
  }

  const handleClick = async () => {
    try {
      const next = await startSync()
      setStatus(next)
      startPolling()
    } catch (error) {
      if (error instanceof SyncAlreadyRunningError) {
        // Someone else (another tab/user) already kicked one off — just
        // adopt its progress instead of surfacing an error.
        await refreshStatus()
        startPolling()
        return
      }
      console.error('Failed to start sync:', error)
    }
  }

  const isRunning = status?.status === 'running'

  return (
    <div className="sync-bar">
      <button className="sync-bar__button" onClick={handleClick} disabled={isRunning}>
        {isRunning ? 'Syncing…' : 'Sync now'}
      </button>

      {status && status.status !== 'idle' && (
        <div className={`sync-bar__status sync-bar__status--${status.status}`}>
          <span className="sync-bar__dot" />
          {status.status === 'running' && <span>{status.phase}</span>}
          {status.status === 'success' && <span>Synced — {formatCounts(status)}</span>}
          {status.status === 'failed' && <span>Sync failed — {status.error ?? 'unknown error'}</span>}
        </div>
      )}
    </div>
  )
}

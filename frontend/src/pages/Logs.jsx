import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useConfig } from '../configContext'
import axios from '../axios'
import { parseLogLine, prettyBody } from '../logParser'
import './Logs.css'

const MAX_LINES = 2000
const INITIAL_LINES = 200

function statusClass(status) {
  if (!status) return 'badge text-bg-secondary'
  if (status >= 500) return 'badge text-bg-danger'
  if (status >= 400) return 'badge text-bg-warning'
  if (status >= 300) return 'badge text-bg-info'
  return 'badge text-bg-success'
}

function methodClass(method) {
  switch ((method || '').toUpperCase()) {
    case 'GET': return 'badge text-bg-primary'
    case 'POST': return 'badge text-bg-success'
    case 'PUT':
    case 'PATCH': return 'badge text-bg-warning'
    case 'DELETE': return 'badge text-bg-danger'
    default: return 'badge text-bg-secondary'
  }
}

const LEVEL_CLASS = {
  DEBUG: 'badge text-bg-secondary',
  INFO: 'badge text-bg-info',
  WARNING: 'badge text-bg-warning',
  ERROR: 'badge text-bg-danger',
  CRITICAL: 'badge text-bg-danger',
}

const OUTPUT_CLASS = {
  STDOUT: 'badge text-bg-secondary',
  STDERR: 'badge text-bg-danger',
}

function messageClass(line) {
  if (line.kind === 'output') return line.stream === 'STDERR' ? ' log-msg-error' : ''
  if (line.level === 'ERROR' || line.level === 'CRITICAL') return ' log-msg-error'
  if (line.level === 'WARNING') return ' log-msg-warn'
  return ''
}

function formatSize(bytes) {
  if (!bytes) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export default function Logs() {
  const config = useConfig()
  const [files, setFiles] = useState([])
  const [file, setFile] = useState('current')
  const [streamFile, setStreamFile] = useState('')
  const [entries, setEntries] = useState([])
  const [live, setLive] = useState(true)
  const [connected, setConnected] = useState(false)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState('')
  const [autoScroll, setAutoScroll] = useState(true)
  const [expanded, setExpanded] = useState(null)

  const scrollRef = useRef(null)
  const seq = useRef(0)

  const toEntry = useCallback((raw) => {
    seq.current += 1
    return { id: seq.current, raw, parsed: parseLogLine(raw) }
  }, [])

  const loadFiles = useCallback(() => {
    if (!config) return
    axios.get(`${config.API_BASE_URL}logs/files`)
      .then((res) => setFiles(Array.isArray(res.data?.files) ? res.data.files : []))
      .catch((err) => setError(err?.message || 'Failed to list log files'))
  }, [config])

  useEffect(() => { loadFiles() }, [loadFiles])

  // Live tail over Server-Sent Events. EventSource cannot send an Authorization
  // header, so the stream is consumed with fetch() + a ReadableStream reader.
  useEffect(() => {
    if (!live || !config) return undefined

    const controller = new AbortController()
    let active = true

    const handleFrame = (frame) => {
      let event = 'message'
      const data = []
      frame.split('\n').forEach((line) => {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
      })
      if (!data.length) return

      let payload
      try {
        payload = JSON.parse(data.join('\n'))
      } catch {
        return
      }

      if (event === 'init') {
        setStreamFile(payload.file || '')
        setEntries((payload.lines || []).map(toEntry))
      } else if (event === 'lines') {
        if (payload.file) setStreamFile(payload.file)
        if (payload.lines?.length) {
          setEntries((prev) => {
            const next = prev.concat(payload.lines.map(toEntry))
            return next.length > MAX_LINES ? next.slice(next.length - MAX_LINES) : next
          })
        }
      } else if (event === 'rotate' || event === 'reset') {
        setStreamFile(payload.file || '')
        setEntries([])
      }
    }

    const run = async () => {
      const params = new URLSearchParams({ file, lines: String(INITIAL_LINES) })
      const res = await fetch(`${config.API_BASE_URL}logs/stream?${params}`, {
        headers: { Authorization: `Bearer ${localStorage.token || ''}` },
        cache: 'no-store',
        signal: controller.signal,
      })
      if (!res.ok || !res.body) {
        const detail = await res.text().catch(() => '')
        throw new Error(`Stream failed: HTTP ${res.status}${detail ? ` — ${detail}` : ''}`)
      }

      setConnected(true)
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, '\n')
        let sep
        while ((sep = buffer.indexOf('\n\n')) >= 0) {
          const frame = buffer.slice(0, sep)
          buffer = buffer.slice(sep + 2)
          if (active) handleFrame(frame)
        }
      }
      if (active) setConnected(false)
    }

    run().catch((err) => {
      if (!active || err?.name === 'AbortError') return
      setConnected(false)
      setError(err?.message || 'Live stream failed')
    })

    return () => {
      active = false
      controller.abort()
      setConnected(false)
    }
  }, [live, file, config, toEntry])

  useEffect(() => {
    const el = scrollRef.current
    if (el && autoScroll) el.scrollTop = el.scrollHeight
  }, [entries, autoScroll])

  const visible = useMemo(() => {
    const needle = filter.trim().toLowerCase()
    if (!needle) return entries
    return entries.filter((entry) => entry.raw.toLowerCase().includes(needle))
  }, [entries, filter])

  const currentName = useMemo(() => {
    const current = files.find((f) => f.current)
    return current ? current.name : ''
  }, [files])

  return (
    <div className='container-fluid p-3'>
      <div className='d-flex flex-wrap align-items-center gap-2 mb-2'>
        <h3 className='mb-0 me-1'>Logs</h3>
        <span className={live && connected ? 'badge text-bg-success' : live ? 'badge text-bg-secondary' : 'badge text-bg-warning text-dark'}>
          {live ? (connected ? 'live' : 'connecting…') : 'paused'}
        </span>
        <span className='text-muted small'>
          {streamFile || file} · {entries.length} lines
          {filter.trim() ? ` · ${visible.length} matched` : ''}
        </span>

        <div className='ms-auto d-flex flex-wrap align-items-center gap-2'>
          <select
            className='form-select form-select-sm'
            style={{ width: 200 }}
            value={file}
            onChange={(e) => { setExpanded(null); setError(''); setFile(e.target.value) }}
            title='Log file to display'
          >
            <option value='current'>Current ({currentName || 'today'})</option>
            {files.filter((f) => !f.current).map((f) => (
              <option key={f.name} value={f.name}>{f.name} · {formatSize(f.size)}</option>
            ))}
          </select>
          <button className={`btn btn-sm ${live ? 'btn-outline-warning' : 'btn-outline-success'}`} onClick={() => { setError(''); setLive((v) => !v) }}>
            {live ? 'Pause' : 'Resume'}
          </button>
          <button className='btn btn-sm btn-outline-secondary' onClick={() => { setEntries([]); setExpanded(null) }}>
            Clear
          </button>
          <div className='form-check form-switch mb-0'>
            <input
              className='form-check-input'
              type='checkbox'
              id='logs-autoscroll'
              checked={autoScroll}
              onChange={(e) => setAutoScroll(e.target.checked)}
            />
            <label className='form-check-label small' htmlFor='logs-autoscroll'>Auto-scroll</label>
          </div>
          <button className='btn btn-sm btn-outline-secondary' onClick={loadFiles} title='Reload log file list'>↻</button>
        </div>
      </div>

      <input
        className='form-control form-control-sm mb-2'
        placeholder='Filter by method, path, status or any text in the line…'
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
      />

      {error && <div className='alert alert-danger py-2 small mb-2'>{error}</div>}

      <div className='log-viewer border rounded' ref={scrollRef}>
        {visible.length === 0 && (
          <div className='p-3 text-secondary'>
            {entries.length === 0 ? 'No log lines yet.' : 'No line matches the filter.'}
          </div>
        )}

        {visible.map((entry) => {
          const line = entry.parsed
          const isOpen = expanded === entry.id

          if (line.kind === 'api') {
            const hasDetail = line.req !== undefined || line.resp !== undefined
            return (
              <div key={entry.id} className='log-entry'>
                <div
                  className={`log-row d-flex align-items-center gap-2 px-2 py-1${hasDetail ? ' log-row-clickable' : ''}`}
                  onClick={hasDetail ? () => setExpanded(isOpen ? null : entry.id) : undefined}
                  title={hasDetail ? 'Click to show request / response' : undefined}
                >
                  <span className='log-time'>{line.time}</span>
                  <span className={`${methodClass(line.method)} log-method`}>{line.method}</span>
                  <span className='log-path flex-grow-1 text-truncate'>{line.path}</span>
                  <span className={statusClass(line.status)}>{line.status}</span>
                  <span className='log-duration'>{line.ms} ms</span>
                  <span className='log-caret'>{hasDetail ? (isOpen ? '▾' : '▸') : ''}</span>
                </div>

                {isOpen && (
                  <div className='px-3 pb-2 pt-1'>
                    <div className='log-meta'>
                      reqCT: {line.reqCT || '—'} · respCT: {line.respCT || '—'}
                    </div>
                    {line.req !== undefined && (
                      <>
                        <div className='log-meta mt-1'>Request</div>
                        <pre className='log-pre'>{prettyBody(line.req)}</pre>
                      </>
                    )}
                    {line.resp !== undefined && (
                      <>
                        <div className='log-meta mt-1'>Response</div>
                        <pre className='log-pre'>{prettyBody(line.resp)}</pre>
                      </>
                    )}
                  </div>
                )}
              </div>
            )
          }

          if (line.kind === 'log' || line.kind === 'output') {
            const isLog = line.kind === 'log'
            const badge = isLog
              ? (LEVEL_CLASS[line.level] || 'badge text-bg-secondary')
              : (OUTPUT_CLASS[line.stream] || 'badge text-bg-secondary')
            return (
              <div key={entry.id} className='log-entry'>
                <div
                  className='log-row log-row-clickable d-flex align-items-center gap-2 px-2 py-1'
                  onClick={() => setExpanded(isOpen ? null : entry.id)}
                  title='Click to show the full line'
                >
                  <span className='log-time'>{line.time}</span>
                  <span className={`${badge} log-level`}>{isLog ? line.level : line.stream}</span>
                  {isLog && <span className='log-source text-truncate' title={line.source}>{line.source}</span>}
                  <span className={`log-message flex-grow-1 text-truncate${messageClass(line)}`}>{line.message}</span>
                  <span className='log-caret'>{isOpen ? '▾' : '▸'}</span>
                </div>

                {isOpen && (
                  <div className='px-3 pb-2 pt-1'>
                    <pre className='log-pre'>{line.raw}</pre>
                  </div>
                )}
              </div>
            )
          }

          // Continuation lines (tracebacks, warnings) and anything else.
          return (
            <div key={entry.id} className='log-entry'>
              <div className='log-raw px-2 py-1'>{entry.raw}</div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

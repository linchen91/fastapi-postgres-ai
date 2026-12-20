// Parsing helpers for the lines in logs/<YYYY-MM-DD>.log (see app_logging.py).
//
// Three line shapes are recognised; anything else (traceback continuation
// lines, warnings, ...) is kept as a raw line:
//
//   API I/O : 2026-12-20 10:00:00,123 | GET /users/ - 200 (12 ms) | reqCT= | respCT=application/json | req=… | resp=…
//   logging : 2026-12-20 10:00:00,123 | INFO routers.news: Traffic cache pre-warmed: 5 messages
//   output  : 2026-12-20 10:00:00,123 | STDOUT: some print output

const API_RE = /^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) \| (\S+) (\S+) - (\d{3}) \((\d+) ms\)(.*)$/
const LOG_RE = /^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) \| (DEBUG|INFO|WARNING|ERROR|CRITICAL)\s+([^\s:]+): (.*)$/
const OUTPUT_RE = /^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) \| (STDOUT|STDERR): (.*)$/

const API_FIELDS = ['reqCT', 'respCT', 'req', 'resp']

function parseApiLine(raw, match) {
  const [, time, method, path, status, ms, rest] = match
  const entry = { raw, kind: 'api', time, method, path, status: Number(status), ms: Number(ms) }

  // Bodies may contain " | " themselves, so slice between the known markers
  // instead of splitting on the separator.
  const starts = API_FIELDS.map((key) => rest.indexOf(` | ${key}=`))
  API_FIELDS.forEach((key, i) => {
    if (starts[i] < 0) return
    const from = starts[i] + key.length + 4
    const next = starts.slice(i + 1).find((pos) => pos >= 0)
    entry[key] = rest.slice(from, next === undefined ? undefined : next)
  })
  return entry
}

export function parseLogLine(raw) {
  let match = API_RE.exec(raw)
  if (match) return parseApiLine(raw, match)

  match = LOG_RE.exec(raw)
  if (match) {
    const [, time, level, source, message] = match
    return { raw, kind: 'log', time, level, source, message }
  }

  match = OUTPUT_RE.exec(raw)
  if (match) {
    const [, time, stream, message] = match
    return { raw, kind: 'output', time, stream, message }
  }

  return { raw, kind: 'raw' }
}

export function prettyBody(text) {
  const value = (text || '').trim()
  if (!value || (!value.startsWith('{') && !value.startsWith('['))) return text
  try {
    return JSON.stringify(JSON.parse(value), null, 2)
  } catch {
    return text
  }
}

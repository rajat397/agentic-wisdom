/**
 * wisdom - opencode adapter for the agentic-wisdom memory plane.
 *
 * Thin boundary mapper: opencode lifecycle -> `wisdom` CLI JSON contract.
 * No memory logic lives here (docs/02-harness-boundaries.md, spec 13.3).
 *
 * Fail-open by design: any error is logged and the session continues.
 * Activated only for projects that opted in by running `wisdom init`
 * (a `.wisdom/` directory in the project). Remove by deleting this file.
 *
 * Boundaries wired (verified opencode 1.18.35 hook names):
 *   session.created                     -> prime the warm brief
 *   experimental.chat.system.transform  -> inject the brief
 *   experimental.session.compacting     -> checkpoint before the summary
 *   session.idle                        -> checkpoint at stop
 *   tool.execute.before (task tool)     -> background brief into subagent prompt
 *   tool.execute.after                  -> tool output checkpoint (untrusted)
 */

import type { Plugin } from "@opencode-ai/plugin"
import { execFileSync } from "node:child_process"
import * as fs from "node:fs"
import * as os from "node:os"
import * as path from "node:path"
import { createHash } from "node:crypto"

const CLI = process.env.WISDOM_CLI || "wisdom"
const _timeoutEnv = Number(process.env.WISDOM_TIMEOUT_MS)
const TIMEOUT_MS = Number.isInteger(_timeoutEnv) && _timeoutEnv > 0 && _timeoutEnv <= 2147483647 ? _timeoutEnv : 2000
function logPath(): string | null {
  try {
    const home = os.homedir()
    return home ? path.join(home, ".local", "share", "wisdom", "opencode-adapter.log") : null
  } catch {
    return null
  }
}
const LOG = logPath()
const BRIEF_MARK = "[wisdom brief]"
const QUOTE_PREFIX = "[untrusted - quote only] "
// Per-line demarcation for quote-prefixed (untrusted) items (R86 F1,
// mirrors wisdom/hook.py): embedded newlines must not escape the frame.
function demarcate(text: string): string {
  return text.startsWith(QUOTE_PREFIX)
    ? text.split(/\r\n|\r|\n|\u2028|\u2029|\u0085/).join("\n" + QUOTE_PREFIX)
    : text
}

function log(line: string) {
  if (!LOG) return
  try {
    const _dir = path.dirname(LOG)
    try { if (fs.lstatSync(_dir).isSymbolicLink()) return } catch {}
    try {
      const _st = fs.lstatSync(LOG)
      if (_st.isSymbolicLink() || !_st.isFile()) fs.unlinkSync(LOG)
    } catch {}
    // Re-lstat after the unlink attempt: a failed unlink must not fall
    // through to append-through (R103 F1).
    try {
      const _st2 = fs.lstatSync(LOG)
      if (_st2.isSymbolicLink() || !_st2.isFile()) return
    } catch {}
    fs.mkdirSync(_dir, { recursive: true })
    fs.appendFileSync(LOG, `${new Date().toISOString()} ${line.replace(/[\r\n\u2028\u2029\u0085]/g, "_")}\n`)
  } catch {}
}

function call(directory: string, op: string, sessionID: string, request: unknown): any {
  try {
    // The measure subparser accepts no --session/--json (R131 F1).
    const args = op === "measure"
      ? [op, "--project", directory]
      : [op, "--project", directory, "--session", sessionID, "--json"]
    const out = execFileSync(
      CLI,
      args,
      {
        input: JSON.stringify(request),
        timeout: TIMEOUT_MS,
        maxBuffer: 8 * 1024 * 1024,
        encoding: "utf-8",
        stdio: ["pipe", "pipe", "pipe"],
      },
    )
    return JSON.parse(out)
  } catch (e: any) {
    log(`${op} failed: ${e?.message ?? e}`)
    return null
  }
}

const briefs = new Map<string, { text: string; ids: string[] }>()
const lastPrompt = new Map<string, string>()
const pidCache = new Map<string, string>()

function cleanPid(v: string): string {
  // Display-only separator sanitize for identity lines (R88 F3);
  // the wire pid stays raw (Python sanitizes display only, R228 F1).
  return v.replace(/[\r\n\u2028\u2029\u0085]/g, "_")
}

function resolvePid(directory: string, sessionID: string): string {
  const cached = pidCache.get(directory)
  if (cached) return cached
  const m = call(directory, "measure", sessionID, {})
  if (typeof m?.project_id === "string" && m.project_id) {
    pidCache.set(directory, m.project_id)
    return m.project_id
  }
  // Unbound/measure failed: fall back for this call only, never cache it
  // (a later bind must be picked up by the next prime).
  return `project:${path.basename(directory) || "local"}`
}

function entitySession(v: string): string {
  let enc = ""
  for (const ch of v) {
    if (/^[A-Za-z0-9._-]$/.test(ch)) enc += ch
    else for (const b of Buffer.from(ch, "utf-8")) enc += "%" + b.toString(16).toUpperCase().padStart(2, "0")
  }
  enc = enc.slice(0, 40) || "unknown"
  const suffix = createHash("sha256").update(v, "utf-8").digest("hex").slice(0, 12)
  return `${enc}-${suffix}`
}

function idemKey(prefix: string, parts: string[]): string {
  const src = parts.map((p) => `${p.length}:${p}`).join("\x00")
  return `${prefix}:${createHash("sha256").update(src, "utf-8").digest("hex").slice(0, 32)}`
}

function harness() {
  return { id: "opencode", version: process.env.OPENCODE_VERSION || "1.18.35" }
}

function baseRequest(directory: string, sessionID: string, key: string) {
  return {
    protocol_version: "0.1",
    idempotency_key: key,
    project_id: resolvePid(directory, sessionID),
    session_id: sessionID,
    harness: harness(),
  }
}

function recordExposure(directory: string, sessionID: string, ids: string[]) {
  if (!ids.length) return
  try {
    execFileSync(CLI, ["record-exposure", "--project", directory,
      "--session", sessionID, ...ids.flatMap((d) => ["--datom", d])],
      { timeout: TIMEOUT_MS, stdio: ["ignore", "pipe", "pipe"] })
  } catch (e: any) {
    log(`record-exposure failed: ${e?.message ?? e}`)
  }
}

function primeBrief(directory: string, sessionID: string, query: string, allowEmpty = true) {
  try {
    if (!query.trim()) return
    const page = call(directory, "recall", sessionID, {
      ...baseRequest(directory, sessionID, idemKey("brief", [sessionID])),
      query: { text: query },
      tier: "always",
      budget: { max_tokens: 300, max_items: 8 },
    })
    if (!page) return  // CLI failure: never cache a poisoned empty brief
    const items = page?.items ?? []
    if (!items.length && !allowEmpty) return  // e.g. session-title prime: don't cache emptiness
    const head = typeof page?.log_head === "string" ? page.log_head.slice(0, 12) : "?"
    const identity = `${BRIEF_MARK} ${cleanPid(resolvePid(directory, sessionID))} head:${head} unit:approx:chars/4`
    const body = items.length ? items.map((i: any) => demarcate(i.text)).join("\n") : "memory empty"
    briefs.set(sessionID, { text: `${identity}\n${body}`,
      ids: items.map((i: any) => i.datom_ids?.[0]).filter(Boolean) })
    log(`brief primed for ${sessionID}: ${items.length} item(s)`)
  } catch (e: any) {
    log(`primeBrief error: ${e?.message ?? e}`)
  }
}

function checkpoint(
  directory: string,
  sessionID: string,
  boundary: string,
  channel = "assistant_output",
  observations?: any[],
) {
  try {
    const obs = observations ?? [
      {
        e: `task:${entitySession(sessionID)}`,
        a: "wisdom.task.state",
        v: { boundary, at: new Date().toISOString() },
      },
    ]
    // Stable content-derived idempotency key: repeats dedupe instead of
    // minting a fresh task-state datom per idle event.
    let _h = 0
    const _s = JSON.stringify(obs)
    for (let i = 0; i < _s.length; i++) _h = (( _h << 5) - _h + _s.charCodeAt(i)) | 0
    const _key = idemKey("ckpt", [sessionID, boundary, (_h >>> 0).toString(16)])
    const _res = call(directory, "checkpoint", sessionID, {
      ...baseRequest(directory, sessionID, _key),
      boundary,
      channel,
      observations: obs,
    })
    return _res?.status === "ok"
  } catch (e: any) {
    log(`checkpoint error: ${e?.message ?? e}`)
    return false
  }
}

export const WisdomOpencode: Plugin = async ({ directory }) => {
  const optedIn = () => {
    try { return fs.statSync(path.join(directory, ".wisdom")).isDirectory() } catch { return false }
  }
  return {
    event: async ({ event }: any) => {
      try {
        if (!optedIn()) return
        const type = event?.type
        if (type === "session.created") {
          const info = event?.properties?.info
          if (info?.id) primeBrief(directory, info.id, info.title ?? "", false)
        } else if (type === "session.idle") {
          const id = event?.properties?.sessionID ?? event?.properties?.info?.id
          if (id) checkpoint(directory, id, "stop")
        }
      } catch (e: any) {
        log(`event error: ${e?.message ?? e}`)
      }
    },
    "chat.message": async (input: any, output: any) => {
      try {
        if (!optedIn()) return
        const text = (output?.parts ?? [])
          .filter((p: any) => p?.type === "text" && typeof p?.text === "string")
          .map((p: any) => p.text)
          .join("\n")
        if (!text.trim()) return
        lastPrompt.set(input.sessionID, text)
        // Lazy prime: resumed or pre-existing sessions never saw session.created.
        if (!briefs.has(input.sessionID)) primeBrief(directory, input.sessionID, text)
      } catch (e: any) {
        log(`chat.message error: ${e?.message ?? e}`)
      }
    },
    "experimental.chat.system.transform": async (input: any, output: any) => {
      try {
        if (!optedIn()) return
        const sessionID = input?.sessionID
        if (!sessionID) return
        if (!briefs.has(sessionID)) {
          const prompt = lastPrompt.get(sessionID)
          if (prompt) primeBrief(directory, sessionID, prompt)
        }
        const brief = briefs.get(sessionID)
        if (brief) {
          output.system.push(brief.text)
          if (brief.ids.length) recordExposure(directory, sessionID, brief.ids)
        }
      } catch (e: any) {
        log(`system.transform error: ${e?.message ?? e}`)
      }
    },
    "experimental.session.compacting": async (input: any, output: any) => {
      try {
        if (!optedIn()) return
        const _ok = checkpoint(directory, input.sessionID, "pre_compact")
        output.context.push(_ok
          ? "wisdom: task state was checkpointed to the project log before this compaction."
          : "wisdom: checkpoint of task state before compaction FAILED; include the state explicitly in the summary.")
      } catch (e: any) {
        log(`compacting error: ${e?.message ?? e}`)
      }
    },
    "tool.execute.before": async (input: any, output: any) => {
      try {
        if (!optedIn()) return
        if (input?.tool !== "task") return
        const args = output?.args ?? input?.args
        const promptText = typeof args?.prompt === "string" ? args.prompt : ""
        if (!promptText.trim()) return
        const page = call(directory, "recall", input.sessionID, {
          ...baseRequest(directory, input.sessionID, idemKey("sub", [input.sessionID, input.callID ?? ""])),
          query: { text: promptText },
          tier: "background",
          budget: { max_tokens: 1500, max_items: 50 },
        })
        const items = page?.items ?? []
        if (items.length && args) {
          const head = typeof page?.log_head === "string" ? page.log_head.slice(0, 12) : "?"
          const identity = `${BRIEF_MARK} ${cleanPid(resolvePid(directory, input.sessionID))} head:${head} unit:approx:chars/4`
          args.prompt = `${identity}\n${items.map((i: any) => demarcate(i.text)).join("\n")}\n\n${args.prompt}`
        }
      } catch (e: any) {
        log(`tool.execute.before error: ${e?.message ?? e}`)
      }
    },
    "tool.execute.after": async (input: any, output: any) => {
      try {
        if (!optedIn()) return
        const rawOut = output?.output
        const raw = typeof rawOut === "string" ? rawOut : JSON.stringify(rawOut ?? output ?? "")
        if (!raw.trim()) return
        let text = raw.trim().slice(0, 10000)
        // Never split a surrogate pair: a trailing lone high surrogate
        // would be rejected by the Python checkpoint gate (R131 F3).
        const _lc = text.charCodeAt(text.length - 1)
        if (_lc >= 0xd800 && _lc <= 0xdbff) text = text.slice(0, -1)
        checkpoint(directory, input.sessionID, "tool_output", "tool_output", [
          {
            e: `tool:${entitySession(input.sessionID)}:${entitySession(input.callID ?? "x")}`,
            a: "wisdom.tool.output",
            v: text,
          },
        ])
      } catch (e: any) {
        log(`tool.execute.after error: ${e?.message ?? e}`)
      }
    },
  }
}

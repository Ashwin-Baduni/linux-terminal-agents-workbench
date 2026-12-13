// OpenCode plugin for agent-pair: reports turn start, turn end, failures and tool activity to the relay
// through `agent-pair hook`, with the same event names Claude Code and Codex use. Loaded only for pairs
// that agent-pair launches (it is passed in OPENCODE_CONFIG_CONTENT), never globally.
import { spawn, spawnSync } from "node:child_process"

const BIN = process.env.AGENT_PAIR_BIN || `${process.env.HOME}/.local/bin/agent-pair`
const SEND_SECONDS = 10 // the longest one hook may hold the ones after it

// Hook events go one after another, each once the one before has finished, so the relay gets them in the order they
// happened (a turn's end before the next turn's start). The returned promise settles when this one is through.
let queue = Promise.resolve()
function send(data) {
  queue = queue.then(
    () =>
      new Promise((resolve) => {
        const timer = setTimeout(resolve, SEND_SECONDS * 1000)
        timer.unref?.()
        const done = () => {
          clearTimeout(timer)
          resolve()
        }
        try {
          const child = spawn(BIN, ["hook"], { stdio: ["pipe", "ignore", "ignore"], env: process.env })
          child.on("error", done)
          child.on("close", done)
          child.stdin.on("error", () => {})
          child.stdin.end(JSON.stringify(data))
        } catch {
          done()
        }
      }),
  )
  return queue
}

// Synchronous, for tool calls: the hook may answer with a PAIR-NOW message to hand the agent. Called once the queued
// events are through, so the relay has seen the turn this tool call belongs to.
function sendNow(data) {
  try {
    const result = spawnSync(BIN, ["hook"], { input: JSON.stringify(data), encoding: "utf8", env: process.env, timeout: 5000 })
    return JSON.parse(result.stdout || "{}")?.hookSpecificOutput?.additionalContext || ""
  } catch {
    return ""
  }
}

function errorKind(error) {
  const text = JSON.stringify(error || {}).toLowerCase()
  if (/rate.?limit|too many requests|\b429\b|quota|usage limit/.test(text)) return "rate_limit"
  if (/\b40[13]\b|unauthori[sz]ed|forbidden|invalid.?api.?key|billing|credit/.test(text)) return "invalid_request"
  if (/\b5\d\d\b|overloaded|timeout|unavailable|econn|network/.test(text)) return "server_error"
  return "unknown"
}

// A turn is the answer to one user message: its id is the turn's prompt_id, sent on the turn's start, its end
// (Stop, StopFailure, Interrupt) and its own tool calls. The user message a turn answers is the one its assistant
// messages name as their parent (OpenCode's parentID), never the latest message of each role picked on its own: a
// status that comes before the message, two prompts in a row, or an end that comes late then still name the right
// message. Whatever cannot be tied to its user message is sent without a prompt_id (the relay leaves it uncertain).
export const AgentPair = async () => {
  const children = new Set() // sub-agent sessions: their turns are not the agent's own
  const messages = new Map() // message id -> { role, session, parent, parts: Map(part id -> text), created }
  const calls = new Map() // tool call id -> the assistant message whose tool part it is
  const started = new Set() // user message ids whose turn start was sent
  const ended = new Set() // user message ids whose turn end was sent: a late update never reopens them
  let main = null
  let model = null
  let busy = false
  let current = null // the user message the open turn answers, once an assistant message named it
  let failed = false
  let beat = 0

  // A sign of life while text streams. Its answer is never read (send discards stdout), so it says it is a heartbeat:
  // a version 4 relay's hook then hands it no urgent message, which would be marked read and reach nobody.
  const heartbeat = () => {
    const now = Date.now()
    if (now - beat > 4000) {
      beat = now
      send({ hook_event_name: "PostToolUse", session_id: main, heartbeat: true })
    }
  }

  const text = (message) => (message ? [...message.parts.values()].join("") : "")
  const ids = (prompt) => (prompt ? { prompt_id: prompt } : {})

  // The last assistant text that answers this user message (its own response, never another turn's).
  const reply = (prompt) => {
    const rows = [...messages.values()].filter(
      (m) => m.role === "assistant" && m.session === main && m.parent === prompt && text(m).trim(),
    )
    rows.sort((a, b) => a.created - b.created)
    return text(rows.at(-1))
  }

  // The turn's start, once its user message and that message's text are known.
  const begin = () => {
    if (!current || started.has(current) || ended.has(current)) return
    const user = messages.get(current)
    if (!user || user.role !== "user" || !user.parts.size) return
    started.add(current)
    send({ hook_event_name: "UserPromptSubmit", session_id: main, prompt: text(user), prompt_id: current, model })
  }

  // The open turn ended: its Stop carries its own reply and id. A start never sent is sent first, with the text
  // known by then (none: an empty prompt, which is never a receipt).
  const finish = () => {
    const prompt = current
    current = null
    if (!prompt) {
      send({ hook_event_name: "Stop", session_id: main, model, last_assistant_message: "" }) // whose, is not known
      return
    }
    if (!started.has(prompt)) {
      started.add(prompt)
      const user = messages.get(prompt)
      send({ hook_event_name: "UserPromptSubmit", session_id: main, prompt: user?.role === "user" ? text(user) : "",
             prompt_id: prompt, model })
    }
    ended.add(prompt)
    send({ hook_event_name: "Stop", session_id: main, model, last_assistant_message: reply(prompt), prompt_id: prompt })
  }

  // The user message a tool call answers: through its tool part's assistant message, else unknown.
  const callPrompt = (call) => messages.get(calls.get(call))?.parent || null

  return {
    "tool.execute.after": async (input, output) => {
      if (input.sessionID && children.has(input.sessionID)) return
      await queue
      const extra = sendNow({ hook_event_name: "PostToolUse", session_id: main, ...ids(callPrompt(input.callID)) })
      if (extra && output) output.output = String(output.output ?? "") + "\n\n" + extra
    },

    event: async ({ event }) => {
      const p = event.properties || {}
      const info = p.info || {}
      const session = p.sessionID || info.sessionID || (event.type.startsWith("session.") ? info.id : undefined)

      if (event.type === "session.created" || event.type === "session.updated") {
        if (info.parentID) {
          children.add(info.id)
          return queue
        }
        if (!main) {
          main = info.id
          send({ hook_event_name: "SessionStart", source: "startup", session_id: main })
        }
        return queue
      }
      if (session && (children.has(session) || (main && session !== main))) return queue

      switch (event.type) {
        case "message.updated": {
          const entry = messages.get(info.id) || { parts: new Map(), created: info.time?.created || Date.now() }
          entry.role = info.role
          entry.session = info.sessionID
          messages.set(info.id, entry)
          if (info.role === "assistant" && info.modelID) model = info.modelID
          if (info.role === "assistant" && info.sessionID === main && info.parentID) {
            entry.parent = info.parentID
            if (info.parentID !== current && !ended.has(info.parentID)) {
              // The response to another user message: that message's turn begins. One still open ended without an
              // idle between them (a second prompt waited in OpenCode's queue).
              if (current) finish()
              current = info.parentID
              failed = false
            }
          }
          begin() // the turn's own user message may be the one that just arrived
          break
        }
        case "message.part.updated": {
          const part = p.part || {}
          const entry = messages.get(part.messageID) || { parts: new Map(), created: Date.now(), session: part.sessionID }
          messages.set(part.messageID, entry)
          if (part.type === "text" && !part.synthetic) entry.parts.set(part.id, part.text || "")
          if (part.type === "tool" && part.callID) calls.set(part.callID, part.messageID)
          if (part.messageID === current) begin()
          if (busy || current) heartbeat()
          break
        }
        case "session.status": {
          if (p.status?.type === "busy" && !busy) {
            busy = true
            failed = false
          }
          break
        }
        case "session.error": {
          const error = p.error || {}
          const prompt = current
          if (prompt) ended.add(prompt)
          current = null
          busy = false
          failed = true
          if (error.name === "MessageAbortedError") send({ hook_event_name: "Interrupt", session_id: main, ...ids(prompt) })
          else
            send({
              hook_event_name: "StopFailure",
              session_id: main,
              error: errorKind(error),
              error_details: String(error.data?.message || error.message || error.name || ""),
              ...ids(prompt),
            })
          break
        }
        case "session.compacted":
          send({ hook_event_name: "SessionStart", source: "compact", session_id: main })
          break
        case "session.idle": {
          const open = busy || current
          busy = false
          if (failed) {
            failed = false // the error already ended the turn
            current = null
            break
          }
          if (open) finish()
          break
        }
      }
      return queue // settles once the hook events this event caused are through
    },
  }
}

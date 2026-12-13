// OpenCode plugin for agent-pair: reports turn start, turn end, failures and tool activity to the relay
// through `agent-pair hook`, with the same event names Claude Code and Codex use. Loaded only for pairs
// that agent-pair launches (it is passed in OPENCODE_CONFIG_CONTENT), never globally.
import { spawn, spawnSync } from "node:child_process"

const BIN = process.env.AGENT_PAIR_BIN || `${process.env.HOME}/.local/bin/agent-pair`

function send(data) {
  try {
    const child = spawn(BIN, ["hook"], { stdio: ["pipe", "ignore", "ignore"], env: process.env })
    child.on("error", () => {})
    child.stdin.on("error", () => {})
    child.stdin.end(JSON.stringify(data))
  } catch {}
}

// Synchronous, for tool calls: the hook may answer with a PAIR-NOW message to hand the agent.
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

export const AgentPair = async () => {
  const children = new Set() // sub-agent sessions: their turns are not the agent's own
  const messages = new Map() // message id -> { role, session, parts: Map(part id -> text), created }
  let main = null
  let model = null
  let turnOpen = false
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
  const last = (role) => {
    const rows = [...messages.values()].filter((m) => m.role === role && m.session === main)
    rows.sort((a, b) => a.created - b.created)
    return rows
  }

  return {
    "tool.execute.after": async (input, output) => {
      if (input.sessionID && children.has(input.sessionID)) return
      const extra = sendNow({ hook_event_name: "PostToolUse", session_id: main })
      if (extra && output) output.output = String(output.output ?? "") + "\n\n" + extra
    },

    event: async ({ event }) => {
      const p = event.properties || {}
      const info = p.info || {}
      const session = p.sessionID || info.sessionID || (event.type.startsWith("session.") ? info.id : undefined)

      if (event.type === "session.created" || event.type === "session.updated") {
        if (info.parentID) {
          children.add(info.id)
          return
        }
        if (!main) {
          main = info.id
          send({ hook_event_name: "SessionStart", source: "startup", session_id: main })
        }
        return
      }
      if (session && (children.has(session) || (main && session !== main))) return

      switch (event.type) {
        case "message.updated": {
          const entry = messages.get(info.id) || { parts: new Map(), created: info.time?.created || Date.now() }
          entry.role = info.role
          entry.session = info.sessionID
          messages.set(info.id, entry)
          if (info.role === "assistant" && info.modelID) model = info.modelID
          break
        }
        case "message.part.updated": {
          const part = p.part || {}
          const entry = messages.get(part.messageID) || { parts: new Map(), created: Date.now(), session: part.sessionID }
          messages.set(part.messageID, entry)
          if (part.type === "text" && !part.synthetic) entry.parts.set(part.id, part.text || "")
          if (turnOpen) heartbeat()
          break
        }
        case "session.status": {
          if (p.status?.type === "busy" && !turnOpen) {
            turnOpen = true
            failed = false
            const user = last("user").at(-1)
            send({ hook_event_name: "UserPromptSubmit", session_id: main, prompt: text(user), model })
          }
          break
        }
        case "session.error": {
          const error = p.error || {}
          turnOpen = false
          failed = true
          if (error.name === "MessageAbortedError") send({ hook_event_name: "Interrupt", session_id: main })
          else
            send({
              hook_event_name: "StopFailure",
              session_id: main,
              error: errorKind(error),
              error_details: String(error.data?.message || error.message || error.name || ""),
            })
          break
        }
        case "session.compacted":
          send({ hook_event_name: "SessionStart", source: "compact", session_id: main })
          break
        case "session.idle": {
          if (!turnOpen) {
            failed = false
            break
          }
          turnOpen = false
          if (failed) {
            failed = false
            break
          }
          const withText = last("assistant").filter((m) => text(m).trim())
          send({ hook_event_name: "Stop", session_id: main, model, last_assistant_message: text(withText.at(-1)) })
          break
        }
      }
    },
  }
}

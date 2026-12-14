import { execFileSync } from "node:child_process"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const script = join(dirname(fileURLToPath(import.meta.url)), "../../scripts/check-spec-gate.py")
const editTools = new Set(["edit", "write", "patch", "apply_patch"])
const markerPrefixes = [
  "*** Add File:",
  "*** Update File:",
  "*** Delete File:",
  "*** Move File:",
  "*** Move to:",
]

function pathsFromPatch(text) {
  const found = []
  for (const line of text.split("\n")) {
    const stripped = line.trim()
    for (const prefix of markerPrefixes) {
      if (stripped.startsWith(prefix)) {
        const path = stripped.slice(prefix.length).trim()
        if (path) found.push(path)
        break
      }
    }
  }
  return found
}

function pathsFromArgs(tool, args) {
  if (!args || typeof args !== "object") return []
  const found = []
  for (const key of ["filePath", "file_path", "path", "notebook_path", "notebookPath"]) {
    if (typeof args[key] === "string" && args[key].trim()) found.push(args[key].trim())
  }
  if (typeof args.patchText === "string") found.push(...pathsFromPatch(args.patchText))
  if ((tool === "patch" || tool === "apply_patch") && typeof args.patch === "string") {
    found.push(...pathsFromPatch(args.patch))
  }
  return [...new Set(found)]
}

export const SpecGate = async () => ({
  "tool.execute.before": async (input, output) => {
    const tool = String(input?.tool ?? "")
    if (!editTools.has(tool)) return

    const paths = pathsFromArgs(tool, output?.args)
    if (paths.length === 0) {
      throw new Error("Spec gate: edit tool has no file path, so it is blocked.")
    }

    try {
      execFileSync("python3", [script, "--path", ...paths], {
        stdio: ["ignore", "pipe", "pipe"],
      })
    } catch (error) {
      const stderr = error?.stderr?.toString?.() ?? ""
      throw new Error(
        stderr.trim() ||
          "Spec gate: edits outside specs/ and docs/ need a feat/<issue>-<slug> branch with a complete specs/<slug>/.",
      )
    }
  },
})

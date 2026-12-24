import Lean

open Lean Elab

private def span (stx : Syntax) : Option (Nat × Nat) := do
  let a ← stx.getPos? true
  let b ← stx.getTailPos? true
  if a.byteIdx < b.byteIdx then some (a.byteIdx, b.byteIdx) else none

/- Syntactic constant references in the kernel proof/type expression.
   Projection structure names are recorded as well; this is direct, not transitive. -/
private partial def constants (e : Expr) (acc : Std.HashSet Name) : Std.HashSet Name :=
  match e with
  | .const n _ => acc.insert n
  | .app f a => constants a (constants f acc)
  | .lam _ t b _ => constants b (constants t acc)
  | .forallE _ t b _ => constants b (constants t acc)
  | .letE _ t v b _ => constants b (constants v (constants t acc))
  | .mdata _ b => constants b acc
  | .proj n _ b => constants b (acc.insert n)
  | _ => acc

private def names (e : Expr) : Array String :=
  (constants e {}).toArray.map Name.toString

private partial def visit (tree : InfoTree) (outer : Option ContextInfo)
    (commands : Array (Nat × Nat)) (env : Environment) (out : IO.FS.Handle) : IO Nat := do
  match tree with
  | .hole _ => pure 0
  | .context partialCtx child => visit child (partialCtx.mergeIntoOuter? outer) commands env out
  | .node info children =>
    let mut count := 0
    let mut spans := commands
    if let .ofCommandInfo ci := info then
      if let some s := span ci.stx then
        spans := spans.push s
    if let some ctx := outer then
      if let .ofTacticInfo ti := info then
        if let some decl := ctx.parentDecl? then
          if let some (.thmInfo thm) := env.find? decl then
            if !thm.value.hasSorry then
              if let some (a,b) := span ti.stx then
                if !spans.isEmpty then
                  out.putStrLn (Json.mkObj [
                    ("full_name", toJson decl.toString),
                    ("start_byte", toJson a), ("end_byte", toJson b),
                    ("command_spans", toJson (spans.map fun (x,y) => #[x,y])),
                    ("proof_constants", toJson (names thm.value)),
                    ("type_constants", toJson (names thm.type))]).compress
                  count := count + 1
    for child in children do
      count := count + (← visit child (info.updateContext? outer) spans env out)
    pure count

unsafe def main (args : List String) : IO UInt32 := do
  let [source, moduleName, output] := args
    | IO.eprintln "Usage: lean --run Boundaries.lean FILE MODULE EVIDENCE.jsonl"; return 2
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let sourceText ← IO.FS.readFile source
  let inputCtx := Parser.mkInputContext sourceText source
  let (header, ps, messages) ← Parser.parseHeader inputCtx
  let (env, messages) ← processHeader header {} messages inputCtx
  let env := env.setMainModule moduleName.toName
  let state ← IO.processCommands inputCtx ps (Command.mkState env messages {})
  if state.commandState.messages.hasErrors then
    for message in state.commandState.messages.toList do
      IO.eprintln (← message.toString)
    return 1
  let out ← IO.FS.Handle.mk output IO.FS.Mode.write
  let mut count := 0
  for tree in state.commandState.infoState.trees do
    count := count + (← visit tree none #[] state.commandState.env out)
  out.flush
  IO.println s!"native boundary events: {count}"
  return 0

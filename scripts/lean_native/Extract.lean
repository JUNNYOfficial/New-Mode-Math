import Lean

open Lean Elab

/- Emit native elaborator events, not reconstructed proof scripts. Byte ranges refer
   to the exact input file. Nested tactic events retain their InfoTree depth. -/

private def stateText (ctx : ContextInfo) (mctx : MetavarContext)
    (goals : List MVarId) : IO String := do
  let text ← ({ctx with mctx := mctx}).ppGoals goals
  pure text.pretty

private def span (stx : Syntax) : Option (Nat × Nat) := do
  let a ← stx.getPos? true
  let b ← stx.getTailPos? true
  if a.byteIdx < b.byteIdx then some (a.byteIdx, b.byteIdx) else none

private partial def termRefs (tree : InfoTree) : Array Json := Id.run do
  match tree with
  | .context _ child => return termRefs child
  | .hole _ => return #[]
  | .node info children =>
    let mut refs := #[]
    if let .ofTermInfo ti := info then
      if let some name := ti.expr.constName? then
        if let some (a,b) := span ti.stx then
          refs := refs.push (Json.mkObj [
            ("full_name", toJson name.toString), ("start_byte", toJson a),
            ("end_byte", toJson b)])
    for child in children do
      refs := refs ++ termRefs child
    return refs

private partial def visit (tree : InfoTree) (outer : Option ContextInfo)
    (depth : Nat) (env : Environment) (out : IO.FS.Handle) : IO Nat := do
  match tree with
  | .hole _ => pure 0
  | .context partialCtx child => visit child (partialCtx.mergeIntoOuter? outer) depth env out
  | .node info children =>
    let mut count := 0
    let mut childDepth := depth
    if let some ctx := outer then
      if let .ofTacticInfo ti := info then
        childDepth := depth + 1
        if let some decl := ctx.parentDecl? then
          if let some (.thmInfo thm) := env.find? decl then
            if !thm.value.hasSorry then
              if let some (a,b) := span ti.stx then
                -- Proper source tactic syntax only; synthetic wrapper nodes may
                -- share ranges, so no claim of a flat execution sequence.
                let before ← stateText ctx ti.mctxBefore ti.goalsBefore
                let after ← stateText ctx ti.mctxAfter ti.goalsAfter
                let refs := children.toList.foldl (fun acc ch => acc ++ termRefs ch) #[]
                let typeText ← ctx.runMetaM {} do
                  return (← Meta.ppExpr thm.type).pretty
                let row := Json.mkObj [
                  ("full_name", toJson decl.toString),
                  ("syntax_kind", toJson ti.stx.getKind.toString),
                  ("elaborated_type", toJson typeText),
                  ("start_byte", toJson a), ("end_byte", toJson b),
                  ("depth", toJson depth), ("state_before", toJson before),
                  ("state_after", toJson after), ("observed_constants", toJson refs)]
                out.putStrLn row.compress
                count := count + 1
    for child in children do
      count := count + (← visit child (info.updateContext? outer) childDepth env out)
    pure count

unsafe def main (args : List String) : IO UInt32 := do
  let [source, moduleName, output] := args
    | IO.eprintln "Usage: lean --run Extract.lean FILE MODULE EVENTS.jsonl"; return 2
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
    count := count + (← visit tree none 0 state.commandState.env out)
  out.flush
  IO.println s!"native elaboration produced {count} tactic events"
  return 0

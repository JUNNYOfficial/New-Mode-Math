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

/- A term event also witnesses declarations whose proof is not a tactic block.
   Keep at most one event per declaration, innermost command and event kind;
   this is an alignment witness, not a complete InfoTree trace. -/
private def evidenceSpan (info : Info) : Option (String × Nat × Nat) := do
  match info with
  | .ofTacticInfo ti =>
    let (a,b) ← span ti.stx
    return ("tactic", a, b)
  | .ofTermInfo ti =>
    let (a,b) ← span ti.stx
    return ("term", a, b)
  | _ => none

private partial def visit (tree : InfoTree) (outer : Option ContextInfo)
    (commands : Array (Nat × Nat)) (env : Environment) (out : IO.FS.Handle)
    (seen : IO.Ref (Std.HashSet (Name × Nat × Nat × String))) : IO Nat := do
  match tree with
  | .hole _ => pure 0
  | .context partialCtx child => visit child (partialCtx.mergeIntoOuter? outer) commands env out seen
  | .node info children =>
    let mut count := 0
    let mut spans := commands
    if let .ofCommandInfo ci := info then
      if let some s := span ci.stx then
        spans := spans.push s
    if let some ctx := outer then
      if let some (kind,a,b) := evidenceSpan info then
        if let some decl := ctx.parentDecl? then
          if let some (.thmInfo thm) := env.find? decl then
            if !thm.value.hasSorry then
              if let some (x,y) := spans.back? then
                let key := (decl,x,y,kind)
                if x <= a && b <= y && !(← seen.get).contains key then
                  seen.modify (·.insert key)
                  out.putStrLn (Json.mkObj [
                    ("event_kind", toJson kind),
                    ("full_name", toJson decl.toString),
                    ("start_byte", toJson a), ("end_byte", toJson b),
                    ("command_spans", toJson (spans.map fun (x,y) => #[x,y])),
                    ("proof_constants", toJson (names thm.value)),
                    ("type_constants", toJson (names thm.type))]).compress
                  count := count + 1
    for child in children do
      count := count + (← visit child (info.updateContext? outer) spans env out seen)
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
  let seen ← IO.mkRef ({} : Std.HashSet (Name × Nat × Nat × String))
  let mut count := 0
  for tree in state.commandState.infoState.trees do
    count := count + (← visit tree none #[] state.commandState.env out seen)
  out.flush
  IO.println s!"native boundary events: {count}"
  return 0

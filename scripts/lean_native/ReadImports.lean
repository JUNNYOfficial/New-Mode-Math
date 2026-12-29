import Lean

open Lean

def main (args : List String) : IO Unit := do
  let [manifest] := args | throw <| IO.userError "expected a newline-separated list of Lean files"
  for file in ← IO.FS.lines manifest do
    let text ← IO.FS.readFile file
    let (header, _, messages) ← Parser.parseHeader (Parser.mkInputContext text file)
    if messages.hasErrors then throw <| IO.userError s!"invalid header: {file}"
    let entries := (Elab.HeaderSyntax.imports header false).map fun i =>
      Json.mkObj [("module", toJson i.module.toString), ("public", toJson i.isExported),
                  ("meta", toJson i.isMeta), ("all", toJson i.importAll)]
    IO.println (Json.mkObj [("file", toJson file), ("imports", toJson entries)]).compress

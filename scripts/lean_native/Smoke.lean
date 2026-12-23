import Lean
theorem native_trace_fixture (a b : Nat) : a + b = b + a := by
  rw [Nat.add_comm]

theorem native_trace_two_steps (p : Prop) : p → p := by
  intro h
  exact h

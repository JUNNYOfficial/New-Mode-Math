theory Sample
  imports Main
begin

lemma id: "A \<longrightarrow> A"
  by blast

theorem foo:
  assumes "P x"
  shows "Q x"
  using assms by auto

corollary baz: "R"
proof -
  show "R" by simp
qed

lemma no_proof: "S"
  sorry

end

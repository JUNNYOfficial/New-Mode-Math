import unittest
from src.dependency_split import strongly_connected,split_groups,source_refs

class P4Test(unittest.TestCase):
    def test_group_cycles_and_order(self):
        # 0 and 1 become one SCC; 2 depends on both, 3 on 2.
        adj=[{1},{0},{0,1},{2},set()]
        comps,which=strongly_connected(adj)
        self.assertEqual(which[0],which[1])
        a,_,stats=split_groups(adj,[3,4,2,1,10],[0,1,2,3,0])
        self.assertEqual(a[0],a[1])
        self.assertTrue(all(a[x]>=a[y] for x,refs in enumerate(adj) for y in refs))
        self.assertEqual(sum(stats["actual_records"]),20)

    def test_compressed_refs_saved_subproof(self):
        nodes=[{"kind":"$f"},{"kind":"$p"},{"kind":"$a"},{"kind":"$p"}]
        labels={"h":0,"prior":1,"axiom":2,"target":3}
        self.assertEqual(source_refs(["(","prior","axiom",")","ABZDC"],[0],labels,nodes,3),[1])
        with self.assertRaises(ValueError):source_refs(["(","prior",")","C"],[0],labels,nodes,3)
        self.assertEqual(source_refs(["h","prior"],[0],labels,nodes,3),[1])
if __name__=="__main__":unittest.main()

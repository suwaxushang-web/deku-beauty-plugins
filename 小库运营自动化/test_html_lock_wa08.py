"""格式锁定回归：锁定样张必过；v2 事故页（白底大表格、看板新品卡丢八大板块网格）必拦；v3 出包页必过。"""
import unittest
from pathlib import Path
import html_lock_wa08 as L
V2 = Path('/workspace/out_20261109_洣江店_正式/v2_新品/洣江店_整套包/stage/single')
V3 = Path('/workspace/out_20261109_洣江店_正式/v3_格式/洣江店_整套包/stage/single')
class T(unittest.TestCase):
    def test_templates_pass(self):
        for k, f in L.TPL.items(): self.assertEqual(L.check(f.read_text(encoding='utf-8'), k), [])
    def test_v2_incident_blocked(self):
        if not V2.is_dir(): self.skipTest('v2 留档不在')
        r = L.check_dir(V2)
        self.assertTrue(r['新品推荐_小新选品.html']); self.assertTrue(r['洣江店_运营看板.html'])
    def test_v3_pass(self):
        if not V3.is_dir(): self.skipTest('v3 不在')
        self.assertFalse(any(L.check_dir(V3).values()))
if __name__ == '__main__': unittest.main()

from __future__ import annotations
import json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from win_duplicate_content_finder import find_duplicates
class DuplicateFinderTests(unittest.TestCase):
 def setUp(self): self.tmp=tempfile.TemporaryDirectory(prefix="duplicate files "); self.root=Path(self.tmp.name)
 def tearDown(self): self.tmp.cleanup()
 def put(self,name,data):
  p=self.root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data); return p
 def junction(self,link,target):
  if os.name!="nt": self.skipTest("Windows junctions require Windows")
  command=f"New-Item -ItemType Junction -Path '{link}' -Target '{target}' -ErrorAction Stop | Out-Null"
  result=subprocess.run(["powershell.exe","-NoProfile","-Command",command],capture_output=True,text=True)
  if result.returncode: self.skipTest(f"junction unavailable: {result.stderr or result.stdout}")
 def test_identical_bytes_across_subfolders(self):
  self.put("one.bin",b"same contents"); self.put("sub/two.bin",b"same contents")
  r=find_duplicates(self.root); self.assertEqual(r["duplicate_groups"],1); self.assertEqual(r["duplicate_files"],2); self.assertEqual(r["reclaimable_bytes"],13)
 def test_same_size_different_content_is_not_duplicate(self):
  self.put("a.txt",b"abcd"); self.put("b.txt",b"wxyz")
  r=find_duplicates(self.root); self.assertEqual(r["duplicate_groups"],0); self.assertEqual(r["candidate_files_hashed"],2)
 def test_multiple_groups_and_deterministic_order(self):
  self.put("b1",b"b"*4); self.put("b2",b"b"*4); self.put("a1",b"a"*8); self.put("a2",b"a"*8)
  r=find_duplicates(self.root); self.assertEqual(r["duplicate_groups"],2); self.assertEqual(r["reclaimable_bytes"],12); self.assertEqual([x["size_bytes"] for x in r["groups"]],[8,4])
 def test_empty_files(self):
  self.put("empty1",b""); self.put("empty2",b"")
  r=find_duplicates(self.root); self.assertEqual(r["duplicate_groups"],1); self.assertEqual(r["reclaimable_bytes"],0)
 def test_symlink_file_and_directory_not_followed(self):
  self.put("target.bin",b"repeat"); outside=self.root.parent/(self.root.name+"-outside"); outside.mkdir(); (outside/"secret.bin").write_bytes(b"repeat")
  try:
   (self.root/"linked.bin").symlink_to(self.root/"target.bin")
   (self.root/"linked-dir").symlink_to(outside,target_is_directory=True)
  except (OSError,NotImplementedError): self.skipTest("symlinks unavailable")
  try:
   r=find_duplicates(self.root); self.assertEqual(r["files_scanned"],1); self.assertEqual(r["duplicate_groups"],0)
  finally:
   (outside/"secret.bin").unlink(); outside.rmdir()
 def test_directory_junction_is_not_traversed(self):
  self.put("local.bin",b"local")
  outside=self.root.parent/(self.root.name+"-junction-target"); outside.mkdir()
  (outside/"outside-secret.bin").write_bytes(b"external synthetic")
  link=self.root/"junction"
  self.junction(link,outside)
  try:
   result=find_duplicates(self.root)
   self.assertEqual(result["files_scanned"],1)
   self.assertNotIn(str(outside/"outside-secret.bin"),str(result))
  finally:
   link.rmdir(); (outside/"outside-secret.bin").unlink(); outside.rmdir()
 def test_junction_root_is_rejected(self):
  outside=self.root.parent/(self.root.name+"-junction-root"); outside.mkdir()
  link=self.root.parent/(self.root.name+"-junction-link")
  self.junction(link,outside)
  try:
   with self.assertRaisesRegex(ValueError,"reparse point"):
    find_duplicates(link)
  finally:
   link.rmdir(); outside.rmdir()
 def test_hardlinks_do_not_claim_reclaimable_storage(self):
  p=self.put("original.bin",b"hardlinked"); os.link(p,self.root/"alias.bin")
  r=find_duplicates(self.root); self.assertEqual(r["duplicate_groups"],1); self.assertEqual(r["reclaimable_bytes"],0)
 def test_read_only(self):
  self.put("a",b"data"); self.put("b",b"data")
  before={p.relative_to(self.root).as_posix():p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
  find_duplicates(self.root)
  after={p.relative_to(self.root).as_posix():p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
  self.assertEqual(before,after)
 def test_invalid_directory(self):
  with self.assertRaises(ValueError): find_duplicates(self.root/"missing")
 def test_cli_json(self):
  self.put("a",b"copy"); self.put("b",b"copy"); script=str(Path(__file__).resolve().parents[1]/"win_duplicate_content_finder.py")
  p=__import__("subprocess").run([sys.executable,script,str(self.root),"--format","json"],capture_output=True,text=True,encoding="utf-8")
  self.assertEqual(p.returncode,0,p.stderr); self.assertEqual(json.loads(p.stdout)["duplicate_groups"],1)
 def test_cli_invalid_directory(self):
  script=str(Path(__file__).resolve().parents[1]/"win_duplicate_content_finder.py")
  p=__import__("subprocess").run([sys.executable,script,str(self.root/"missing")],capture_output=True,text=True,encoding="utf-8")
  self.assertEqual(p.returncode,2)

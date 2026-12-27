"""Find byte-identical duplicate files without changing or following links."""
from __future__ import annotations
import argparse, hashlib, json, os, stat, sys
from pathlib import Path
from typing import Any
CHUNK=1024*1024
FILE_ATTRIBUTE_REPARSE_POINT=0x400
class ScanError(RuntimeError): pass

def _is_reparse_point(info:os.stat_result)->bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,"st_file_attributes",0)&FILE_ATTRIBUTE_REPARSE_POINT)

def _enumerate(root:Path)->tuple[list[tuple[Path,os.stat_result]],list[dict[str,str]]]:
    files=[]; errors=[]; pending=[root]
    while pending:
        directory=pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    path=Path(entry.path)
                    try:
                        info=entry.stat(follow_symlinks=False)
                        if _is_reparse_point(info): continue
                        if stat.S_ISDIR(info.st_mode): pending.append(path)
                        elif stat.S_ISREG(info.st_mode): files.append((path,path.stat(follow_symlinks=False)))
                    except OSError as exc: errors.append({"path":str(path),"error":str(exc)})
        except OSError as exc: errors.append({"path":str(directory),"error":str(exc)})
    return files,errors

def _signature(st:os.stat_result)->tuple[int,int,int,int,int]:
    return st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_dev,st.st_ino

def _digest(path:Path, expected:os.stat_result)->str:
    before=path.stat(follow_symlinks=False)
    if _signature(before)!=_signature(expected): raise OSError("file changed before hashing")
    h=hashlib.sha256()
    with path.open("rb") as f:
        while True:
            block=f.read(CHUNK)
            if not block: break
            h.update(block)
    after=path.stat(follow_symlinks=False)
    if _signature(after)!=_signature(before): raise OSError("file changed while hashing")
    return h.hexdigest()

def _identical(a:Path,stat_a:os.stat_result,b:Path,stat_b:os.stat_result)->bool:
    before_a=a.stat(follow_symlinks=False); before_b=b.stat(follow_symlinks=False)
    if _signature(before_a)!=_signature(stat_a) or _signature(before_b)!=_signature(stat_b):
        raise OSError("file changed after hashing")
    with a.open("rb") as fa,b.open("rb") as fb:
        while True:
            x,y=fa.read(CHUNK),fb.read(CHUNK)
            if x!=y: return False
            if not x:
                after_a=a.stat(follow_symlinks=False); after_b=b.stat(follow_symlinks=False)
                if _signature(after_a)!=_signature(before_a) or _signature(after_b)!=_signature(before_b):
                    raise OSError("file changed while comparing")
                return True

def find_duplicates(directory:str|os.PathLike[str])->dict[str,Any]:
    root=Path(directory)
    if root.is_symlink() or not root.exists() or not root.is_dir(): raise ValueError("path must be an existing non-symlink directory")
    if _is_reparse_point(root.lstat()): raise ValueError("path must not be a reparse point")
    root=root.resolve(); files,errors=_enumerate(root)
    by_size:dict[int,list[tuple[Path,os.stat_result]]]={}
    for item in files: by_size.setdefault(item[1].st_size,[]).append(item)
    candidates=[item for group in by_size.values() if len(group)>1 for item in group]
    digests:dict[str,list[tuple[Path,os.stat_result]]]={}
    for path,st in candidates:
        try: digests.setdefault(_digest(path,st),[]).append((path,st))
        except OSError as exc: errors.append({"path":str(path),"error":str(exc)})
    groups=[]
    for digest,items in digests.items():
        remaining=sorted(items,key=lambda item:str(item[0]).casefold())
        while remaining:
            base=remaining.pop(0); identical=[base]; rest=[]
            for item in remaining:
                if item[1].st_size!=base[1].st_size:
                    rest.append(item); continue
                try: same=_identical(base[0],base[1],item[0],item[1])
                except OSError as exc:
                    errors.append({"path":str(item[0]),"error":str(exc)}); rest.append(item); continue
                if same: identical.append(item)
                else: rest.append(item)
            remaining=rest
            if len(identical)>1:
                identities={(st.st_dev,st.st_ino) for _,st in identical}
                size=base[1].st_size
                groups.append({"sha256":digest,"size_bytes":size,"paths":[str(path) for path,_ in identical],"reclaimable_bytes":size*max(0,len(identities)-1)})
    groups.sort(key=lambda group:(-group["reclaimable_bytes"],-group["size_bytes"],group["paths"][0].casefold()))
    errors.sort(key=lambda item:item["path"].casefold())
    return {"directory":str(root),"files_scanned":len(files),"candidate_files_hashed":len(candidates),"duplicate_groups":len(groups),"duplicate_files":sum(len(g["paths"]) for g in groups),"reclaimable_bytes":sum(g["reclaimable_bytes"] for g in groups),"errors":errors,"complete":not errors,"groups":groups}

def main(argv:list[str]|None=None)->int:
    p=argparse.ArgumentParser(description="Find byte-identical files without deleting anything or following symlinks.")
    p.add_argument("directory",help="directory tree to scan")
    p.add_argument("--format",choices=("text","json"),default="text")
    a=p.parse_args(argv)
    try: report=find_duplicates(a.directory)
    except (OSError,ValueError) as exc:
        print(f"error: {exc}",file=sys.stderr); return 2
    if a.format=="json": print(json.dumps(report,ensure_ascii=True,indent=2))
    else:
        print(f"scanned {report['files_scanned']} files; hashed {report['candidate_files_hashed']} same-size candidates")
        for group in report["groups"]:
            print(f"{group['size_bytes']} bytes; {len(group['paths'])} copies; potential reclaim {group['reclaimable_bytes']} bytes; SHA-256 {group['sha256']}")
            for path in group["paths"]: print(f"  {path}")
        print(f"duplicate groups: {report['duplicate_groups']}; potential reclaim: {report['reclaimable_bytes']} bytes")
        if report["errors"]: print(f"scan incomplete: {len(report['errors'])} path errors",file=sys.stderr)
    return 1 if report["errors"] else 0
if __name__=="__main__": raise SystemExit(main())

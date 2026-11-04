import argparse
import json
from pathlib import Path
import sys
from .config import DATA
from .pipeline import Pipeline
from .spec import ModuleSpec
from .store import Store

def main():
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser=argparse.ArgumentParser(description="AssetMaker 本地资产工作台")
    sub=parser.add_subparsers(dest="command",required=True)
    server=sub.add_parser("serve")
    server.add_argument("--port",type=int,default=8787)
    build=sub.add_parser("build")
    build.add_argument("spec",type=Path)
    build.add_argument("--force",action="store_true")
    args=parser.parse_args()
    if args.command=="serve":
        import uvicorn
        from .api import create_app
        uvicorn.run(create_app(),host="127.0.0.1",port=args.port,log_level="info",access_log=False)
        return 0
    spec=ModuleSpec.model_validate_json(args.spec.read_text(encoding="utf-8")).model_dump()
    store=Store(DATA);pipeline=Pipeline(store)
    try:
        pipeline.recover()
        job,reused=pipeline.submit(spec,args.force)
        if job["id"] in pipeline.futures:pipeline.futures[job["id"]].result()
        result=store.get(job["id"])
        print(json.dumps({"id":result["id"],"status":result["status"],"reused":reused,
                          "error":result["error"],"folder":str(pipeline.folder(job["id"]))},ensure_ascii=False),flush=True)
        return 0 if result["status"]=="succeeded" else 1
    finally:pipeline.close()

if __name__=="__main__":
    sys.exit(main())

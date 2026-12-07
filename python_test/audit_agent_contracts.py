#!/usr/bin/env python3
"""Execute archived tool dispatch and route methods against isolated stand-ins.

No Qt window, model service, serial device or operator is simulated as a real
experiment. This checks what the source path calls and what it does not call.
"""

import ast
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parent
SOURCES=ROOT/"paper_audit/sources"


def audit():
    spec=importlib.util.spec_from_file_location("archived_tool_executor",SOURCES/"tool_executor.py")
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    class Bridge:
        clears=0
        def clear_canvas(self):
            self.clears+=1
            return {"success":True}
    class Generator:
        generated=registered=0
        def generate(self,args):
            self.generated+=1
            return {"success":True,"note":"Restart required in archived generator return note."}
        def register_runtime(self,*args): self.registered+=1
    bridge,gen=Bridge(),Generator()
    executor=module.ToolExecutor(bridge,{},gen)
    denied=json.loads(executor.dispatch("clear_canvas",{"confirm":False}))
    clear_before=bridge.clears
    accepted=json.loads(executor.dispatch("clear_canvas",{"confirm":True}))
    executor.dispatch("generate_module",{"module_name":"probe_only"})
    # Execute only the two archived methods; do not instantiate the real GUI.
    tree=ast.parse((SOURCES/"qt_ui_mainwindow.py").read_text())
    selected=[node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef) and node.name in ("_ensure_router","_apply_routing")]
    env={};exec(compile(ast.fix_missing_locations(ast.Module(body=selected,type_ignores=[])),"archived-route-methods","exec"),env)
    class Router:
        routes=[];uploads=reads=0
        def set_routing(self,*args): self.routes.append(args)
        def upload(self): self.uploads+=1
        def sync(self): self.reads+=1
    router=Router()
    Probe=type("Probe",(),{name:env[name] for name in ("_ensure_router","_apply_routing")})
    probe=Probe();probe.port_ctrl=SimpleNamespace(is_open=lambda:False,hw_controller=SimpleNamespace(router=router))
    output=io.StringIO()
    with redirect_stdout(output):
        probe._apply_routing(1,2,"offline")
        offline_count=len(router.routes)
        probe.port_ctrl.is_open=lambda:True
        probe._apply_routing(1,2,"online stand-in")
    checks={"confirm_false_blocks_clear":bool(denied.get("error")) and clear_before==0,
            "model_confirm_true_directly_clears":bool(accepted.get("success")) and bridge.clears==1,
            "generate_dispatch_does_not_register":gen.generated==1 and gen.registered==0,
            "offline_route_sends_nothing":offline_count==0,
            "upload_call_does_not_read_back":len(router.routes)==1 and router.uploads==1 and router.reads==0}
    result={"passed":all(checks.values()),"evidence_type":"isolated_source_contract_probe",
        "scope":"Archived Python methods with stand-ins; no actual LLM, GUI operation time, serial acknowledgement, register readback or device output was measured.",
        "checks":checks,"observed_calls":{"canvas_clears":bridge.clears,"generator":gen.generated,
        "runtime_registration":gen.registered,"offline_route_writes":offline_count,
        "online_standin_uploads":router.uploads,"readbacks_during_upload_path":router.reads},
        "route_method_stdout":output.getvalue().splitlines(),
        "source_sha256":{name:hashlib.sha256((SOURCES/name).read_bytes()).hexdigest() for name in ("tool_executor.py","qt_ui_mainwindow.py")}}
    return result


if __name__=="__main__":
    result=audit()
    (ROOT/"reports/agent_contracts.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if not result["passed"]: raise SystemExit(1)

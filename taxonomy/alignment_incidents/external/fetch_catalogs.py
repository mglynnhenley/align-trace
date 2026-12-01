"""Explicitly refresh the two public export snapshots; never run during page loads."""
import hashlib,json,urllib.request
from datetime import datetime,timezone
from pathlib import Path
root=Path(__file__).resolve().parent/'source'
root.mkdir(parents=True,exist_ok=True)
inputs=[('misalignment-watch','https://misalignmentwatch.com/data/incidents.json','https://misalignmentwatch.com/data','Free to use with attribution; original reports retain publisher rights'),('swarmproof','https://raw.githubusercontent.com/swarmproof/agent-postmortems/5eca1e12c03f9a739d36d66f223a495286e744e7/export/incidents.json','https://github.com/swarmproof/agent-postmortems/blob/5eca1e12c03f9a739d36d66f223a495286e744e7/LICENSE-DATA','CC-BY-4.0')]
manifest=[]
for key,url,terms,license in inputs:
 req=urllib.request.Request(url,headers={'User-Agent':'AlignTrace research taxonomy import (public data export)'})
 with urllib.request.urlopen(req,timeout=60) as response: raw=response.read(); resolved=response.url
 value=json.loads(raw)
 (root/(key+'.json')).write_bytes(raw)
 manifest.append(dict(id=key,url=url,resolved_url=resolved,terms_url=terms,license=license,sha256=hashlib.sha256(raw).hexdigest(),retrieved_at=datetime.now(timezone.utc).isoformat(),bytes=len(raw)))
 print(key,'records',value.get('count'),'sha256',manifest[-1]['sha256'])
(root/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')

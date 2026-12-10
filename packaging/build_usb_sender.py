"""Build a source-side helper; destination uses the bundled app, not Python tools."""
from pathlib import Path
import tempfile
import hashlib
import zipapp
ROOT=Path(__file__).resolve().parents[1]
output=ROOT/'dist/TradingIndicator-USB-Sender.pyz';output.parent.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);package=root/'ti_usb';package.mkdir();(package/'__init__.py').write_text('')
    for name in ('usb.py','usb_session.py','usb_sender.py','raw_snapshot.py','raw_transfer.py','raw_cli.py','raw_recovery.py','raw_verify.py','final_plan.py','handover.py'):(package/name).write_bytes((ROOT/'Section_1_Global_Core/migration'/name).read_bytes())
    (root/'__main__.py').write_text('from ti_usb.usb_sender import entrypoint\nraise SystemExit(entrypoint())\n')
    zipapp.create_archive(root,output,compressed=True)
with output.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
output.with_suffix('.pyz.sha256').write_text(digest+'  '+output.name+'\n')
print(output)

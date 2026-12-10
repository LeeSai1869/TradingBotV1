"""Build a native Intel Mac .pkg from a verified standalone .app; never touch profiles."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree as ET

IDENTIFIER='com.tradingindicator.desktop'

def distribution(version,component='TradingIndicator-component.pkg'):
    root=ET.Element('installer-gui-script',{'minSpecVersion':'2'})
    ET.SubElement(root,'title').text='Trading Indicator'
    ET.SubElement(root,'options',{'customize':'never','require-scripts':'false','hostArchitectures':'x86_64'})
    volume=ET.SubElement(root,'volume-check');ET.SubElement(volume,'allowed-os-versions').append(ET.Element('os-version',{'min':'13.0'}))
    ET.SubElement(root,'domains',{'enable_localSystem':'true','enable_currentUserHome':'false','enable_anywhere':'false'})
    ET.SubElement(root,'welcome',{'file':'welcome.html','mime-type':'text/html'})
    ET.SubElement(root,'conclusion',{'file':'conclusion.html','mime-type':'text/html'})
    choices=ET.SubElement(root,'choices-outline');ET.SubElement(choices,'line',{'choice':'app'})
    choice=ET.SubElement(root,'choice',{'id':'app','visible':'false','title':'Trading Indicator'})
    ET.SubElement(choice,'pkg-ref',{'id':IDENTIFIER})
    ET.SubElement(root,'pkg-ref',{'id':IDENTIFIER,'version':version,'onConclusion':'none'}).text=component
    return ET.tostring(root,encoding='unicode',xml_declaration=True)

def build(app,output,version='0.6.3',identity=None):
    app=Path(app).resolve();output=Path(output).resolve()
    if platform.system()!='Darwin' or platform.machine()!='x86_64':raise RuntimeError('Build on an Intel macOS host; cross-platform builds are not equivalent.')
    executable=app/'Contents/MacOS/TradingIndicator'
    if not executable.is_file():raise ValueError('Build the standalone .app first')
    report=app.parent/'standalone-smoke.json'
    if not report.is_file():raise ValueError('Run packaging/smoke.py before creating an installer')
    smoke=json.loads(report.read_text())
    if smoke.get('status')!='PASS' or smoke.get('architecture')!='x86_64':raise ValueError('Installer requires a passing Intel-native frozen smoke test')
    arch=subprocess.check_output(['lipo','-archs',str(executable)],text=True).split()
    if 'x86_64' not in arch:raise ValueError('The executable does not contain Intel x86_64 code')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='tradingindicator-pkg-') as folder:
        staging=Path(folder);resources=staging/'resources';resources.mkdir()
        (resources/'welcome.html').write_text('<html><body><h2>Trading Indicator for Intel Mac</h2><p>Installs the app and its Python runtime in Applications. No Python, Node, Rust or Tauri installation is required.</p><p>Requires macOS 13 or newer. Accounts and market data are not included.</p></body></html>')
        (resources/'conclusion.html').write_text('<html><body><h2>Application installed</h2><p>Open TradingIndicator from Applications. For a laptop migration, select Prepare for migration on first launch. Keep the old laptop running; do not start a second data writer yet.</p><p>Your data stays separate from the app. Installing or updating the app does not transfer or delete your data.</p></body></html>')
        root=staging/'payload';root.mkdir()
        subprocess.run(['ditto',str(app),str(root/app.name)],check=True)
        component=staging/'TradingIndicator-component.pkg'
        plist=staging/'components.plist';plist.write_bytes(plistlib.dumps([{'RootRelativeBundlePath':app.name,'BundleIsRelocatable':False,'BundleIsVersionChecked':True,'BundleHasStrictIdentifier':True}]))
        subprocess.run(['pkgbuild','--root',str(root),'--ownership','recommended','--component-plist',str(plist),'--install-location','/Applications','--identifier',IDENTIFIER,'--version',version,str(component)],check=True)
        xml=staging/'distribution.xml';xml.write_text(distribution(version))
        command=['productbuild','--distribution',str(xml),'--package-path',str(staging),'--resources',str(resources)]
        if identity:command+=['--sign',identity]
        subprocess.run([*command,str(output)],check=True)
    with output.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    output.with_suffix('.pkg.sha256').write_text(digest+'  '+output.name+'\n')
    metadata={'format':1,'version':version,'platform':'macOS','architecture':'x86_64','minimum_macos':'13.0','installer':output.name,'sha256':digest,'installer_signed':bool(identity),'notarized':False,'data_included':False,'automatic_service_start':False,'frozen_smoke':smoke}
    sender=app.parent/'TradingIndicator-USB-Sender.pyz'
    metadata['usb_staging_enabled']=sender.is_file()
    if sender.is_file():
        with sender.open('rb') as stream:metadata['sender_sha256']=hashlib.file_digest(stream,'sha256').hexdigest()
    output.with_suffix('.pkg.json').write_text(json.dumps(metadata,indent=2)+'\n')
    return metadata

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--app',type=Path,default=Path('dist/TradingIndicator.app'));parser.add_argument('--output',type=Path,default=Path('dist/TradingIndicator-Intel-macOS.pkg'));parser.add_argument('--version',default='0.6.3');parser.add_argument('--installer-identity')
    args=parser.parse_args();print(json.dumps(build(args.app,args.output,args.version,args.installer_identity),indent=2))

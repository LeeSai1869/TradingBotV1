"""Authenticated final byte changes and one-producer handover. Never deletes data.

The baseline has already passed complete SHA and SQLite verification. Final
verification hashes the complete candidate against the stopped source; it does
not repeat an unbounded, multi-hour SQLite quick_check on the large databases.
"""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import time

from . import raw_recovery, raw_snapshot, raw_transfer, usb, usb_session as session

ROOT = 'TradingIndicator-Finalisation'
BLOCK = 1024 * 1024
PACKET = 64 * BLOCK


def signed(key, name, value):
    return {name: value, 'mac': usb.sign(key, value)}


def authenticated(path, key, name):
    envelope = session.load(path)
    value = envelope[name]
    usb.verify(key, value, envelope['mac'])
    return value


def digest_value(value):
    return hashlib.sha256(usb.canonical(value)).hexdigest()


def identity(value):
    if not isinstance(value, str) or len(value) != 32 or any(c not in '0123456789abcdef' for c in value):
        raise ValueError('Invalid handover identity')
    return value


def baseline_report(path, state):
    report = authenticated(path, bytes.fromhex(state['key']), 'report')
    if (report.get('kind') != 'BASELINE_VERIFIED' or report.get('session') != state['session']
            or report.get('complete') is not True or report.get('integrity_ok') is not True):
        raise ValueError('A complete authenticated Intel baseline report is required')
    expected = {(f['target'], f['size']) for f in state['files']}
    if {(f['target'], f['size']) for f in report['files']} != expected:
        raise ValueError('Baseline report catalog mismatch')
    return report


def assert_stopped(state):
    """Fail closed if any known original service or database user has returned."""
    for item in state.get('disabled',state['services']):
        if subprocess.run(['launchctl', 'print', item['domain']], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            raise ValueError('Original service is running: ' + item['label'])
    paths = state['source_databases']
    result = subprocess.run(['lsof', '-t', *paths], capture_output=True, text=True)
    if result.returncode != 1 or result.stdout.strip() or result.stderr.strip():
        raise ValueError('Original database handles must remain closed before handover')
    for path, expected in state.get('source_fingerprints', []):
        stat = Path(path).stat()
        if [stat.st_size, stat.st_mtime_ns] != expected:
            raise ValueError('Original data changed after the final freeze; do not authorize an older snapshot')


def set_disabled(items, disabled):
    for item in items:
        subprocess.run(['launchctl', 'disable' if disabled else 'enable', item['domain']], check=True, capture_output=True, text=True)


def restore_original(state):
    loaded={item['label'] for item in state['services']}
    for item in state.get('disabled',[]):
        set_disabled([item],False if item['label'] in loaded else item.get('was_disabled',False))
    raw_snapshot.resume_services(state['services'])
    for item in state.get('disabled',[]):
        if item['label'] in loaded and item.get('was_disabled',False):set_disabled([item],True)


def freeze(project, baseline_file, final_file, drive, databases, extra=(), *,
           clone=raw_snapshot.clone_file, manage_services=True, minimum_free=raw_snapshot.RESERVE):
    """Capture a FRESH snapshot and leave original agents stopped across logins."""
    final_file = Path(final_file)
    if final_file.exists():
        state = session.load(final_file)
        if state['phase'] in ('frozen', 'exported', 'authorized'):
            if manage_services: assert_stopped(state)
            return state
        if state['phase'] == 'aborted':
            suffix = '.aborted-' + state['session'] + '.json'
            final_file.replace(final_file.with_name('handover' + suffix))
            snap = final_file.with_name('handover-snapshot.json')
            if snap.exists(): snap.replace(snap.with_name('handover-snapshot' + suffix))
        else:
            raise ValueError('An incomplete handover exists; inspect it before retrying')
    baseline = session.load(baseline_file)
    raw_transfer.check_source(baseline)
    report_path = Path(drive) / ROOT / 'baseline-verified.json'
    baseline_report(report_path, baseline)
    if len(baseline.get('done', {})) != len(baseline['files']):
        raise ValueError('Finish the baseline export first')
    items = raw_snapshot.services() if manage_services else []
    configured = raw_snapshot.configured_services() if manage_services else []
    known={item['label'] for item in configured}
    configured.extend(item for item in items if item['label'] not in known)
    # A disabled login agent cannot silently restart on the old Mac after reboot.
    disabled = []
    snapshot_file = final_file.with_name('handover-snapshot.json')
    # Persist a recovery record BEFORE disabling even the first login agent.
    state = {'format': 1, 'phase': 'preparing', 'session': secrets.token_hex(16),
             'baseline_session': baseline['session'], 'key': baseline['key'], 'salt': baseline['salt'],
             'snapshot_state': str(snapshot_file), 'baseline_state': str(baseline_file),
             'services': items, 'disabled': disabled}
    session.save(final_file, state)
    try:
        for item in configured:
            disabled.append(item); state['disabled'] = disabled; session.save(final_file, state)
            set_disabled([item], True)
        raw_snapshot.prepare(project, snapshot_file, None, databases, extra,
                             clone=clone, manage_services=manage_services, minimum_free=minimum_free,
                             key_material=(bytes.fromhex(baseline['salt']), bytes.fromhex(baseline['key'])),
                             snapshot_root=final_file.parent / 'file-snapshots', resume_on_success=False)
        snap = session.load(snapshot_file)
        state = {'format': 1, 'phase': 'frozen', 'session': snap['session'],
                 'baseline_session': baseline['session'], 'key': baseline['key'], 'salt': baseline['salt'],
                 'snapshot_state': str(snapshot_file), 'baseline_state': str(baseline_file),
                 'source_databases': [str(Path(p).resolve()) for p, _ in databases],
                 'source_fingerprints': [[str(Path(p).resolve()), [Path(p).stat().st_size, Path(p).stat().st_mtime_ns]] for p, _ in [*databases, *extra]],
                 'services': items, 'captured_utc': snap['captured_utc'], 'disabled': disabled}
        session.save(final_file, state)
        session.save(final_file.parent / 'handover-baseline-report.json', session.load(report_path))
        return state
    except BaseException:
        state['phase'] = 'restore_required'; session.save(final_file, state)
        if manage_services:restore_original(state)
        state['phase'] = 'aborted'; session.save(final_file, state)
        raise


def restore(final_file):
    state = session.load(final_file)
    if state['phase'] == 'authorized':
        raise ValueError('Intel activation has been authorized. Do not restart the original producer')
    if state['phase'] not in ('frozen', 'exported', 'aborted', 'preparing', 'restore_required'):
        raise ValueError('No recoverable final freeze exists')
    restore_original(state)
    state['phase'] = 'aborted'; session.save(final_file, state)
    return {'status': 'ORIGINAL_RESTORED', 'data_retained': True, 'intel_activation_allowed': False}


def export(final_file, drive, *, progress=None, check_services=True):
    state = session.load(final_file)
    if state['phase'] not in ('frozen', 'exported'):
        raise ValueError('Create a fresh final freeze first')
    if check_services: assert_stopped(state)
    key = bytes.fromhex(state['key']); drive = Path(drive)
    folder = drive / ROOT / state['session']; folder.mkdir(parents=True, exist_ok=True)
    manifest_file = folder / 'manifest.json'
    if manifest_file.is_file():
        value = authenticated(manifest_file, key, 'manifest')
        if value['session'] != state['session']: raise ValueError('Handover session mismatch')
        for packet in value['packets']:
            if session.digest(session.safe_file(folder, packet['file'])) != packet['sha256']:
                raise ValueError('Final USB packet is damaged; retain data and retry')
        state.update(phase='exported', manifest=value); session.save(final_file, state)
        session.save(drive / ROOT / 'current.json', {'session': state['session']})
        return {'status': 'FINAL_USB_READY', 'changed_bytes': value['changed_bytes'], 'original_workers': 'OFF'}
    baseline = session.load(state['baseline_state']); raw_transfer.check_source(baseline)
    snap = session.load(state['snapshot_state']); raw_transfer.check_source(snap)
    old = {f['target']: f for f in baseline['files']}
    new = {f['target']: f for f in snap['files']}
    if set(old) - set(new): raise ValueError('A baseline file disappeared; no deletion is propagated automatically')
    packets = []; files = []; ranges = []; payload = bytearray(); changed = scanned = 0
    started = time.monotonic()

    def flush():
        nonlocal payload, ranges
        if not ranges: return
        # At most 64 MiB plaintext in memory; no plaintext temporary files on USB.
        name = f"delta-{len(packets):06d}.tiu"; path = folder / name
        plain_sha = hashlib.sha256(payload).hexdigest()
        checkpoint = folder / (name + '.json')
        if checkpoint.is_file():
            prior = authenticated(checkpoint, key, 'packet')
            if prior['plain_sha256'] != plain_sha or prior['ranges'] != ranges or session.digest(path) != prior['sha256']:
                raise ValueError('An interrupted export differs from its frozen checkpoint')
            packet = prior
        else:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
            nonce = secrets.token_bytes(12); header = raw_transfer.MAGIC + nonce
            cipher = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor(); cipher.authenticate_additional_data(header)
            partial = folder / (name + '.part')
            with partial.open('wb') as out:
                out.write(header)
                for pos in range(0, len(payload), BLOCK): out.write(cipher.update(payload[pos:pos + BLOCK]))
                out.write(cipher.finalize()); out.write(cipher.tag); out.flush(); os.fsync(out.fileno())
            partial.replace(path)
            packet = {'file': name, 'length': len(payload), 'plain_sha256': plain_sha,
                      'sha256': session.digest(path), 'ranges': ranges}
            session.save(checkpoint, signed(key, 'packet', packet))
        packets.append(packet); payload = bytearray(); ranges = []

    for item in snap['files']:
        prior = old.get(item['target']); before_hash = hashlib.sha256(); after_hash = hashlib.sha256(); offset = 0
        base = Path(prior['path']).open('rb') if prior else None
        try:
            with Path(item['path']).open('rb') as fresh:
                while True:
                    a = base.read(BLOCK) if base else b''; b = fresh.read(BLOCK)
                    if not a and not b: break
                    before_hash.update(a); after_hash.update(b)
                    if a != b and b:
                        if len(payload) + len(b) > PACKET: flush()
                        if shutil.disk_usage(drive).free < len(payload) + len(b) + 2_000_000_000:
                            raise ValueError('Final changes exceed available USB space; original remains stopped, data retained')
                        ranges.append({'target': item['target'], 'offset': offset, 'length': len(b),
                                       'before_length': len(a), 'before_sha256': hashlib.sha256(a).hexdigest(),
                                       'after_sha256': hashlib.sha256(b).hexdigest()})
                        payload.extend(b); changed += len(b)
                    offset += BLOCK; scanned += len(b)
                    if progress and (offset % (256 * BLOCK) == 0):
                        progress({'file': item['target'], 'scanned': scanned, 'changed': changed})
        finally:
            if base: base.close()
        files.append({'target': item['target'], 'base_size': prior['size'] if prior else 0,
                      'base_sha256': before_hash.hexdigest(), 'size': item['size'],
                      'sha256': after_hash.hexdigest(), 'database': item['database']})
    flush()
    report = authenticated(Path(final_file).parent / 'handover-baseline-report.json', key, 'report')
    hashes = {f['target']: f['sha256'] for f in report['files']}
    if any(f['target'] in old and hashes.get(f['target']) != f['base_sha256'] for f in files):
        raise ValueError('Source baseline no longer matches the verified Intel baseline')
    if check_services: assert_stopped(state)
    value = {'format': 3, 'mode': 'FINAL_BINARY_CHANGES', 'session': state['session'],
             'baseline_session': state['baseline_session'], 'salt': state['salt'],
             'files': files, 'packets': packets, 'changed_bytes': changed,
             'source_captured_utc': state['captured_utc'], 'source_workers_stopped': True,
             'seconds': round(time.monotonic() - started, 3), 'activation_allowed': False}
    session.save(manifest_file, signed(key, 'manifest', value))
    session.save(drive / ROOT / 'current.json', {'session': state['session']})
    state.update(phase='exported', manifest=value); session.save(final_file, state)
    return {'status': 'FINAL_USB_READY', 'changed_bytes': changed, 'original_workers': 'OFF', 'data_retained': True}


def open_manifest(profile, drive, password):
    drive = Path(drive); pointer = session.load(drive / ROOT / 'current.json')
    sid = identity(pointer['session']); folder = drive / ROOT / sid
    envelope = session.load(folder / 'manifest.json'); value = envelope['manifest']
    if value.get('format') != 3 or value.get('mode') != 'FINAL_BINARY_CHANGES' or value.get('session') != sid:
        raise ValueError('Invalid final transfer manifest')
    baseline = identity(value['baseline_session'])
    archive = Path(profile) / 'raw-migrations' / baseline / 'archive'
    key = raw_recovery.authenticate(folder, envelope, password, recovery_files=archive.glob('*/unlock-*.json'), recovery_identity=baseline)
    if value.get('source_workers_stopped') is not True or value.get('activation_allowed') is not False:
        raise ValueError('The original must be frozen before final import')
    return folder, value, key


def fingerprint(path):
    stat = Path(path).stat()
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def receive(profile, drive, password, *, clone=raw_snapshot.clone_file, progress=None):
    profile = Path(profile).resolve(); drive = Path(drive)
    if not (profile / 'migration-pending.json').is_file(): raise ValueError('Final import requires workers OFF')
    folder, value, key = open_manifest(profile, drive, password)
    base_home = profile / 'raw-migrations' / value['baseline_session']
    report = authenticated(base_home / 'baseline-verified.json', key, 'report')
    if report.get('kind') != 'BASELINE_VERIFIED' or not report.get('integrity_ok') or not report.get('complete'):
        raise ValueError('Run complete baseline verification first')
    baseline = {f['target']: f for f in report['files']}
    final_home = profile / 'final-migrations' / value['session']; final_home.mkdir(parents=True, exist_ok=True, mode=0o700)
    manifest_hash = digest_value(value); saved_manifest = final_home / 'manifest.json'
    if saved_manifest.exists() and authenticated(saved_manifest, key, 'manifest') != value:
        raise ValueError('Final manifest changed during resume')
    session.save(saved_manifest, signed(key, 'manifest', value))
    state_path = final_home / 'receive.json'
    state = authenticated(state_path, key, 'state') if state_path.exists() else {'destination': secrets.token_hex(16), 'packets': [], 'verified': {}}
    candidate = final_home / 'candidate'
    seen = set()
    for item in value['files']:
        name = item['target']
        if name in seen: raise ValueError('Duplicate final file')
        seen.add(name); target = raw_transfer.target_path(candidate, name)
        prior = baseline.get(name)
        if prior and (prior['sha256'] != item['base_sha256'] or prior['size'] != item['base_size']):
            raise ValueError('Final update targets a different baseline')
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if prior:
                original = raw_transfer.target_path(base_home / 'parts', name)
                if original.stat().st_size != prior['size'] or original.stat().st_mtime_ns != prior['mtime_ns']:
                    raise ValueError('Verified baseline changed since its health check')
                clone(original, target)
                if original.samefile(target): raise ValueError('Final candidate must be an independent APFS clone')
            else:
                target.touch(mode=0o600)
    if set(baseline) - seen: raise ValueError('Final catalog dropped a baseline file')
    for number, packet in enumerate(value['packets']):
        if number in state['packets']: continue
        source = session.safe_file(folder, packet['file'])
        if session.digest(source) != packet['sha256']: raise ValueError('Final USB packet checksum failed')
        if sum(r['length'] for r in packet['ranges']) != packet['length'] or packet['length'] > PACKET:
            raise ValueError('Invalid final byte ranges')
        retrying = state.get('inflight') == number
        state['inflight'] = number; session.save(state_path, signed(key, 'state', state))
        for plain in raw_transfer.decrypt(source, key, packet, final_home):
            for part in packet['ranges']:
                if part['target'] not in seen or part['offset'] < 0 or not 0 < part['length'] <= BLOCK:
                    raise ValueError('Invalid final byte range')
                data = plain.read(part['length'])
                if hashlib.sha256(data).hexdigest() != part['after_sha256']: raise ValueError('Final block checksum failed')
                target = raw_transfer.target_path(candidate, part['target'])
                with target.open('r+b') as out:
                    out.seek(part['offset']); current = out.read(max(part['before_length'], part['length']))
                    if hashlib.sha256(current[:part['length']]).hexdigest() != part['after_sha256']:
                        if not retrying and hashlib.sha256(current[:part['before_length']]).hexdigest() != part['before_sha256']:
                            raise ValueError('Candidate differs from baseline; original files retained')
                        out.seek(part['offset']); out.write(data)
                    out.flush(); os.fsync(out.fileno())
        state['packets'].append(number); state.pop('inflight', None); session.save(state_path, signed(key, 'state', state))
        if progress: progress({'phase': 'Applying final changes', 'file': packet['file'], 'done': number + 1, 'total': len(value['packets']), 'unit': 'packets'})
    # Durable per-file checkpoints avoid repeating completed large SHA scans.
    for item in value['files']:
        target = raw_transfer.target_path(candidate, item['target'])
        prior = state['verified'].get(item['target'])
        if prior and prior['fingerprint'] == fingerprint(target) and prior['sha256'] == item['sha256']: continue
        with target.open('r+b') as stream: stream.truncate(item['size']); stream.flush(); os.fsync(stream.fileno())
        before = fingerprint(target); sha = hashlib.sha256(); done = 0
        with target.open('rb') as stream:
            while block := stream.read(8 * BLOCK):
                sha.update(block); done += len(block)
                if progress and done % (256 * BLOCK) == 0:
                    progress({'phase': 'Verifying final bytes', 'file': item['target'], 'done': done, 'total': item['size'], 'unit': 'bytes'})
        if sha.hexdigest() != item['sha256'] or before != fingerprint(target): raise ValueError('Final complete-file checksum failed: ' + item['target'])
        if item['database']:
            with closing(sqlite3.connect(target.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)) as conn:
                conn.execute('PRAGMA query_only=ON'); conn.execute('SELECT name,sql FROM sqlite_master').fetchall()
        state['verified'][item['target']] = {'sha256': sha.hexdigest(), 'fingerprint': fingerprint(target)}
        session.save(state_path, signed(key, 'state', state))
    receipt = {'kind': 'FINAL_BYTES_VERIFIED', 'session': value['session'], 'baseline_session': value['baseline_session'],
               'destination': state['destination'], 'manifest_sha256': manifest_hash,
               'files': [{'target': f['target'], 'sha256': f['sha256'], 'size': f['size']} for f in value['files']],
               'baseline_sqlite_quick_check_passed': True, 'final_sqlite_check': 'schema readable; complete file hashes match stopped source',
               'activation_allowed': False}
    envelope = signed(key, 'receipt', receipt)
    session.save(final_home / 'receipt.json', envelope); session.save(folder / 'receipt.json', envelope)
    return {'status': 'FINAL_BYTES_VERIFIED', 'session': value['session'], 'workers': 'OFF', 'original_data_retained': True}


def authorize(final_file, drive, *, check_services=True):
    state = session.load(final_file)
    if state['phase'] not in ('exported', 'authorized'): raise ValueError('Export and verify final changes on Intel first')
    if check_services: assert_stopped(state)
    key = bytes.fromhex(state['key']); folder = Path(drive) / ROOT / state['session']
    receipt = authenticated(folder / 'receipt.json', key, 'receipt')
    value = state['manifest']
    expected = [{'target': f['target'], 'sha256': f['sha256'], 'size': f['size']} for f in value['files']]
    if (receipt.get('kind') != 'FINAL_BYTES_VERIFIED' or receipt.get('session') != state['session']
            or receipt.get('baseline_session') != state['baseline_session']
            or receipt.get('manifest_sha256') != digest_value(value) or receipt.get('files') != expected):
        raise ValueError('Intel receipt does not verify this exact final snapshot')
    token = {'kind': 'AUTHORIZE_INTEL', 'session': state['session'], 'destination': identity(receipt['destination']),
             'manifest_sha256': digest_value(value), 'original_services_disabled': True}
    if state.get('authorization') and state['authorization'] != token:
        raise ValueError('A different Intel destination was already authorized')
    # Persist the irreversible producer decision BEFORE placing authorization on USB.
    state.update(phase='authorized', authorization=token); session.save(final_file, state)
    session.save(folder / 'authorization.json', signed(key, 'authorization', token))
    return {'status': 'INTEL_AUTHORIZED', 'original_workers': 'OFF', 'original_data_retained': True}


def activate(profile, drive, password, *, compatibility):
    """Deploy independent final files; baseline/archives remain untouched."""
    profile = Path(profile).resolve()
    if not (profile / 'migration-pending.json').exists(): raise ValueError('Profile is already active')
    folder, value, key = open_manifest(profile, drive, password)
    home = profile / 'final-migrations' / value['session']
    receipt = authenticated(home / 'receipt.json', key, 'receipt')
    authorization = authenticated(folder / 'authorization.json', key, 'authorization')
    if authorization != {'kind': 'AUTHORIZE_INTEL', 'session': value['session'], 'destination': receipt['destination'],
                         'manifest_sha256': digest_value(value), 'original_services_disabled': True}:
        raise ValueError('Source has not authorized this Intel profile')
    state = authenticated(home / 'receive.json', key, 'state')
    deployed_path = home / 'deployed.json'
    deployed = authenticated(deployed_path, key, 'deployed') if deployed_path.exists() else []
    for item in value['files']:
        name = item['target']; candidate = raw_transfer.target_path(home / 'candidate', name)
        target = raw_transfer.target_path(profile, name)
        verified = state['verified'].get(name)
        if not verified or verified['sha256'] != item['sha256']: raise ValueError('Final file was not verified')
        if name not in deployed:
            if candidate.exists():
                if verified['fingerprint'] != fingerprint(candidate): raise ValueError('Candidate changed after verification')
                target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                # Preserve any first-launch defaults; never overwrite imported baseline files.
                if target.exists():
                    backup = raw_transfer.target_path(home / 'before-activation', name)
                    backup.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    if backup.exists(): raise ValueError('Unexpected activation destination; retain and inspect')
                    target.replace(backup)
                candidate.replace(target)
            elif not target.is_file() or session.digest(target) != item['sha256']:
                raise ValueError('Incomplete activation file; workers remain OFF')
            deployed.append(name); session.save(deployed_path, signed(key, 'deployed', deployed))
        elif not target.is_file() or fingerprint(target)[:3] != verified['fingerprint'][:3] or target.stat().st_mtime_ns != verified['fingerprint'][3]:
            raise ValueError('Deployed file changed before activation completed')
    compatibility(profile)
    result = {'kind': 'INTEL_ACTIVATED', 'session': value['session'], 'manifest_sha256': digest_value(value),
              'destination': receipt['destination'], 'baseline_and_archives_retained': True,
              'original_data_retained': True, 'activated_utc': __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()}
    session.save(profile / 'handover-complete.json', signed(key, 'activation', result))
    session.save(folder / 'activation-receipt.json', signed(key, 'activation', result))
    (profile / 'migration-pending.json').replace(home / 'migration-pending.completed.json')
    return result


def retire_capture(profile):
    """Disable obsolete row tracking on the active Intel copy; retain every row."""
    profile=Path(profile).resolve()
    if (profile/'migration-pending.json').exists() or not (profile/'handover-complete.json').is_file():
        raise ValueError('Migration capture can only be retired on the activated profile')
    files=[*(profile/'storage').glob('*.db'), *(profile/'storage/liquidity').glob('*.db'), *(profile/'accounts').glob('*.sqlite3')]
    for path in files:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=rw',uri=True,timeout=2)) as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(usb.PREFIX+'state',)).fetchone():continue
            columns={r[1] for r in conn.execute('PRAGMA table_info('+usb.ident(usb.PREFIX+'state')+')')}
            if not {'session','signature','invalid','nkeys','maxkeys','cookie'}<=columns:
                raise ValueError('Unexpected migration capture metadata; do not change it automatically')
            conn.execute('UPDATE '+usb.ident(usb.PREFIX+'state')+' SET invalid=1 WHERE invalid=0');conn.commit()

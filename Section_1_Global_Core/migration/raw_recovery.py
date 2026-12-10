"""Source-authorized encrypted session-key recovery; never export a plaintext key."""
import secrets
from pathlib import Path
from . import usb,usb_session as session

ALPHABET='ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def normalized(code):
    value=''.join(str(code).upper().split()).replace('-','')
    if value.startswith('TI'):value=value[2:]
    if len(value)!=20 or any(c not in ALPHABET for c in value):raise ValueError('Recovery code must contain TI- followed by four groups of five English letters/digits')
    return value


def create(state_file,drive):
    """Read sender state safely even while another USB is exporting."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    state=session.load(state_file);drive=Path(drive).resolve()
    pointer=session.load(drive/'TradingIndicator-RawTransfer/current.json')
    batch=(drive/pointer['batch']).resolve()
    if not batch.is_relative_to(drive/'TradingIndicator-RawTransfer'):raise ValueError('Invalid raw USB pointer')
    value=session.load(batch/'manifest.json');manifest=value['manifest']
    if manifest.get('session')!=state['session']:raise ValueError('USB belongs to a different snapshot; no recovery file created')
    key=bytes.fromhex(state['key']);usb.verify(key,manifest,value['mac'])
    text=''.join(secrets.choice(ALPHABET) for _ in range(20));code='TI-'+'-'.join(text[i:i+5] for i in range(0,20,5))
    salt=secrets.token_bytes(16);nonce=secrets.token_bytes(12)
    context={'format':1,'kind':'RAW_KEY_RECOVERY','session':state['session']}
    wrapping=usb.password_key(text,salt)
    envelope={**context,'salt':salt.hex(),'nonce':nonce.hex(),'wrapped_key':AESGCM(wrapping).encrypt(nonce,key,usb.canonical(context)).hex()}
    session.save(batch.parent/'unlock.json',envelope)
    return code


def open_key(batch,code,identity,recovery_file=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag
    value=session.load(recovery_file or Path(batch).parent/'unlock.json')
    context={'format':1,'kind':'RAW_KEY_RECOVERY','session':identity}
    if any(value.get(k)!=v for k,v in context.items()):raise ValueError('Recovery file belongs to a different session')
    salt=bytes.fromhex(value['salt']);nonce=bytes.fromhex(value['nonce']);wrapped=bytes.fromhex(value['wrapped_key'])
    if len(salt)!=16 or len(nonce)!=12 or len(wrapped)!=48:raise ValueError('Invalid encrypted recovery file')
    wrapping=usb.password_key(normalized(code),salt)
    try:return AESGCM(wrapping).decrypt(nonce,wrapped,usb.canonical(context))
    except InvalidTag as error:raise ValueError('Recovery code did not authenticate. Use the English keyboard and check every group') from error


def authenticate(batch,value,password,recovery_files=(),recovery_identity=None):
    key=usb.password_key(password,bytes.fromhex(value['manifest']['salt']))
    try:usb.verify(key,value['manifest'],value['mac']);return key
    except ValueError as error:original_error=error
    candidates=[Path(batch).parent/'unlock.json',*recovery_files]
    candidates=[path for path in candidates if path.is_file()]
    if not candidates:raise original_error
    normalized(password)
    for path in candidates:
        if path.stat().st_size>16384:continue
        try:
            key=open_key(batch,password,recovery_identity or value['manifest']['session'],recovery_file=path)
            usb.verify(key,value['manifest'],value['mac']);return key
        except ValueError:continue
    raise ValueError('Recovery code did not authenticate. Use the English keyboard and check every group')

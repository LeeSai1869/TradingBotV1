"""USB staging primitives: bounded SQLite change capture and authenticated row packets.

These functions do not activate a destination or stop/delete source data. Capture
installation is an explicit administration action, never an import side effect.
"""
from contextlib import closing,nullcontext
import base64
import gzip
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tempfile

PREFIX='__ti_usb_'
MAGIC=b'TIUSB001'
MAX_PACKET=128*1024**2
MAX_RECORD=16*1024**2


def ident(value):return '"'+value.replace('"','""')+'"'
def literal(value):return "'"+value.replace("'","''")+"'"
def encoded(value):
    if isinstance(value,bytes):return {'$bytes':base64.b64encode(value).decode('ascii')}
    if isinstance(value,(list,tuple)):return [encoded(item) for item in value]
    if isinstance(value,dict):return {key:encoded(item) for key,item in value.items()}
    return value

def decoded(value):
    if isinstance(value,dict) and set(value)=={'$bytes'}:return base64.b64decode(value['$bytes'],validate=True)
    if isinstance(value,list):return [decoded(item) for item in value]
    if isinstance(value,dict):return {key:decoded(item) for key,item in value.items()}
    return value

def canonical(value):return json.dumps(encoded(value),sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sign(key,value):return hmac.new(key,canonical(value),hashlib.sha256).hexdigest()
def verify(key,value,signature):
    if not hmac.compare_digest(sign(key,value),signature):raise ValueError('Transfer password or receipt authentication is incorrect')

def password_key(password,salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    if len(password)<12:raise ValueError('Choose a transfer password with at least 12 characters')
    return Scrypt(salt=salt,length=32,n=32768,r=8,p=1).derive(password.encode())

def readonly(path):
    conn=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=.2)
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,8*1024**2)
    conn.execute('PRAGMA query_only=ON');return conn

def schema(conn):
    return [list(row) for row in conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name") if not row[1].startswith(('sqlite_',PREFIX))]

def schema_hash(conn):return hashlib.sha256(canonical(schema(conn))).hexdigest()

def inventory(conn):
    tables=[]
    for kind,name,table,sql in schema(conn):
        if kind!='table':continue
        if sql.lstrip().upper().startswith('CREATE VIRTUAL TABLE'):raise ValueError('Virtual table needs a separate migration adapter: '+name)
        cols=list(conn.execute(f'PRAGMA table_xinfo({ident(name)})'))
        names={row[1].lower() for row in cols}
        writable=[row[1] for row in cols if row[6]==0]
        alias=next((key for key in ('_rowid_','rowid','oid') if key not in names),None)
        rowid=False
        if alias:
            try:conn.execute(f'SELECT {alias} FROM {ident(name)} LIMIT 0');rowid=True
            except sqlite3.OperationalError:pass
        keys=[alias] if rowid else [row[1] for row in sorted(cols,key=lambda c:c[5]) if row[5]]
        if not keys:raise ValueError('Table has no supported stable identity: '+name)
        if not rowid:
            types={row[1]:row[2].upper() for row in cols}
            if any(not any(kind in types[key] for kind in ('INT','TEXT','CHAR','CLOB','BLOB')) for key in keys):raise ValueError('Unsupported WITHOUT ROWID key type: '+name)
        order=','.join(ident(key)+' DESC' for key in keys)
        high=conn.execute(f'SELECT {",".join(map(ident,keys))} FROM {ident(name)} ORDER BY {order} LIMIT 1').fetchone()
        unique=[]
        for index in conn.execute(f'PRAGMA index_list({ident(name)})').fetchall():
            if not index[2]:continue
            if index[4]:raise ValueError('Partial unique index requires a separate adapter: '+name)
            entries=[entry for entry in conn.execute(f'PRAGMA index_xinfo({ident(index[1])})') if entry[5]]
            if any(entry[2] is None for entry in entries):raise ValueError('Expression unique index requires a separate adapter: '+name)
            details={row[1]:row for row in cols}
            if any(details[entry[2]][6]!=0 or (details[entry[2]][3] and details[entry[2]][4] is not None) for entry in entries):raise ValueError('Generated/defaulted unique key requires a separate adapter: '+name)
            if any((entry[4] or 'BINARY').upper() not in ('BINARY','NOCASE','RTRIM') for entry in entries):raise ValueError('Custom key collation requires a separate adapter: '+name)
            unique.append([[entry[2],entry[4] or 'BINARY'] for entry in entries])
        tables.append(dict(name=name,columns=writable,keys=keys,rowid=rowid,unique=unique,high=list(high) if high else None,cursor=None,done=high is None))
    return tables

def key_expression(meta,side):
    values=[]
    for name in meta['keys']:
        term=side+'.'+ident(name)
        values.append(f"json_array(typeof({term}),CASE WHEN typeof({term})='blob' THEN hex({term}) ELSE {term} END)")
    return 'json_array('+','.join(values)+')'

def key_values(text):
    result=[]
    for kind,value in json.loads(text):
        if kind=='blob':value=bytes.fromhex(value)
        elif kind not in ('null','integer','real','text'):raise ValueError('Unknown key encoding')
        result.append(value)
    return result

def capture(path,session,limit=2000000):
    """Install only bounded metadata/SQLite triggers; no existing rows are changed."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=rw',uri=True,timeout=.2)) as conn:
        conn.execute('BEGIN IMMEDIATE')
        try:
            existing=conn.execute("SELECT name FROM sqlite_master WHERE substr(name,1,?)=?",(len(PREFIX),PREFIX)).fetchall()
            if existing and not conn.execute('SELECT 1 FROM sqlite_master WHERE name=?',(PREFIX+'state',)).fetchone():raise ValueError('Reserved migration namespace is already in use')
            tables=inventory(conn);signature=schema_hash(conn)
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name=?",(PREFIX+'state',)).fetchone():
                old=conn.execute(f'SELECT session,signature FROM {PREFIX}state').fetchone()
                if old!=(session,signature):raise ValueError('A different migration or schema is already registered')
                conn.rollback();return tables
            conn.execute(f'CREATE TABLE {PREFIX}state(session TEXT NOT NULL, signature TEXT NOT NULL, invalid INTEGER NOT NULL DEFAULT 0, nkeys INTEGER NOT NULL DEFAULT 0, maxkeys INTEGER NOT NULL, cookie INTEGER NOT NULL DEFAULT 0)')
            conn.execute(f'INSERT INTO {PREFIX}state(session,signature,maxkeys) VALUES (?,?,?)',(session,signature,limit))
            conn.execute(f'CREATE TABLE {PREFIX}changes(seq INTEGER PRIMARY KEY AUTOINCREMENT,tbl TEXT NOT NULL,k TEXT NOT NULL,UNIQUE(tbl,k))')
            for meta in tables:
                table=meta['name'];new=key_expression(meta,'NEW');old=key_expression(meta,'OLD')
                for suffix,event,key,extra in [('i','INSERT',new,''),('d','DELETE',old,''),('u','UPDATE',new,''),('m','UPDATE',old,f' AND {old}!={new}')]:
                    name=PREFIX+hashlib.sha256(table.encode()).hexdigest()[:20]+'_'+suffix
                    absent=f'NOT EXISTS(SELECT 1 FROM {PREFIX}changes WHERE tbl={literal(table)} AND k={key})'
                    sql=f'''CREATE TRIGGER {ident(name)} AFTER {event} ON {ident(table)}
                    WHEN (SELECT invalid FROM {PREFIX}state)=0 {extra} BEGIN
                    UPDATE {PREFIX}state SET invalid=1 WHERE nkeys>=maxkeys AND {absent};
                    UPDATE {PREFIX}state SET nkeys=nkeys+1 WHERE invalid=0 AND {absent};
                    INSERT OR REPLACE INTO {PREFIX}changes(tbl,k) SELECT {literal(table)},{key} WHERE (SELECT invalid FROM {PREFIX}state)=0;
                    END'''
                    conn.execute(sql)
                # REPLACE may delete conflicting rows without DELETE triggers when
                # recursive_triggers is OFF. Capture those identities BEFORE it
                # executes, so a later delete cannot leave stale baseline rows.
                matches=[]
                if meta['rowid']:matches.append('previous.'+ident(meta['keys'][0])+' IS NEW.'+ident(meta['keys'][0]))
                for index in meta['unique']:
                    matches.append('('+' AND '.join('previous.'+ident(col)+' COLLATE '+ident(collation)+' = NEW.'+ident(col) for col,collation in index)+')')
                conflict='('+' OR '.join(matches)+')'
                previous=key_expression(meta,'previous')
                unseen=f'{conflict} AND NOT EXISTS(SELECT 1 FROM {PREFIX}changes WHERE tbl={literal(table)} AND k={previous})'
                count=f'(SELECT COUNT(*) FROM {ident(table)} AS previous WHERE {unseen})'
                for suffix,event in [('bi','INSERT'),('bu','UPDATE')]:
                    name=PREFIX+hashlib.sha256(table.encode()).hexdigest()[:20]+'_'+suffix
                    conn.execute(f'''CREATE TRIGGER {ident(name)} BEFORE {event} ON {ident(table)} WHEN (SELECT invalid FROM {PREFIX}state)=0 BEGIN
                    UPDATE {PREFIX}state SET invalid=1 WHERE nkeys+{count}>maxkeys;
                    UPDATE {PREFIX}state SET nkeys=nkeys+{count} WHERE invalid=0;
                    INSERT OR REPLACE INTO {PREFIX}changes(tbl,k) SELECT {literal(table)},{previous} FROM {ident(table)} AS previous WHERE {conflict} AND (SELECT invalid FROM {PREFIX}state)=0;
                    END''')
            cookie=conn.execute('PRAGMA schema_version').fetchone()[0]
            conn.execute(f'UPDATE {PREFIX}state SET cookie=?',(cookie,))
            conn.commit();return tables
        except Exception:conn.rollback();raise

def check_capture(conn,session,signature):
    row=conn.execute(f'SELECT session,signature,invalid,cookie FROM {PREFIX}state').fetchone()
    cookie=conn.execute('PRAGMA schema_version').fetchone()[0]
    if row!=(session,signature,0,cookie) or schema_hash(conn)!=signature:raise ValueError('Migration capture is invalid or the source schema changed; destination must stay inactive')
    expected=6*sum(kind=='table' for kind,*_ in schema(conn))
    actual=conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND substr(name,1,?)=?",(len(PREFIX),PREFIX)).fetchone()[0]
    if actual!=expected:raise ValueError('Migration capture triggers are missing')

def read_base(path,meta,limit=4,connection=None):
    """Read one bounded page; connection is CLOSED before slow USB writes."""
    if meta['done']:return []
    keys=','.join(map(ident,meta['keys']));cols=','.join(map(ident,meta['columns']))
    names=[*meta['keys'],*meta['columns']];n=len(meta['keys']);marks='('+','.join('?' for _ in range(n))+')'
    conditions=[f'({keys})<={marks}'];values=list(meta['high'])
    if meta['cursor'] is not None:conditions.append(f'({keys})>{marks}');values+=meta['cursor']
    with (nullcontext(connection) if connection is not None else closing(readonly(path))) as conn:
        rows=conn.execute(f'SELECT {keys},{cols} FROM {ident(meta["name"])} WHERE '+ ' AND '.join(conditions)+f' ORDER BY {keys} LIMIT ?',(*values,limit)).fetchall()
    return [{'key':list(row[:n]),'row':list(row[n:])} for row in rows]

def read_changes(path,tables,after=0,limit=4):
    metas={table['name']:table for table in tables};records=[]
    with closing(readonly(path)) as conn:
        conn.execute('BEGIN')
        for seq,name,key in conn.execute(f'SELECT seq,tbl,k FROM {PREFIX}changes WHERE seq>? ORDER BY seq LIMIT ?',(after,limit)).fetchall():
            meta=metas[name];values=key_values(key)
            where=' AND '.join(ident(col)+' IS ?' for col in meta['keys'])
            row=conn.execute(f'SELECT {",".join(map(ident,meta["columns"]))} FROM {ident(name)} WHERE {where}',values).fetchone()
            records.append({'seq':seq,'table':name,'key':values,'row':list(row) if row is not None else None})
    return records

def acknowledge(path,session,signature,through):
    """Retire only acknowledged migration metadata; never delete business rows."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=rw',uri=True,timeout=.2)) as conn:
        conn.execute('BEGIN IMMEDIATE');check_capture(conn,session,signature)
        removed=conn.execute(f'DELETE FROM {PREFIX}changes WHERE seq<=?',(through,)).rowcount
        conn.execute(f'UPDATE {PREFIX}state SET nkeys=nkeys-?',(removed,));conn.commit()

def write_packet(path,key,records):
    """Stream compressed encrypted records to a new file; bounded per-record RAM."""
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    path=Path(path);nonce=secrets.token_bytes(12);header=MAGIC+nonce
    cipher=Cipher(algorithms.AES(key),modes.GCM(nonce)).encryptor();cipher.authenticate_additional_data(header)
    total=0
    with path.open('xb') as out:
        out.write(header)
        class Writer:
            def write(self,data):out.write(cipher.update(data));return len(data)
            def flush(self):out.flush()
        with gzip.GzipFile(fileobj=Writer(),mode='wb',compresslevel=1,mtime=0) as stream:
            for record in records:
                line=canonical(record)+b'\n'
                if len(line)>MAX_RECORD:raise ValueError('Transfer record exceeds bounded-memory limit')
                total+=len(line)
                if total>MAX_PACKET:raise ValueError('Transfer packet exceeds size limit')
                stream.write(line)
        out.write(cipher.finalize());out.write(cipher.tag);out.flush();os.fsync(out.fileno())
    with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    return {'file':path.name,'sha256':digest,'bytes':path.stat().st_size,'plain_bytes':total}

def read_packet(path,key,digest,temporary_directory):
    """Authenticate before yielding any record. Scratch is on the receiver disk."""
    from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
    from cryptography.exceptions import InvalidTag
    path=Path(path)
    if not len(MAGIC)+28<=path.stat().st_size<=MAX_PACKET+1024**2:raise ValueError('Encrypted packet is too large')
    with path.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=digest:raise ValueError('USB packet checksum mismatch')
        stream.seek(0);header=stream.read(len(MAGIC)+12)
        if not header.startswith(MAGIC):raise ValueError('Unknown USB transfer format')
        stream.seek(-16,2);tag=stream.read(16);left=stream.tell()-16-len(header);stream.seek(len(header))
        cipher=Cipher(algorithms.AES(key),modes.GCM(header[len(MAGIC):],tag)).decryptor();cipher.authenticate_additional_data(header)
        with tempfile.SpooledTemporaryFile(max_size=2*1024**2,dir=temporary_directory) as plain:
            while left:
                block=stream.read(min(65536,left))
                if not block:raise ValueError('Truncated packet')
                plain.write(cipher.update(block));left-=len(block)
            try:plain.write(cipher.finalize())
            except InvalidTag as error:raise ValueError('Wrong transfer password or damaged packet') from error
            plain.seek(0);total=0
            with gzip.GzipFile(fileobj=plain,mode='rb') as decoded_stream:
                while True:
                    line=decoded_stream.readline(MAX_RECORD+1)
                    if not line:break
                    total+=len(line)
                    if len(line)>MAX_RECORD or total>MAX_PACKET:raise ValueError('Decoded packet exceeds safe limits')
                    yield decoded(json.loads(line))

def apply_rows(conn,meta,records):
    names=([*meta['keys']] if meta['rowid'] else [])+meta['columns']
    statement=f'INSERT OR REPLACE INTO {ident(meta["name"])} ({",".join(map(ident,names))}) VALUES ({",".join("?" for _ in names)})'
    where=' AND '.join(ident(name)+' IS ?' for name in meta['keys'])
    for record in records:
        if record['row'] is None:conn.execute(f'DELETE FROM {ident(meta["name"])} WHERE {where}',record['key'])
        else:conn.execute(statement,([*record['key']] if meta['rowid'] else [])+record['row'])

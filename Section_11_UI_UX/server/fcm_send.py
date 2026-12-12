"""One private stdin request; only a sanitized result is printed to stdout."""
import json
from pathlib import Path
import re
import sys


def credentials(request):
    from google.oauth2 import service_account
    project=request.get('project_id','')
    if not isinstance(project,str) or not re.fullmatch('[a-z][a-z0-9-]{3,62}',project):raise ValueError('Invalid Firebase project')
    path=Path(request['service_account_file'])
    credentials=service_account.Credentials.from_service_account_file(path,scopes=['https://www.googleapis.com/auth/firebase.messaging'])
    if credentials.project_id!=project:raise ValueError('Firebase project does not match credential')
    return credentials


def deliver(request):
    from google.auth.transport.requests import AuthorizedSession
    sender=credentials(request);project=request['project_id']
    with AuthorizedSession(sender) as session:
        response=session.post('https://fcm.googleapis.com/v1/projects/'+project+'/messages:send',json=request['payload'],timeout=5,allow_redirects=False)
        return dict(accepted=response.status_code<300,status=response.status_code)


def main():
    try:
        raw=sys.stdin.read(1_000_001)
        if len(raw)>1_000_000:raise ValueError('Transport request too large')
        request=json.loads(raw)
        if '--validate' in sys.argv:
            credentials(request);result=dict(accepted=True,validated=True)
        else:result=deliver(request)
    except Exception as error:
        result=dict(accepted=False,error=type(error).__name__)
    print(json.dumps(result))
    return 0 if result.get('accepted') else 1

if __name__=='__main__':raise SystemExit(main())

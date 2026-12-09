"""Verify the existing quantlay-ci App's two-repository LSAL installation after owner setup.

No access settings are changed. Tokens exist only in memory and are revoked.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

ORG = 'LSAL-Solutions'
REPOS = ('quantlay-infra', 'quantmodel')
APP_ID = 5156936


def b64(value): return base64.urlsafe_b64encode(value).rstrip(b'=')


def request(path, token, body=None, method='GET'):
    req=urllib.request.Request('https://api.github.com'+path,
        data=None if body is None else json.dumps(body).encode(),method=method,
        headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json',
                 'X-GitHub-Api-Version':'2026-03-10','User-Agent':'tensorlens-selected-repository-access-verification'})
    try:
        with urllib.request.urlopen(req,timeout=30) as response:
            data=response.read()
            return json.loads(data) if data else None
    except urllib.error.HTTPError as error:
        try:message=json.loads(error.read()).get('message')
        except Exception:message='response unavailable'
        raise RuntimeError(f'{method} {path}: HTTP {error.code}: {message}') from None


def verify():
    record=json.loads(subprocess.check_output(['kubectl','-n','quantlay-ops','get','secret','console-github-app','-o','json'],stderr=subprocess.DEVNULL))['data']
    app_id=base64.b64decode(record['GH_APP_ID']).decode()
    if int(app_id)!=APP_ID:raise ValueError('Unexpected estate App identity')
    key=serialization.load_pem_private_key(base64.b64decode(record['GH_APP_PRIVATE_KEY']),password=None)
    now=int(time.time())
    unsigned=b'.'.join([b64(b'{"alg":"RS256","typ":"JWT"}'),b64(json.dumps({'iat':now-60,'exp':now+300,'iss':app_id}).encode())])
    jwt=(unsigned+b'.'+b64(key.sign(unsigned,padding.PKCS1v15(),hashes.SHA256()))).decode()
    installation=request('/orgs/'+ORG+'/installation',jwt)
    if installation['account']['login'].lower()!=ORG.lower() or installation['app_id']!=APP_ID:
        raise ValueError('Unexpected target installation identity')
    if installation.get('suspended_at'):
        raise ValueError('Target installation is suspended')
    if installation['repository_selection'] not in ('selected','all'):
        raise ValueError('Unrecognized installation repository selection')
    for repo in REPOS:
        actual=request(f'/repos/{ORG}/{repo}/installation',jwt)
        if actual['id']!=installation['id']:raise ValueError('Repository is not covered by the target installation')
    token_result=request(f'/app/installations/{installation["id"]}/access_tokens',jwt,
                         {'repositories':list(REPOS),'permissions':{'contents':'read','metadata':'read'}},method='POST')
    token=token_result['token']
    report={'status':'passed','app_id':APP_ID,'organization':ORG,'installation_id':installation['id'],
            'installation_repository_selection':installation['repository_selection'],
            'token_permissions':token_result['permissions'],'token_values_persisted':False,
            'access_changes':False,'flux_changed':False,'recorded_at':datetime.now(timezone.utc).isoformat()}
    try:
        repositories=request('/installation/repositories?per_page=100',token)
        expected={f'{ORG}/{repo}' for repo in REPOS}
        if repositories['total_count']!=2 or {x['full_name'] for x in repositories['repositories']}!=expected:
            raise ValueError('Installation token scope differs from exactly the two authorized repositories')
        report['repositories']=[]
        for repo in REPOS:
            data=request(f'/repos/{ORG}/{repo}',token)
            ref=request(f'/repos/{ORG}/{repo}/git/ref/heads/{data["default_branch"]}',token)
            report['repositories'].append({'full_name':data['full_name'],'id':data['id'],
                                            'default_branch':data['default_branch'],'head':ref['object']['sha']})
    finally:
        request('/installation/token',token,method='DELETE')
        report['temporary_token_revoked']=True
    return report


if __name__=='__main__':
    try:print(json.dumps(verify(),sort_keys=True,indent=2))
    except Exception as error:
        print(json.dumps({'status':'unavailable','error':str(error),'access_changes':False,'token_values_persisted':False}))
        raise SystemExit(1)

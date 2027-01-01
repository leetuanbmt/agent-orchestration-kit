"""Dogfood the real AOK product with the actual CLI, fixture provider, and HTTPS Web UI.

The product source is real and the browser uses a disposable trusted CA. The provider
is scripted, not a native LLM, and the fixture does not grant human approval.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import yaml

from bridge import sandbox


def browser_environment(home: Path) -> dict[str, str]:
    # Linux Playwright normally derives the immutable browser cache from HOME.
    # Preserve its installation location before isolating the TLS trust store.
    env = os.environ.copy()
    if not env.get('PLAYWRIGHT_BROWSERS_PATH'):
        cache = Path(env.get('XDG_CACHE_HOME') or Path.home() / '.cache')
        env['PLAYWRIGHT_BROWSERS_PATH'] = str((cache / 'ms-playwright').resolve())
    env['HOME'] = str(home)
    env['XDG_CONFIG_HOME'] = str(home / '.config')
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chrome', help='explicit Chrome executable; otherwise use installed Playwright Chromium')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--preflight', action='store_true', help='launch the same browser under disposable HOME before expensive QA')
    args = parser.parse_args()
    kit = Path(__file__).resolve().parents[1]
    cli = Path(sys.executable).parent / 'aok'
    objective = 'Restore the real companion pairing heading'
    def run(argv, cwd=None, env=None, **kwargs):
        result = subprocess.run(argv, cwd=cwd, env=env, text=True, capture_output=True, timeout=90, **kwargs)
        if result.returncode:
            raise RuntimeError(f'{Path(argv[0]).name} exited {result.returncode}: {result.stderr[:500]}')
        return result.stdout
    if args.preflight:
        with tempfile.TemporaryDirectory(prefix='aok-browser-preflight-') as tmp:
            node = shutil.which('node'); assert node
            result = run([node, str(kit / 'scripts/companion_browser.cjs')], kit,
                         browser_environment(Path(tmp)),
                         input=json.dumps({'chrome': args.chrome, 'preflight': True}))
            print(result.strip())
        return
    if args.output is None:
        parser.error('--output is required for the full dogfood')
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    source = run(['git','rev-parse','HEAD'], kit).strip()
    with tempfile.TemporaryDirectory(prefix='aok-companion-dogfood-') as tmp:
        work = Path(tmp); root=work/'product'; home=work/'home'; home.mkdir(); bin_dir=work/'bin'; bin_dir.mkdir()
        run(['git','clone','--quiet','--no-hardlinks',str(kit),str(root)])
        shutil.copy2(kit/'tests/fakes/codex', bin_dir/'codex'); (bin_dir/'codex').chmod(0o755)
        env={'PATH':os.pathsep.join([str(bin_dir),str(cli.parent),'/usr/bin','/bin']), 'HOME':str(home), 'USERPROFILE':str(home),
             'AGENT_BRIDGE_HOME':str(work/'state'), 'FAKE_CODEX_DIR':str(work/'fake'), 'FAKE_CODEX_SCENARIO':'ok', 'LANG':'C.UTF-8'}
        def git(*argv):
            return run(['git','-c','user.email=fixture@example.invalid','-c','user.name=Fixture',*argv],root,env).strip()
        def aok(*argv, extra=None):
            text=run([str(cli),*argv],root,env | (extra or {})); return json.loads(text) if text.lstrip().startswith(('{','[')) else text
        aok('init','--force')
        for name in ('orchestrator.yaml','accounts.yaml'):
            (root/'.aok'/name).unlink(missing_ok=True)
        (root/'.aok/settings.yaml').write_text(yaml.safe_dump({'version':1,'runtime':{'verify_sandbox':'auto' if sandbox.backend() else 'none','retry_backoff_s':0}}))
        target='bridge/static/pair.html'; file=root/target; expected=file.read_text()
        assert 'Connect to your workspace' in expected and ';' not in expected
        file.write_text(expected.replace('Connect to your workspace','Unexpected debug heading'))
        git('add','-A'); git('commit','-qm','Disposable dogfood baseline with planted actual UI regression')
        check='python -c "from pathlib import Path; assert \'Connect to your workspace\' in Path(\'bridge/static/pair.html\').read_text()"'
        red=subprocess.run([str(cli.parent/'python'),'-c',"from pathlib import Path; assert 'Connect to your workspace' in Path('bridge/static/pair.html').read_text()"],cwd=root,env=env,capture_output=True)
        assert red.returncode != 0
        spec={'kind':'bug','objective':objective,'allowed_paths':[target],'acceptance_criteria':['Pairing heading is restored in real committed app source'], 'verification_commands':[check], 'max_attempts':2}
        (output/'task-spec.json').write_text(json.dumps(spec,indent=2)+'\n'); spec_path=work/'spec.json'; spec_path.write_text(json.dumps(spec))
        tid=aok('create',str(spec_path))['task_id']
        executed=aok('execute',tid,extra={'FAKE_CODEX_WRITE':target+'='+expected})
        assert executed['state']=='REVIEW', executed
        result=aok('result',tid); assert result['attempts'][-1]['verification']['passed'] is True
        assert file.read_text()==expected and git('diff','--name-only')==target
        # The runtime is executed from the candidate installation, not the mutated product fixture.
        # The repaired file is byte-for-byte equal to that actual installed source.
        git('add',target); git('commit','-qm','Fixture restoration of pairing heading')
        tree=git('rev-parse','HEAD'); before=git('status','--porcelain')
        cert,key=work/'ca.pem',work/'key.pem'
        run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(cert)])
        nss=home/'.pki/nssdb'; nss.mkdir(parents=True)
        run(['certutil','-N','--empty-password','-d','sql:'+str(nss)])
        run(['certutil','-A','-t','C,,','-n','AOK disposable dogfood CA','-i',str(cert),'-d','sql:'+str(nss)])
        # The local Web account route must remain explicitly a recorded route,
        # even when none of the provider CLIs are on this disposable PATH.
        clean_provider_env=env | {'PATH':os.pathsep.join([str(cli.parent),'/usr/bin','/bin'])}
        local=subprocess.Popen([str(cli),'web','--read-only','--port','0'],cwd=root,env=clean_provider_env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        child=subprocess.Popen([str(cli),'companion','--project',str(root),'--host','localhost','--port','0','--cert',str(cert),'--key',str(key)],cwd=root,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            import select
            assert select.select([local.stdout],[],[],15)[0], 'local Web startup timed out'
            local_url=local.stdout.readline().strip().split('aok web: ',1)[1]
            assert select.select([child.stdout],[],[],15)[0], 'companion startup timed out'
            url=child.stdout.readline().strip(); line=child.stdout.readline().strip()
            import re
            match = re.fullmatch(r'AOK companion: https://localhost:(\d+)/',url)
            assert match and line.startswith('Pairing code (one use, 10 minutes): ')
            port = int(match.group(1))
            code=line.split(': ',1)[1]
            node=shutil.which('node'); assert node
            t=time.monotonic()
            browser_env=browser_environment(home)
            receipt=run([node,str(kit/'scripts/companion_browser.cjs')],kit,browser_env,input=json.dumps({'chrome':args.chrome,'base':f'https://localhost:{port}/','code':code,'output':str(output),'objective':objective,'localUrl':local_url}))
            browser=json.loads(receipt); browser['duration_s']=round(time.monotonic()-t,2)
        finally:
            child.terminate(); child.wait(timeout=10)
            local.terminate(); local.wait(timeout=10)
        assert git('rev-parse','HEAD')==tree and git('status','--porcelain')==before
        assert aok('status',tid)['state']=='REVIEW'
        evidence={'source_commit':source,'product':'real AOK cloned source, planted UI defect in disposable repo','provider':'deterministic protocol fixture; native inference NOT_RUN','verification_sandbox':sandbox.backend() or 'none (disposable fixture only)','task_id':tid,'task_state':'REVIEW (no human approval fabricated)','red_exit':red.returncode,'independent_scope_check':'only pair.html changed; restored exact source bytes','browser':browser,'remote_no_worktree_change':True,'native_mobile':'NOT_RUN in this browser probe'}
        (output/'browser-dogfood.json').write_text(json.dumps(evidence,indent=2)+'\n')
        print(json.dumps(evidence,indent=2))

if __name__=='__main__':
    main()

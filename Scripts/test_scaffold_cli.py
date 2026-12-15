#!/usr/bin/env python3
"""Process-level purpose selection/signature tests; no Docker or registry access."""
import argparse, base64, copy, datetime, hashlib, json, os, pathlib, platform, subprocess, tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--sprout', required=True)
parser.add_argument('--output-dir', required=True)
args = parser.parse_args()
binary = str(pathlib.Path(args.sprout).resolve())
out = pathlib.Path(args.output_dir).resolve()
out.mkdir(parents=True, exist_ok=True)
checks = []

def run(name, argv, expected=0, stdin=None):
    result = subprocess.run([binary] + argv, input=stdin, text=True, capture_output=True, timeout=30)
    (out / (name + '.stdout')).write_text(result.stdout)
    (out / (name + '.stderr')).write_text(result.stderr)
    checks.append({'name': name, 'exit_code': result.returncode, 'expected': expected})
    assert result.returncode == expected, (name, result.returncode, result.stderr)
    return result.stdout

with tempfile.TemporaryDirectory(prefix='sprout-scaffold-cli-') as temporary:
    root = pathlib.Path(temporary)
    domain = 'scaffold-install-test.invalid'
    owners = str(root / 'owners')
    owner = json.loads(run('owner', ['owner', 'init', '--domain', domain, '--root', owners]))
    key = owner['identity_public_key']
    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = lambda value: value.isoformat(timespec='seconds').replace('+00:00', 'Z')
    host = ('linux' if platform.system() == 'Linux' else 'macos') + ('-arm64' if platform.machine() in ('aarch64', 'arm64') else '-x86_64')
    digest = '294aaf0c09a329bd97f32a52cab3075f3c3474be046f6d4c730bdcbf26e9f565'
    artifact = {'artifact_id': 'cellscaffold-web-test', 'name': 'CellScaffold web test', 'kind': 'cellscaffold',
                'platform': host, 'semver': '2026.10.13-test', 'channel': 'stable',
                'download_url': 'https://ghcr.io/v2/digipomps/cellscaffold-web/manifests/sha256:' + digest,
                'sha256_b64url': base64.urlsafe_b64encode(bytes.fromhex(digest)).decode().rstrip('='),
                'signing': [{'type': 'catalog-ed25519', 'identity': key}],
                'purpose_ids': ['purpose://test.scaffold.operations'], 'dependencies': [],
                'installation': {'format': 'oci-image', 'image': 'ghcr.io/digipomps/cellscaffold-web@sha256:' + digest,
                                 'container_platform': 'linux/arm64' if host == 'linux-arm64' else 'linux/amd64'}}
    catalog = {'version': '1.1', 'catalog_id': 'cli-process-test', 'scaffold_domain': domain,
               'issued_at': stamp(now - datetime.timedelta(seconds=5)), 'expires_at': stamp(now + datetime.timedelta(hours=1)),
               'issued_by': key, 'artifacts': [artifact], 'signature': {'alg': 'Ed25519', 'sig': ''}}
    unsigned = root / 'unsigned.json'
    unsigned.write_text(json.dumps(catalog))
    signed = root / 'catalog.json'
    run('sign', ['software', 'sign-catalog', '--domain', domain, '--root', owners, '--unsigned', str(unsigned), '--out', str(signed)])
    common = ['--domain', domain, '--catalog', str(signed), '--root', str(root / 'install-state'), '--trusted-publisher-key', key]
    purposes = json.loads(run('purposes', ['scaffold', 'purposes'] + common))
    assert purposes == ['purpose://test.scaffold.operations']
    plan = json.loads(run('plan', ['scaffold', 'plan'] + common + ['--purpose', purposes[0]]))
    assert [a['artifact_id'] for a in plan['artifacts']] == ['cellscaffold-web-test']
    run('unknown-purpose', ['scaffold', 'plan'] + common + ['--purpose', 'purpose://unknown'], 2)
    run('untrusted-publisher', ['scaffold', 'plan'] + common[:-4] + ['--root', str(root / 'untrusted'), '--trusted-publisher-key', base64.urlsafe_b64encode(bytes(32)).decode().rstrip('='), '--purpose', purposes[0]], 2)
    run('missing-pin', ['scaffold', 'install', '--domain', domain, '--catalog', str(signed), '--root', str(root / 'unpinned'), '--purpose', purposes[0], '--yes'], 2)
    run('declined-installation', ['scaffold', 'install'] + common + ['--purpose', purposes[0], '--download-only'], stdin='nei\n')
    run('scaffoldadmin-role', ['onboard', '--role', 'scaffoldadmin'] + common + ['--download-only'], stdin='1\nnei\n')
    run('service-requires-origin', ['scaffold', 'install'] + common + ['--purpose', purposes[0], '--yes'], 2)
    run('service-requires-signed-profile', ['scaffold', 'install'] + common + ['--purpose', purposes[0], '--yes', '--public-origin', 'https://test.example.org'], 2)
    forged = json.loads(signed.read_text())
    forged['artifacts'][0]['purpose_ids'].append('purpose://forged')
    signed.write_text(json.dumps(forged))
    run('tampered-purpose-signature', ['scaffold', 'plan'] + common + ['--purpose', 'purpose://forged'], 2)
    # Signed, complete three-role fixture on the actual CLI platform.
    stack = []
    for name, role in [('node', 'node-agent'), ('admin', 'admin'), ('web', 'web-stack')]:
        item = copy.deepcopy(artifact)
        digest = hashlib.sha256(name.encode()).hexdigest()
        item.update(artifact_id=name, kind='scaffold-bundle' if name == 'node' else 'cellscaffold',
                    purpose_ids=['purpose://operate-local-haven-agent'] if name == 'web' else [],
                    dependencies=[stack[-1]['artifact_id']] if stack else [],
                    sha256_b64url=base64.urlsafe_b64encode(bytes.fromhex(digest)).decode().rstrip('='),
                    download_url='https://registry.example.org/v2/team/' + name + '/manifests/sha256:' + digest)
        item['installation'].update(service_profile='cellscaffold-' + role + '-v1',
                                    image='registry.example.org/team/' + name + '@sha256:' + digest)
        stack.append(item)
    catalog['artifacts'] = stack
    unsigned.write_text(json.dumps(catalog))
    signed = root / 'server-catalog.json'
    run('sign-stack', ['software', 'sign-catalog', '--domain', domain, '--root', owners, '--unsigned', str(unsigned), '--out', str(signed)])
    state = root / 'preview-state'
    preview = ['server', 'plan', '--domain', domain, '--catalog', str(signed), '--root', str(state),
               '--trusted-publisher-key', key]
    summary = run('server-preview', preview, stdin='1\nwork.example.org\n')
    assert 'https://admin.work.example.org' in summary and 'https://work.example.org' in summary
    assert summary.index('team/node@') < summary.index('team/admin@') < summary.index('team/web@')
    assert '127.0.0.1:9089' in summary and '127.0.0.1:9098' in summary
    run('server-pause', preview, stdin='/pause\n')
    run('server-reject-silent-install', preview + ['--yes'], 2)
    run('server-reject-invalid-host', preview, 2, stdin='1\n127.0.0.1\n')
    run('server-reject-conflicting-port', preview + ['--admin-port', '9089'], 2, stdin='1\nwork.example.org\n')
    run('server-reject-no-key', preview[:-2], 2)
    changed = json.loads(signed.read_text())
    changed['artifacts'][-1]['dependencies'] = []
    signed.write_text(json.dumps(changed))
    run('server-reject-tampering', preview, 2, stdin='1\nwork.example.org\n')
    assert not state.exists(), 'Guided preview must not commit trust, identity or installation state'
    assert not (root / 'install-state' / 'installations').exists(), 'Plan/decline must not install or invoke Docker'
(out / 'results.json').write_text(json.dumps({'checks': checks, 'passed': len(checks), 'download_attempts': 0}, indent=2) + '\n')
print(json.dumps({'passed': len(checks), 'output': str(out), 'download_attempts': 0}))

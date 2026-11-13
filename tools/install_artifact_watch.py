"""Install the local Artifact-export watcher; existing downloads are not imported."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time
ROOT = Path(__file__).resolve().parents[1]
label = 'local.vliw-book.artifact-sync'
agent = Path.home() / 'Library/LaunchAgents' / (label + '.plist')
agent.parent.mkdir(parents=True, exist_ok=True)
(ROOT / 'build').mkdir(exist_ok=True)
inbox = Path.home() / 'VLIW-교재-동기화'
inbox.mkdir(exist_ok=True)
state = ROOT / 'build/artifact-watch-state.json'
if not state.exists() or json.loads(state.read_text()).get('folder') != str(inbox):
    state.write_text(json.dumps({'installed_at': time.time(), 'status': 'watching new VLIW HTML exports', 'folder': str(inbox)}, indent=2) + '\n')
config = {'Label': label, 'ProgramArguments': [sys.executable, str(ROOT / 'tools/watch_artifact.py'), '--once', '--inbox', str(inbox)], 'WorkingDirectory': str(ROOT), 'RunAtLoad': True, 'StartInterval': 30, 'EnvironmentVariables': {'PATH': os.environ['PATH']}, 'StandardOutPath': str(ROOT / 'build/artifact-watch.log'), 'StandardErrorPath': str(ROOT / 'build/artifact-watch-errors.log')}
agent.write_bytes(plistlib.dumps(config))
service = 'gui/' + str(os.getuid())
subprocess.run(['launchctl', 'bootout', service + '/' + label], capture_output=True)
subprocess.run(['launchctl', 'bootstrap', service, str(agent)], check=True)
print('Installed ' + str(agent))
print('New VLIW*.html exports in ' + str(inbox) + ' will be checked every 30 seconds while this Mac is logged in.')

#!/usr/bin/env node
'use strict';

// Keep this check first, and the file free of newer syntax, so an old Node.js explains itself instead of crashing.
if (Number(process.versions.node.split('.')[0]) < 20) {
  console.error(`ERROR: Dravux needs Node.js 20 or newer; this is ${process.versions.node}. Nothing was installed.
Install Node.js from https://nodejs.org/en/download, open a new terminal, and run this command again.`);
  process.exit(3);
}

const { spawn, spawnSync } = require('node:child_process');
const { constants } = require('node:os');
const path = require('node:path');

const HELP = `Usage: dravux setup  [host] [scope]
       dravux verify <host> <scope>
       dravux doctor [--project-dir PATH]
       dravux <host> <scope>              same as setup

Hosts: --claude                           .claude/skills/dravux
       --agents, --codex, --antigravity,
       --grok, --copilot                  .agents/skills/dravux
Scope: --personal                         your home folder, for every project
       --project-dir PATH                 one existing project folder

setup asks for anything you leave out when it runs in a terminal.
verify confirms an installed copy matches this package byte for byte.
doctor checks Python, the bundled self-test, installed copies, and extra copies.
Existing installs are never overwritten. Requires Node.js >=20 and Python >=3.10.`;

// Not an assert: python -O and PYTHONOPTIMIZE remove those.
const PROBE = "import sys; sys.exit(1) if sys.version_info < (3, 10) else print('DRAVUX_PY_OK:' + sys.executable)";
const CANDIDATES = process.platform === 'win32'
  ? [['py', '-3'], ['python'], ['python3']]
  : [['python3'], ['python']];

/** The first command that really is Python 3.10+. Store stubs print nothing or exit 9009, so they never match. */
function findPython() {
  return CANDIDATES.find(([command, ...prefix]) => {
    const probe = spawnSync(command, [...prefix, '-c', PROBE], {
      encoding: 'utf8', timeout: 5000, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'],
    });
    return !probe.error && probe.status === 0 && /^DRAVUX_PY_OK:\S/m.test(probe.stdout);
  });
}

function main(args) {
  if (args.length === 0 || args.includes('--help') || args.includes('-h')) {
    console.log(HELP);
    return;
  }
  const python = findPython();
  if (!python) {
    console.error(`ERROR: Dravux needs Python 3.10 or newer, and none of these commands is one: ${
      CANDIDATES.map((candidate) => candidate.join(' ')).join(', ')}. Nothing was installed.
Install Python from https://www.python.org/downloads/, open a new terminal, and run this command again.`);
    process.exitCode = 3;
    return;
  }
  const [command, ...prefix] = python;
  const installer = path.join(__dirname, '..', 'scripts', 'dravux_installer.py');
  const child = spawn(command, [...prefix, '-B', installer, ...args], { stdio: 'inherit', windowsHide: true });
  for (const signal of ['SIGHUP', 'SIGINT', 'SIGTERM']) {
    process.on(signal, () => child.kill(signal)); // The installer cleans up, then reports 128 + the signal.
  }
  child.on('error', (error) => {
    console.error(`ERROR: could not start Python: ${error.message}`);
    process.exit(3);
  });
  child.on('exit', (code, signal) => process.exit(code === null ? 128 + (constants.signals[signal] || 0) : code));
}

main(process.argv.slice(2));

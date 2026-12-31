/* Highlight command-line blocks: the command, its sub-commands, flags, strings and variables.
   Pygments leaves most of a shell line unstyled, so these blocks are tokenised here. The text
   is never changed, only wrapped, so the Copy button still copies exactly what was written. */
(() => {
  const SELECTOR = [
    '.language-sh', '.language-bash', '.language-shell', '.language-console',
    '.language-powershell', '.language-ps1', '.language-bat',
  ].map(s => `.md-typeset .highlight${s} code`).join(', ');
  // Tools whose next plain words are sub-commands (rf report render, uv pip install, npm install).
  const SUBCOMMAND_TOOLS = new Set(['rf', 'uv', 'pip', 'python', 'python3', 'npm', 'npx', 'appium', 'adb', 'git', 'rfbrowser', 'robot']);
  const SEPARATORS = new Set(['|', '||', '&&', ';', '&']);

  const esc = s => s.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  const wrap = (cls, text) => `<span class="${cls}">${esc(text)}</span>`;

  function line(text) {
    const parts = text.match(/\s+|#.*$|"(?:[^"\\]|\\.)*"?|'[^']*'?|\$\{[^}]*\}|\$env:\w+|\$\w+|%\w+%|\|\||&&|[|;&]|[^\s|;&"'$#]+|\$/g) || [];
    let out = '', expectCommand = true, tool = '', subs = 0;
    for (const part of parts) {
      if (/^\s+$/.test(part)) { out += part; continue; }
      if (part.startsWith('#')) { out += wrap('sh-c', part); continue; }
      if (part[0] === '"' || part[0] === "'") { out += wrap('sh-str', part); expectCommand = false; continue; }
      if (part[0] === '$' && part.length > 1 || /^%\w+%$/.test(part)) { out += wrap('sh-var', part); expectCommand = false; continue; }
      if (SEPARATORS.has(part)) { out += wrap('sh-op', part); expectCommand = true; tool = ''; subs = 0; continue; }
      if (part === '$') { out += wrap('sh-op', part); continue; }
      if (expectCommand) {
        out += /^[A-Za-z_][\w]*=/.test(part) ? wrap('sh-var', part) : wrap('sh-cmd', part);
        if (!/=/.test(part)) { tool = part.replace(/^.*[\\/]/, '').replace(/\.exe$/, ''); subs = 0; expectCommand = false; }
        continue;
      }
      if (/^--?[A-Za-z][\w-]*/.test(part)) {
        const eq = part.indexOf('=');
        out += eq > 0 ? wrap('sh-flag', part.slice(0, eq)) + esc(part.slice(eq)) : wrap('sh-flag', part);
        continue;
      }
      if (SUBCOMMAND_TOOLS.has(tool) && subs < 3 && /^[a-z][a-z0-9-]*$/.test(part)) { out += wrap('sh-sub', part); subs += 1; continue; }
      subs = 3;
      out += esc(part);
    }
    return out;
  }

  function setup(root) {
    (root && root.querySelectorAll ? root : document).querySelectorAll(SELECTOR).forEach(code => {
      if (code.dataset.shell) return;
      code.dataset.shell = 'true';
      const text = code.textContent;
      code.innerHTML = text.split('\n').map(line).join('\n');
    });
  }
  setup();
  if (typeof document$ !== 'undefined') document$.subscribe(() => setup());
  window.rfHighlightShellIn = setup;
  window.rfHighlightShell = text => text.split('\n').map(line).join('\n');
})();

/* Highlight Robot Framework snippets that have no section header (keyword signatures and
   examples). Pygments reads headerless Robot text as a comment, so these blocks are tokenised here
   with the classes the theme already styles. Text is only wrapped, never changed. */
(() => {
  const SETTINGS = new Set(['Library', 'Resource', 'Variables', 'Suite Setup', 'Suite Teardown', 'Test Setup', 'Test Teardown', 'Test Template', 'Test Tags', 'Force Tags', 'Default Tags', 'Documentation', 'Metadata', 'Timeout']);
  const KEYWORD_SETTINGS = new Set(['Suite Setup', 'Suite Teardown', 'Test Setup', 'Test Teardown', 'Test Template']);
  const esc = s => s.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  const wrap = (cls, text) => `<span class="${cls}">${esc(text)}</span>`;
  const VAR = /([$@&%]\{[^}]*\}(?:\[[^\]]*\])*)/;

  function value(cell) {
    return cell.split(VAR).map(p => (VAR.test(p) ? wrap('nv', p) : esc(p))).join('');
  }

  function line(text) {
    if (!text.trim()) return esc(text);
    if (text.trimStart().startsWith('#')) return wrap('c1', text);
    const parts = text.split(/(\s{2,}|\t)/);
    let out = '', keywordSeen = false, nextIsKeyword = false;
    parts.forEach((part, i) => {
      if (i % 2 === 1 || !part) { out += part; return; }
      if (part === '...') { out += wrap('p', part); keywordSeen = true; return; }
      if (!keywordSeen) {
        if (/^[$@&]\{[^}]*\}=?$/.test(part)) { out += wrap('nv', part); return; }
        keywordSeen = true;
        if (SETTINGS.has(part)) { out += wrap('k', part); nextIsKeyword = KEYWORD_SETTINGS.has(part); return; }
        out += wrap('nf', part);
        return;
      }
      if (nextIsKeyword) { out += wrap('nf', part); nextIsKeyword = false; return; }
      const named = part.match(/^([A-Za-z_]\w*)=([\s\S]*)$/);
      out += named ? wrap('na', named[1]) + '=' + value(named[2]) : value(part);
    });
    return out;
  }

  function setup(root) {
    (root && root.querySelectorAll ? root : document).querySelectorAll('.md-typeset .highlight.language-robotframework code').forEach(code => {
      if (code.dataset.robot) return;
      code.dataset.robot = 'true';
      const text = code.textContent;
      if (/^\*{3}/m.test(text)) return;
      code.innerHTML = text.split('\n').map(line).join('\n');
    });
  }
  setup();
  if (typeof document$ !== 'undefined') document$.subscribe(() => setup());
})();

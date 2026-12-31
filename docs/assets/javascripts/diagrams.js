/* Diagrams: draws every Mermaid block with the product colours and fonts.
   Pages call window.rfDiagrams.render(nodes). Blocks that sit in the page body are found here, before
   the theme's own Mermaid loader sees them, so every diagram looks the same everywhere. */
(() => {
  'use strict';

  const MERMAID = 'https://unpkg.com/mermaid@11/dist/mermaid.min.js';
  let ready;

  function load() {
    ready ||= new Promise((resolve, reject) => {
      if (window.mermaid) return resolve(window.mermaid);
      const script = document.createElement('script');
      script.src = MERMAID;
      script.onload = () => resolve(window.mermaid);
      script.onerror = () => reject(new Error('mermaid unavailable'));
      document.head.append(script);
    });
    return ready;
  }

  function render(nodes) {
    nodes = nodes.filter(node => node.isConnected && !node.hasAttribute('data-processed'));
    if (!nodes.length) return;
    for (const node of nodes) node.textContent = node.textContent;
    load()
      .then(mermaid => {
        const dark = document.body.getAttribute('data-md-color-scheme') === 'slate';
        const css = name => getComputedStyle(document.body).getPropertyValue(name).trim();
        // Mermaid only reads plain colours; the docs variables can be colour-mix() values.
        const plain = (value, fallback) => {
          const ctx = document.createElement('canvas').getContext('2d');
          ctx.fillStyle = '#000';
          ctx.fillStyle = value || fallback;
          return /^#[0-9a-f]{6}$/i.test(ctx.fillStyle) ? ctx.fillStyle : fallback;
        };
        const blue = plain(css('--docs-blue'), '#0070CE'), strong = plain(css('--docs-blue-strong'), '#00549A');
        const ink = dark ? '#E6EEF8' : '#0B1B33', paper = dark ? '#0F2038' : '#FFFFFF';
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: 'strict',
          theme: 'base',
          themeVariables: {
            fontFamily: css('--brand-font-ui') || "'Plus Jakarta Sans', system-ui, sans-serif",
            fontSize: '14px',
            primaryColor: dark ? '#14304F' : '#E8F2FC',
            primaryBorderColor: blue,
            primaryTextColor: ink,
            secondaryColor: dark ? '#1B3A5E' : '#D6E8FA',
            tertiaryColor: paper,
            lineColor: dark ? '#6FB0F0' : strong,
            edgeLabelBackground: paper,
            textColor: ink,
          },
          flowchart: { curve: 'basis', htmlLabels: true, padding: 10, nodeSpacing: 30, rankSpacing: 40, wrappingWidth: 100, useMaxWidth: false },
          themeCSS: `
            .node rect, .node polygon, .node path { rx: 12px; ry: 12px; stroke-width: 1.6px; filter: drop-shadow(0 3px 8px rgba(0, 84, 154, .16)); }
            .node.default:first-of-type rect, .node:first-of-type rect, .node:first-of-type path, .node:first-of-type polygon { fill: ${blue}; stroke: ${strong}; }
            .node:first-of-type .nodeLabel, .node:first-of-type .nodeLabel *, .node:first-of-type .label, .node:first-of-type span, .node:first-of-type p { color: #fff !important; fill: #fff; }
            .nodeLabel { font-weight: 600; }
            .edgePath path, .flowchart-link { stroke-width: 2px; }
            .edgeLabel { font-weight: 600; font-size: 13px; }
          `,
        });
        return mermaid.run({ nodes: nodes.filter(node => node.isConnected) });
      })
      .catch(error => {
        ready = null; // the diagram source stays readable as plain text
        console.warn('diagram', error);
      });
  }

  window.rfDiagrams = { render };

  function adopt() {
    render([...document.querySelectorAll('article pre.rf-mermaid')]);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', adopt);
  else adopt();
})();

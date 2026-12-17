import uniqueId from 'lodash/uniqueId';
import { h, ref, watch } from 'vue';
import SafeHTML from '../SafeHTML';
import { createMarkdown, hasFormula } from './markdown';

let createTexRenderer;

function sourceFormula(content) {
  return `<span dir="ltr">${markdown.utils.escapeHtml(content)}</span>`;
}

const markdown = createMarkdown((content, display, env) => {
  try {
    return env.renderTex ? env.renderTex(content, display) : sourceFormula(content);
  } catch {
    return sourceFormula(content);
  }
});

export default {
  name: 'SafeMarkdown',
  props: {
    text: { type: String, required: true },
  },
  setup(props) {
    const html = ref('');
    const scope = `${uniqueId('safe-markdown-')}-`;
    watch(
      () => props.text,
      async (text, previousText, onCleanup) => {
        const env = {};
        const tokens = markdown.parse(text, env);
        if (!hasFormula(tokens)) {
          html.value = markdown.renderer.render(tokens, markdown.options, env);
          return;
        }
        if (!createTexRenderer) {
          html.value = markdown.renderer.render(tokens, markdown.options, env);
          let stale = false;
          onCleanup(() => {
            stale = true;
          });
          const tex = await import('./tex').catch(error => {
            if (!stale) {
              throw error;
            }
          });
          if (stale) {
            return;
          }
          createTexRenderer = tex.createTexRenderer;
        }
        env.renderTex = createTexRenderer(scope);
        html.value = markdown.renderer.render(tokens, markdown.options, env);
      },
      { immediate: true },
    );
    return () => h(SafeHTML, { attrs: { dir: 'auto' }, props: { html: html.value } });
  },
};

import { computed, getCurrentInstance, h } from 'vue';
import DOMPurify from 'dompurify';
import kebabCase from 'lodash/kebabCase';
import once from 'lodash/once';
import kolibri from 'kolibri';
import './style.scss';
import SafeHtmlTable from './SafeHtmlTable.vue';
import SafeHtmlImage from './SafeHtmlImage.vue';
import SafeHtmlMath from './SafeHtmlMath.vue';

const DEFAULT_ALLOWED_URI_REGEXP = /^(?:(?:blob:https?|data):|[^a-z]|[a-z+.-]+(?:[^a-z+.\-:]|$))/i;
const FORBID_TAGS = ['style', 'link'];
const FORBID_ATTR = ['width', 'height'];
// Inline style properties SafeHTML retains. Hand-synced with the ricecooker /
// le_utils KPUB ingest allowlist (learningequality/ricecooker#685) — the
// frontend does not consume le_utils, so keep these in sync by hand.
const ALLOWED_STYLE_PROPS = [
  'text-align',
  'color',
  'background-color',
  'text-decoration',
  'text-decoration-line',
  'text-decoration-style',
  'text-decoration-color',
  'text-decoration-thickness',
];
const ADD_TAGS = ['object', 'semantics', 'none'];
// The HTML Standard's rendering section (§15.3) gives these a `display` other
// than `inline`. Browsers collapse whitespace beside them, except Firefox, which
// renders it after the inside list marker of `summary`.
const NON_INLINE_TAGS = new Set([
  'address',
  'article',
  'aside',
  'blockquote',
  'body',
  'caption',
  'center',
  'col',
  'colgroup',
  'dd',
  'details',
  'dialog',
  'dir',
  'div',
  'dl',
  'dt',
  'fieldset',
  'figcaption',
  'figure',
  'footer',
  'form',
  'h1',
  'h2',
  'h3',
  'h4',
  'h5',
  'h6',
  'header',
  'hgroup',
  'hr',
  'html',
  'legend',
  'li',
  'listing',
  'main',
  'menu',
  'nav',
  'ol',
  'optgroup',
  'option',
  'p',
  'plaintext',
  'pre',
  'search',
  'section',
  'source',
  'summary',
  'table',
  'tbody',
  'td',
  'tfoot',
  'th',
  'thead',
  'tr',
  'track',
  'ul',
  'xmp',
]);
// `display: none` in the HTML Standard's rendering section (§15.3.1).
const HIDDEN_TAGS = new Set([
  'area',
  'base',
  'basefont',
  'datalist',
  'head',
  'link',
  'meta',
  'noembed',
  'noframes',
  'param',
  'rp',
  'script',
  'style',
  'template',
  'title',
]);
const ADD_ATTR = ['data'];
const MATHML_NAMESPACE = 'http://www.w3.org/1998/Math/MathML';
const HTML_NAMESPACE = 'http://www.w3.org/1999/xhtml';
const PROBE_WIDTH = 77;
const PROBE_HEIGHT = 23;
const HTMLComponents = {
  img: SafeHtmlImage,
  table: SafeHtmlTable,
};

// The MIME type an <object> uses to render its data resource: a data: URI
// carries its own media type, otherwise the type attribute applies. Using the
// data: URI's own type stops a spoofed type attribute from smuggling one MIME
// type past the filter while the browser renders another.
function objectDataMimetype(node) {
  const data = node.getAttribute('data') || '';
  const dataUriMatch = data.match(/^data:([^;,]+)/i);
  return dataUriMatch ? dataUriMatch[1].toLowerCase() : node.getAttribute('type');
}

function buildAllowedUriRegexp(allowedOrigins) {
  if (!allowedOrigins || allowedOrigins.length === 0) {
    return DEFAULT_ALLOWED_URI_REGEXP;
  }
  const escaped = allowedOrigins.map(o => o.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  // Allow the specified origins (with trailing slash/path) in addition to the defaults
  const origins = escaped.join('|');
  return new RegExp(
    `^(?:(?:${origins})/|(?:blob:https?|data):|[^a-z]|[a-z+.-]+(?:[^a-z+.\\-:]|$))`,
    'i',
  );
}

// Kebab-case names of the props declared by each tag's component.
function propsByTag(components) {
  return Object.fromEntries(
    Object.entries(components).map(([tagName, component]) => [
      tagName,
      new Set(Object.keys(component.props || {}).map(prop => kebabCase(prop))),
    ]),
  );
}

// Filter each style= down to the allowlisted properties, re-parsing the value
// through the CSSOM so the browser validates/normalises it and rejects malformed
// input.
function filterStyle(node, data) {
  if (data.attrName !== 'style') {
    return;
  }
  const probe = document.createElement('span');
  probe.style.cssText = data.attrValue;
  // Keep links underlined, so colour is not the only thing that marks them.
  const decorationLine =
    probe.style.getPropertyValue('text-decoration-line') ||
    probe.style.getPropertyValue('text-decoration');
  if (node.nodeName === 'A' && /\bnone\b/.test(decorationLine)) {
    probe.style.removeProperty('text-decoration');
    probe.style.removeProperty('text-decoration-line');
  }
  const kept = ALLOWED_STYLE_PROPS.map(prop => {
    const value = probe.style.getPropertyValue(prop);
    return value ? `${prop}: ${value}` : null;
  })
    .filter(Boolean)
    .join('; ');
  if (kept) {
    data.attrValue = kept;
  } else {
    data.keepAttr = false;
  }
}

// Whether the browser lays out MathML: an <mspace> of known size measures as
// that size. Chromium < 109 parses MathML but lays it out as inline text,
// giving it a zero box.
function probeNativeMathML() {
  const math = document.createElementNS(MATHML_NAMESPACE, 'math');
  const mspace = document.createElementNS(MATHML_NAMESPACE, 'mspace');
  mspace.setAttribute('width', `${PROBE_WIDTH}px`);
  mspace.setAttribute('height', `${PROBE_HEIGHT}px`);
  math.appendChild(mspace);
  document.body.appendChild(math);
  const { width, height } = mspace.getBoundingClientRect();
  document.body.removeChild(math);
  return Math.abs(width - PROBE_WIDTH) <= 1 && Math.abs(height - PROBE_HEIGHT) <= 1;
}

function isWhitespaceText(node) {
  return node.nodeType === Node.TEXT_NODE && /^[ \t\n\f\r]*$/.test(node.textContent);
}

function isInline(node) {
  return (
    node.nodeType === Node.TEXT_NODE ||
    (node.nodeType === Node.ELEMENT_NODE &&
      !NON_INLINE_TAGS.has(node.localName) &&
      !HIDDEN_TAGS.has(node.localName))
  );
}

function isGap(node) {
  return (
    isWhitespaceText(node) ||
    (node.nodeType === Node.ELEMENT_NODE && HIDDEN_TAGS.has(node.localName))
  );
}

// HTML only: MathJax's SerializedMmlVisitor indents MathML children.
function keptWhitespaceRuns(parent, childNodes) {
  const kept = new Set();
  if (parent.namespaceURI === MATHML_NAMESPACE) {
    return kept;
  }
  const parentIsInline = parent.namespaceURI === HTML_NAMESPACE && isInline(parent);
  let start = 0;
  while (start < childNodes.length) {
    if (!isGap(childNodes[start])) {
      start++;
      continue;
    }
    let end = start;
    while (end < childNodes.length && isGap(childNodes[end])) {
      end++;
    }
    const before = start > 0 ? isInline(childNodes[start - 1]) : parentIsInline;
    const after = end < childNodes.length ? isInline(childNodes[end]) : parentIsInline;
    if (before && after) {
      for (let i = start; i < end; i++) {
        kept.add(i);
      }
    }
    start = end;
  }
  return kept;
}

// Factory function to create SafeHTML with custom component support
export function createSafeHTML(customComponents = {}, { allowedOrigins } = {}) {
  const validProps = Object.keys(customComponents).reduce((acc, tagName) => {
    for (const prop of Object.keys(customComponents[tagName].props || {})) {
      acc[kebabCase(prop)] = true;
    }
    return acc;
  }, {});
  const tagProps = propsByTag({ ...HTMLComponents, ...customComponents });

  // addHook is global to the instance it is called on, so registering these
  // hooks on the shared default export would apply them to every other caller.
  const purifier = DOMPurify();
  purifier.addHook('uponSanitizeAttribute', filterStyle);
  // A forbidden attribute survives only as a prop of the component rendering its
  // tag, or on MathML, where mspace and mpadded set spacing with it. Enforced here
  // rather than via FORBID_ATTR, which DOMPurify applies before any hook could
  // exempt it.
  purifier.addHook('uponSanitizeAttribute', (node, data) => {
    if (
      FORBID_ATTR.includes(data.attrName) &&
      node.namespaceURI !== MATHML_NAMESPACE &&
      !tagProps[node.tagName.toLowerCase()]?.has(data.attrName)
    ) {
      data.keepAttr = false;
    }
  });
  const ALLOWED_URI_REGEXP = buildAllowedUriRegexp(allowedOrigins);

  // MIME types a registered viewer handles via its object[type="..."] selectors.
  // Built lazily on first use so viewer registration has completed, then cached.
  // This is the same allowlist that drives object rendering, so the data-attribute
  // filter and the rendering decision never diverge.
  let renderableObjectMimetypes = null;
  function isRenderableObjectMimetype(mimetype) {
    if (!mimetype) {
      return false;
    }
    if (renderableObjectMimetypes === null) {
      renderableObjectMimetypes = new Set(kolibri.objectViewerMimetypes());
    }
    return renderableObjectMimetypes.has(mimetype);
  }

  // Probed on first use, as it forces a layout.
  const rendersNativeMathML = once(probeNativeMathML);

  // DOMPurify's MathML allowlist lacks `alttext`, the authored spoken form of
  // the expression.
  purifier.addHook('uponSanitizeAttribute', (node, data) => {
    if (data.attrName === 'alttext' && node.nodeName.toLowerCase() === 'math') {
      data.forceKeepAttr = true;
    }
  });
  // MathJax renders over these, visually hiding the native copy, where a focus
  // stop would be invisible. SafeHtmlMath moves a tabindex on <math> itself.
  purifier.addHook('uponSanitizeAttribute', (node, data) => {
    if (
      data.attrName === 'tabindex' &&
      node.namespaceURI === MATHML_NAMESPACE &&
      node.nodeName.toLowerCase() !== 'math' &&
      !rendersNativeMathML()
    ) {
      data.keepAttr = false;
    }
  });

  return {
    name: 'SafeHTML',
    props: {
      html: {
        required: true,
      },
    },
    setup(props, { emit, listeners }) {
      // Vue 2 exposes text vnode creation only as the internal `_v` render helper;
      // switch to the exported `createTextVNode` on the Vue 3 upgrade.
      const { _v } = getCurrentInstance().proxy;

      // Only a change to `html` re-renders this component, so a handler captured
      // into a child vnode goes stale the next time the parent re-renders. Re-emit
      // instead — emit resolves the current handler at call time.
      const forwardedListeners = Object.fromEntries(
        Object.keys(listeners).map(event => {
          // Keys carry v-on modifier prefixes (`&`, `~`, `!`) that $emit does not
          // match; the modifiers are the parent's to apply.
          const name = event.replace(/^[&~!]+/, '');
          return [name, (...args) => emit(name, ...args)];
        }),
      );

      // Sanitising is the expensive step, so it is memoised on `html`.
      const docFragment = computed(() =>
        purifier.sanitize(props.html, {
          ADD_ATTR,
          ADD_TAGS,
          FORBID_TAGS,
          ALLOWED_URI_REGEXP,
          KEEP_CONTENT: false,
          CUSTOM_ELEMENT_HANDLING: {
            tagNameCheck: tagName => Boolean(customComponents[tagName.toLowerCase()]),
            attributeNameCheck: attrName => Boolean(validProps[attrName]),
            allowCustomizedBuiltInElements: true,
          },
          RETURN_DOM_FRAGMENT: true,
        }),
      );

      // `key` is the node's index among its siblings, counted before the
      // whitespace-only nodes are dropped, so patch pairs each vnode with the
      // node that held its position.
      function mapNode(node, key, keepsText) {
        if (node.nodeType === Node.ELEMENT_NODE) {
          const tagName = node.tagName.toLowerCase();

          // Only allow <object data> when a registered viewer handles its
          // effective MIME type. Blocks data:text/html (and other active-content)
          // payloads from being embedded and executed in the object's context.
          if (tagName === 'object' && !isRenderableObjectMimetype(objectDataMimetype(node))) {
            node.removeAttribute('data');
          }

          // Extract attributes and convert to props
          const attrs = {};
          const nodeProps = {
            node,
          };

          for (const attr of node.attributes) {
            attrs[attr.name] = attr.value;
            const propName = attr.name.replace(/-[a-z]/g, g => g[1].toUpperCase());
            nodeProps[propName] = attr.value;
          }

          // Check if this is a custom element
          const component =
            customComponents[tagName] ||
            HTMLComponents[tagName] ||
            (tagName === 'math' && !rendersNativeMathML() ? SafeHtmlMath : null) ||
            (kolibri.canHandleElement(node) ? 'ContentViewer' : null);

          if (component) {
            // Components opt into safe-html themselves; setting it here would
            // overwrite the class they render on their own root.
            const childProps = { ...nodeProps };
            // ContentViewer expects the DOM element as `element`, not `node`
            if (component === 'ContentViewer') {
              delete childProps.node;
              childProps.element = node;
              childProps.embedded = true;
            }
            const childVNode = h(
              component,
              {
                key,
                props: childProps,
                attrs,
                on: forwardedListeners,
              },
              mapChildren(node),
            );
            // Wrap embedded ContentViewers in a layout container
            if (component === 'ContentViewer') {
              return h('div', { key, class: 'embedded-content-viewer' }, [childVNode]);
            }
            return childVNode;
          }

          attrs.class = attrs.class ? `${attrs.class} safe-html` : 'safe-html';
          return h(tagName, { key, attrs }, mapChildren(node));
        }

        if (node.nodeType === Node.TEXT_NODE && keepsText(node, key)) {
          return _v(node.textContent);
        }
        return null;
      }

      function mapChildren(parent) {
        const childNodes = Array.from(parent.childNodes);
        let keepsText;
        if (customComponents[parent.tagName?.toLowerCase()]) {
          keepsText = node => node.textContent.trim() !== '';
        } else if (parent.namespaceURI === HTML_NAMESPACE && parent.closest('pre')) {
          keepsText = () => true;
        } else {
          const kept = keptWhitespaceRuns(parent, childNodes);
          keepsText = (node, index) => !isWhitespaceText(node) || kept.has(index);
        }
        return childNodes.map((node, index) => mapNode(node, index, keepsText)).filter(Boolean);
      }

      // A render function returns one root, so consumers get this wrapper in
      // place of the element they used to wrap SafeHTML in themselves.
      return () => h('div', mapChildren(docFragment.value));
    },
  };
}

export default createSafeHTML();

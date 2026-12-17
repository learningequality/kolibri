import { CoreWidgetRegistry, traverse } from '@khanacademy/perseus-core';
import { pureMarkdownRules } from '@khanacademy/pure-markdown';

const LEFT_TO_RIGHT_MARK = '\u200E';
const INLINE_STATE = { inline: true };
const SAME_PARAGRAPH_GAP = /^[^\S\n]*\n?[^\S\n]*$/;

function isInlineBlock(widget) {
  if (!widget) {
    return false;
  }
  const alignment =
    !widget.alignment || widget.alignment === 'default'
      ? CoreWidgetRegistry.getDefaultAlignment(widget.type)
      : widget.alignment;
  return alignment === 'inline-block';
}

function matchAtom(source, widgets) {
  const math = pureMarkdownRules.math.match(source, INLINE_STATE);
  if (math) {
    return math[0];
  }
  const widget = pureMarkdownRules.widget.match(source, INLINE_STATE);
  return widget && isInlineBlock(widgets[widget[1]]) ? widget[0] : null;
}

function atomSpans(content, widgets) {
  const spans = [];
  let index = 0;
  while (index < content.length) {
    const source = content.slice(index);
    const atom = matchAtom(source, widgets);
    if (atom) {
      spans.push([index, index + atom.length]);
      index += atom.length;
    } else {
      index += pureMarkdownRules.escape.match(source, INLINE_STATE)?.[0].length ?? 1;
    }
  }
  return spans;
}

function markRuns(content, widgets) {
  if (typeof content !== 'string') {
    return content;
  }
  const runs = [];
  for (const [start, end] of atomSpans(content, widgets)) {
    const previous = runs[runs.length - 1];
    if (previous && SAME_PARAGRAPH_GAP.test(content.slice(previous.end, start))) {
      previous.end = end;
      previous.atomCount += 1;
    } else {
      runs.push({ start, end, atomCount: 1 });
    }
  }
  return runs
    .filter(run => run.atomCount > 1)
    .reduceRight(
      (marked, { start, end }) =>
        marked.slice(0, start) +
        LEFT_TO_RIGHT_MARK +
        marked.slice(start, end) +
        LEFT_TO_RIGHT_MARK +
        marked.slice(end),
      content,
    );
}

function markRenderer(renderer) {
  if (!renderer || typeof renderer !== 'object') {
    return renderer;
  }
  return traverse(renderer, null, markChildRenderers, options => ({
    ...options,
    content: markRuns(options.content, options.widgets),
  }));
}

function markGradedGroupHint(group) {
  return { ...group, hint: group.hint && markRenderer(group.hint) };
}

function markChildRenderers(widget) {
  if (!widget.options) {
    return undefined;
  }
  switch (widget.type) {
    case 'explanation': {
      const { explanation, widgets } = widget.options;
      const marked = markRenderer({ content: explanation, widgets });
      return {
        ...widget,
        options: { ...widget.options, explanation: marked.content, widgets: marked.widgets },
      };
    }
    case 'graded-group':
      return { ...widget, options: markGradedGroupHint(widget.options) };
    case 'graded-group-set':
      return {
        ...widget,
        options: {
          ...widget.options,
          gradedGroups: Array.isArray(widget.options.gradedGroups)
            ? widget.options.gradedGroups.map(group =>
                group && typeof group === 'object'
                  ? markGradedGroupHint(markRenderer(group))
                  : group,
              )
            : widget.options.gradedGroups,
        },
      };
    default:
      return undefined;
  }
}

export default function markLeftToRightRuns(item) {
  return {
    ...item,
    question: markRenderer(item.question),
    hints: item.hints.map(markRenderer),
  };
}

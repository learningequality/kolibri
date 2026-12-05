import markLeftToRightRuns from '../leftToRightRuns';

const LEFT_TO_RIGHT_MARK = '\u200E';
const INPUT_NUMBER = 'input-number 1';
const NUMBER_FIELD = `[[☃ ${INPUT_NUMBER}]]`;
const numberWidgets = { [INPUT_NUMBER]: { type: 'input-number', alignment: 'default' } };
const SHORT_RUN = `$7 +$ ${NUMBER_FIELD}`;

function itemWith(question, hints = []) {
  return { question: { images: {}, ...question }, hints, answerArea: {} };
}

function markedContent(content, widgets = numberWidgets) {
  return markLeftToRightRuns(itemWith({ content, widgets })).question.content;
}

describe('markLeftToRightRuns', () => {
  it("brackets Make 10's run of TeX and an input field with left-to-right marks", () => {
    const run = `$\\green{7} + $ ${NUMBER_FIELD}  $=\\blue{10}$`;
    expect(markedContent(`${run}\n`)).toBe(`${LEFT_TO_RIGHT_MARK}${run}${LEFT_TO_RIGHT_MARK}\n`);
  });

  it('marks atoms on consecutive lines of one paragraph', () => {
    const run = `$7 +$\n${NUMBER_FIELD}`;
    expect(markedContent(run)).toBe(`${LEFT_TO_RIGHT_MARK}${run}${LEFT_TO_RIGHT_MARK}`);
  });

  it('marks only the atoms of a run, not the text around it', () => {
    expect(markedContent(`أكمل: ${SHORT_RUN} لتحصل على 10`)).toBe(
      `أكمل: ${LEFT_TO_RIGHT_MARK}${SHORT_RUN}${LEFT_TO_RIGHT_MARK} لتحصل على 10`,
    );
  });

  it.each([
    ['a lone TeX atom', 'أكمل $7 + 3$', numberWidgets],
    ['a lone input field', `أكمل ${NUMBER_FIELD}`, numberWidgets],
    ['atoms split by Arabic text', `$7 +$ يساوي ${NUMBER_FIELD}`, numberWidgets],
    ['atoms split by a blank line', `$7 +$\n\n${NUMBER_FIELD}`, numberWidgets],
    [
      'block widgets on consecutive lines',
      '[[☃ image 1]]\n[[☃ radio 1]]',
      { 'image 1': { type: 'image' }, 'radio 1': { type: 'radio', alignment: 'default' } },
    ],
    [
      'TeX beside an inline definition',
      '$x$ [[☃ definition 1]]',
      { 'definition 1': { type: 'definition', alignment: 'default' } },
    ],
  ])('leaves %s unchanged', (_, content, widgets) => {
    expect(markedContent(content, widgets)).toBe(content);
  });

  it('marks a block widget whose authored alignment is inline-block', () => {
    const run = '$x$ [[☃ image 1]]';
    const widgets = { 'image 1': { type: 'image', alignment: 'inline-block' } };
    expect(markedContent(run, widgets)).toBe(`${LEFT_TO_RIGHT_MARK}${run}${LEFT_TO_RIGHT_MARK}`);
  });

  it('reads a dollar sign inside TeX braces as part of the TeX', () => {
    const run = `$\\text{a$b}$ ${NUMBER_FIELD}`;
    expect(markedContent(run)).toBe(`${LEFT_TO_RIGHT_MARK}${run}${LEFT_TO_RIGHT_MARK}`);
  });

  it('reads an escaped dollar sign as text', () => {
    const run = `${NUMBER_FIELD} $x$`;
    expect(markedContent(`\\$5 ${run}`)).toBe(
      `\\$5 ${LEFT_TO_RIGHT_MARK}${run}${LEFT_TO_RIGHT_MARK}`,
    );
  });

  it('marks hint content', () => {
    const item = itemWith({ content: '', widgets: {} }, [
      { content: SHORT_RUN, widgets: numberWidgets },
    ]);
    expect(markLeftToRightRuns(item).hints[0].content).toBe(
      `${LEFT_TO_RIGHT_MARK}${SHORT_RUN}${LEFT_TO_RIGHT_MARK}`,
    );
  });

  it('leaves a hint without content unchanged', () => {
    const hint = { widgets: {}, images: {} };
    const item = itemWith({ content: SHORT_RUN, widgets: numberWidgets }, [hint]);
    expect(markLeftToRightRuns(item).hints[0].content).toBeUndefined();
  });

  it("marks a graded group's hint with the hint's own widgets", () => {
    const gradedGroup = {
      type: 'graded-group',
      options: {
        title: 'a',
        content: '',
        widgets: {},
        images: {},
        hint: { content: SHORT_RUN, widgets: numberWidgets, images: {} },
      },
    };
    const item = itemWith({
      content: '[[☃ graded-group 1]]',
      widgets: { 'graded-group 1': gradedGroup },
    });
    const marked = markLeftToRightRuns(item).question.widgets['graded-group 1'];
    expect(marked.options.hint.content).toBe(
      `${LEFT_TO_RIGHT_MARK}${SHORT_RUN}${LEFT_TO_RIGHT_MARK}`,
    );
  });

  it('marks each group of a graded group set and its hint', () => {
    const group = {
      title: 'a',
      content: SHORT_RUN,
      widgets: numberWidgets,
      images: {},
      hint: { content: SHORT_RUN, widgets: numberWidgets, images: {} },
    };
    const gradedGroupSet = { type: 'graded-group-set', options: { gradedGroups: [group] } };
    const item = itemWith({
      content: '[[☃ graded-group-set 1]]',
      widgets: { 'graded-group-set 1': gradedGroupSet },
    });
    const [marked] =
      markLeftToRightRuns(item).question.widgets['graded-group-set 1'].options.gradedGroups;
    expect([marked.content, marked.hint.content]).toEqual([
      `${LEFT_TO_RIGHT_MARK}${SHORT_RUN}${LEFT_TO_RIGHT_MARK}`,
      `${LEFT_TO_RIGHT_MARK}${SHORT_RUN}${LEFT_TO_RIGHT_MARK}`,
    ]);
  });

  it.each([
    ['without graded groups', {}],
    ['with a null graded group', { gradedGroups: [null] }],
  ])('keeps the groups of a graded group set %s', (_, options) => {
    const item = itemWith({
      content: '[[☃ graded-group-set 1]]',
      widgets: { 'graded-group-set 1': { type: 'graded-group-set', options } },
    });
    const marked = markLeftToRightRuns(item).question.widgets['graded-group-set 1'];
    expect(marked.options.gradedGroups).toEqual(options.gradedGroups);
  });

  it("marks a group widget's content with the group's own widgets", () => {
    const group = {
      type: 'group',
      options: { content: SHORT_RUN, widgets: numberWidgets, images: {} },
    };
    const item = itemWith({ content: '[[☃ group 1]]', widgets: { 'group 1': group } });
    const marked = markLeftToRightRuns(item).question.widgets['group 1'];
    expect(marked.options.content).toBe(`${LEFT_TO_RIGHT_MARK}${SHORT_RUN}${LEFT_TO_RIGHT_MARK}`);
  });

  it("marks an explanation widget's text with the explanation's own widgets", () => {
    const explanation = {
      type: 'explanation',
      options: {
        showPrompt: 'Show',
        hidePrompt: 'Hide',
        explanation: SHORT_RUN,
        widgets: numberWidgets,
      },
    };
    const item = itemWith({
      content: '[[☃ explanation 1]]',
      widgets: { 'explanation 1': explanation },
    });
    const marked = markLeftToRightRuns(item).question.widgets['explanation 1'];
    expect(marked.options.explanation).toBe(
      `${LEFT_TO_RIGHT_MARK}${SHORT_RUN}${LEFT_TO_RIGHT_MARK}`,
    );
  });

  it('leaves orderer options unchanged', () => {
    const orderer = {
      type: 'orderer',
      options: {
        options: [{ content: '$1$ $2$' }],
        correctOptions: [{ content: '$1$ $2$' }],
        otherOptions: [],
      },
    };
    const item = itemWith({ content: '[[☃ orderer 1]]', widgets: { 'orderer 1': orderer } });
    expect(markLeftToRightRuns(item).question.widgets['orderer 1']).toEqual(orderer);
  });

  it('leaves the given item unchanged', () => {
    const item = itemWith({ content: SHORT_RUN, widgets: numberWidgets });
    markLeftToRightRuns(item);
    expect(item.question.content).toBe(SHORT_RUN);
  });
});

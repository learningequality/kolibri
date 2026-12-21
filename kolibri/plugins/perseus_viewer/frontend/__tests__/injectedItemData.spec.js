import { fireEvent, render, screen, waitFor, within } from '@testing-library/vue';
// eslint-disable-next-line import-x/named
import useContentViewer, { useContentViewerMock } from 'kolibri/composables/useContentViewer';
import { init } from '@khanacademy/perseus';
import { getContentLangDir } from 'kolibri/utils/i18n';
import numericKeypadStrings from 'kolibri-common/strings/numericKeypadStrings';
import perseusFixtures from '../../../qti_viewer/frontend/components/__fixtures__/perseus';
import sandboxFixtures from '../../../../../integration_testing/viewer_sandbox/frontend/__fixtures__/perseus';
import perseusTranslator from '../translator';
import PerseusRendererIndex from '../views/PerseusRendererIndex';

jest.mock('kolibri/composables/useContentViewer');

// PerseusRendererIndex imports Tex.js, which calls urls.static() at module load;
// that needs plugin URL data, absent in tests without a rendered Django template.
jest.mock('kolibri-plugin-data', () => ({
  __esModule: true,
  default: {
    urls: {
      __staticUrl: '/static/',
      __zipContentUrl: '/zipcontent/',
      __zipContentOrigin: 'http://localhost',
      __zipContentPort: '8000',
      prefix: '/',
      urls: {},
    },
  },
}));

// Perseus reads its widget registry when it migrates or renders an item, and
// only init() populates it (mirrors stateSerialization.spec.js:8).
init();

const OUTSIDE_BUTTON = 'Outside';
const LOCALPATH_TOKEN = '${☣ LOCALPATH}';
const LEFT_TO_RIGHT_MARK = '\u200E';

function widgetItem(widgets, hints = []) {
  return {
    question: {
      content: Object.keys(widgets)
        .map(id => `[[☃ ${id}]]`)
        .join(' '),
      images: {},
      widgets,
    },
    answerArea: {
      calculator: false,
      chi2Table: false,
      periodicTable: false,
      tTable: false,
      zTable: false,
    },
    itemDataVersion: { major: 0, minor: 1 },
    hints,
  };
}

// A radio widget renders as plain HTML choices; input-number and friends pull in
// Perseus's keypad/MathInput subtree, which does not mount cleanly under jsdom.
function perseusItem(imageRef) {
  const item = widgetItem({
    'radio 1': {
      type: 'radio',
      graded: true,
      options: {
        choices: [
          { content: 'First choice', correct: true },
          { content: 'Second choice', correct: false },
        ],
        randomize: false,
        multipleSelect: false,
        countChoices: false,
        displayCount: null,
        hasNoneOfTheAbove: false,
        deselectEnabled: false,
      },
      version: { major: 1, minor: 0 },
    },
  });
  item.question.content = `![an image](${imageRef})\n\n${item.question.content}`;
  return item;
}

function embellishedItemData({
  imageRef = `${LOCALPATH_TOKEN}/perseus/images/a.png`,
  packageFiles,
  sourceId,
}) {
  return { perseusItemString: JSON.stringify(perseusItem(imageRef)), packageFiles, sourceId };
}

function numericInput(value) {
  return {
    type: 'numeric-input',
    graded: true,
    version: { major: 0, minor: 0 },
    options: {
      static: false,
      coefficient: false,
      size: 'normal',
      rightAlign: false,
      labelText: '',
      answers: [
        {
          value,
          status: 'correct',
          message: '',
          simplify: 'required',
          strict: false,
          maxError: null,
        },
      ],
    },
  };
}

function expression(value) {
  return {
    type: 'expression',
    graded: true,
    version: { major: 2, minor: 0 },
    options: {
      answerForms: [{ value, form: false, simplify: false, considered: 'correct', key: '0' }],
      times: false,
      buttonSets: ['basic'],
      functions: [],
    },
  };
}

const OUTSIDE_ID = 'numeric-input 1';
const NESTED_ID = 'numeric-input 2';
const EXPLANATION_PROMPT = 'Show explanation';
const GRADED_GROUP_HINT_PROMPT = perseusTranslator.explain$();

function nestedFieldItem(type, options) {
  const nestedRenderer = widgetItem({ [NESTED_ID]: numericInput(7) }).question;
  return widgetItem({
    [OUTSIDE_ID]: numericInput(1),
    [`${type} 1`]: {
      type,
      graded: true,
      options: options(nestedRenderer),
      version: { major: 0, minor: 0 },
    },
  });
}

const NESTED_FIELD_ITEMS = {
  group: { item: nestedFieldItem('group', renderer => renderer) },
  explanation: {
    item: nestedFieldItem('explanation', ({ content, widgets }) => ({
      showPrompt: EXPLANATION_PROMPT,
      hidePrompt: 'Hide explanation',
      explanation: content,
      widgets,
      static: false,
    })),
    reveal: EXPLANATION_PROMPT,
  },
  'graded-group hint': {
    item: nestedFieldItem('graded-group', hint => ({
      title: 'Part',
      content: 'Part content',
      images: {},
      widgets: {},
      hint,
    })),
    reveal: GRADED_GROUP_HINT_PROMPT,
  },
};

async function typeKey(field, key, code = `Digit${key}`) {
  await fireEvent.keyDown(field, { key, code });
  await fireEvent.keyUp(field, { key, code });
}

async function mountNestedFieldItem(name) {
  const { item, reveal } = NESTED_FIELD_ITEMS[name];
  const rendered = await mountRenderer({
    perseusItemString: JSON.stringify(item),
    packageFiles: {},
    sourceId: name,
  });
  await waitFor(() => expect(rendered.api().checkAnswer()).not.toBeNull(), { timeout: 5000 });
  if (reveal) {
    await fireEvent.click(await screen.findByRole('button', { name: reveal }));
  }
  const [outside, nested] = await waitFor(() => {
    const fields = rendered.container.querySelectorAll('.keypad-input');
    expect(fields).toHaveLength(2);
    return fields;
  });
  return { outside, nested, userInput: () => rendered.api().checkAnswer().answerState.userInput };
}

async function mountRenderer(
  itemData,
  {
    showCorrectAnswer = false,
    answerState,
    interactive = true,
    onInteraction,
    showAnswerOnStart = false,
    lang = null,
    contentDirection = getContentLangDir(lang),
  } = {},
) {
  let instance = null;
  let registeredApi = null;
  const viewerProps = useContentViewerMock({
    itemData,
    interactive,
    showCorrectAnswer,
    answerState,
    lang,
    contentDirection,
    contentIsRtl: contentDirection === 'rtl',
  });
  useContentViewer.mockImplementation(() => ({
    ...viewerProps,
    registerAssessmentApi: api => {
      registeredApi = api;
    },
  }));
  // Supplied by the plugin's content module, which mounting directly bypasses.
  PerseusRendererIndex.contentModule = { loadDirectionalCSS: () => Promise.resolve() };
  const Harness = {
    components: { PerseusRendererIndex },
    mounted() {
      instance = this.$refs.renderer;
    },
    methods: {
      onStartTracking() {
        if (showAnswerOnStart) viewerProps.showCorrectAnswer.value = true;
      },
      onInteraction() {
        onInteraction?.(registeredApi.checkAnswer());
      },
    },
    template: `<div><button>${OUTSIDE_BUTTON}</button><PerseusRendererIndex ref="renderer" @interaction="onInteraction" @startTracking="onStartTracking" /></div>`,
  };
  const utils = render(Harness);
  utils.getByRole('button', { name: OUTSIDE_BUTTON }).focus();
  await global.flushPromises();
  await global.flushPromises();
  return {
    instance: () => instance,
    api: () => registeredApi,
    setShowAnswer: value => {
      viewerProps.showCorrectAnswer.value = value;
    },
    setAnswerState: value => {
      viewerProps.answerState.value = value;
    },
    ...utils,
  };
}

describe('PerseusRendererIndex embellished itemData', () => {
  it('substitutes injected image URLs into the item, dropping LOCALPATH tokens', async () => {
    const itemData = embellishedItemData({
      packageFiles: { 'perseus/images/a.png': 'blob:injected-a' },
      sourceId: 'qti-perseus:perseus/q.json',
    });
    const { instance } = await mountRenderer(itemData);

    const content = instance().item.question.content;
    expect(content).toContain('blob:injected-a');
    expect(content).not.toContain(LOCALPATH_TOKEN);
  });

  it('matches package files forgivingly by basename', async () => {
    const itemData = embellishedItemData({
      packageFiles: { 'a.png': 'blob:by-basename' },
      sourceId: 'qti-perseus:perseus/basename.json',
    });
    const { instance } = await mountRenderer(itemData);

    expect(instance().item.question.content).toContain('blob:by-basename');
  });

  it("checks an injected item's answer without leaking resolved URLs", async () => {
    const itemData = embellishedItemData({
      packageFiles: { 'perseus/images/a.png': 'blob:injected-a' },
      sourceId: 'qti-perseus:perseus/answer.json',
    });
    const { api } = await mountRenderer(itemData);

    const result = api().checkAnswer();
    expect(result).not.toBeNull();
    expect(JSON.stringify(result.answerState)).not.toContain('blob:');
  });

  it('does not render or start tracking once unmounted before its stylesheet loads', async () => {
    let loadStylesheet;
    PerseusRendererIndex.contentModule = {
      loadDirectionalCSS: () => new Promise(resolve => (loadStylesheet = resolve)),
    };
    useContentViewer.mockImplementation(() => ({
      ...useContentViewerMock({ itemData: embellishedItemData({ sourceId: 'teardown' }) }),
      registerAssessmentApi: () => {},
    }));
    const onStartTracking = jest.fn();
    const { unmount } = render(PerseusRendererIndex, {
      listeners: { startTracking: onStartTracking },
    });
    unmount();
    const rejections = [];
    const onRejection = reason => rejections.push(reason);
    process.on('unhandledRejection', onRejection);
    try {
      loadStylesheet();
      await global.flushPromises();
      await new Promise(resolve => setTimeout(resolve, 0));
    } finally {
      process.off('unhandledRejection', onRejection);
    }
    expect(rejections).toEqual([]);
    expect(onStartTracking).not.toHaveBeenCalled();
  });
});

function renderedHintBodies(container) {
  return [...container.querySelectorAll('.perseus-hint-renderer > .perseus-renderer')].filter(
    body => body.querySelector('[data-perseus-paragraph-index] > *'),
  );
}

function embellishedFromFixture(fixture) {
  const packageFiles = Object.fromEntries(
    Object.entries(fixture.files).filter(([path]) => path !== fixture.perseusPath),
  );
  return {
    perseusItemString: fixture.files[fixture.perseusPath],
    packageFiles,
    sourceId: `qti-perseus:${fixture.perseusPath}`,
  };
}

const GRAPH_ID = 'interactive-graph 1';
const SAVED_COORDS = [
  [-4, 4.5],
  [5, 5],
];
const OTHER_COORDS = [
  [1, 1],
  [2, 3],
];
const CORRECT_COORDS = [
  [0, 0],
  [3, 5],
];
const START_COORDS = [
  [-5, 5],
  [5, 5],
];

function graphWidget(startCoords) {
  return {
    type: 'interactive-graph',
    graded: true,
    static: false,
    alignment: 'default',
    options: {
      step: [1, 1],
      backgroundImage: { url: null },
      markings: 'graph',
      labels: ['x', 'y'],
      showProtractor: false,
      showTooltips: false,
      range: [
        [-10, 10],
        [-10, 10],
      ],
      gridStep: [1, 1],
      snapStep: [0.5, 0.5],
      graph: { type: 'linear', startCoords },
      correct: { type: 'linear', coords: CORRECT_COORDS },
    },
    version: { major: 0, minor: 0 },
  };
}

function graphItem({ startCoords, hints } = {}) {
  return widgetItem({ [GRAPH_ID]: graphWidget(startCoords) }, hints);
}

function linearAnswer(coords) {
  return { userInput: { [GRAPH_ID]: { type: 'linear', coords } }, hintsVisible: 0 };
}

function pointHandle([x, y], num) {
  return screen.getByRole('button', {
    name: perseusTranslator.srPointAtCoordinates$({ num, x: String(x), y: String(y) }),
    hidden: true,
  });
}

function barHeights(container) {
  return [...container.querySelectorAll('path')]
    .map(path => path.getAttribute('d'))
    .filter(d => d.match(/L/g)?.length === 4)
    .map(d => {
      const ys = d.match(/[\d.]+,([\d.]+)/g).map(point => Number(point.split(',')[1]));
      return Math.max(...ys) - Math.min(...ys);
    });
}

function expectPointsDrawn(coords) {
  coords.forEach((point, index) => expect(pointHandle(point, index + 1)).toBeInTheDocument());
}

describe('PerseusRendererIndex with fixture items', () => {
  // Perseus's graphie loader fetches each image's `-data.json` label file, which
  // jsdom cannot; its `parseDataFromJSONP` accepts an unwrapped JSON body.
  let originalFetch;
  beforeAll(() => {
    originalFetch = global.fetch;
    global.fetch = jest.fn(() =>
      Promise.resolve({
        ok: true,
        text: () => Promise.resolve('{"range":[[0,10],[0,10]],"labels":[]}'),
      }),
    );
  });
  afterAll(() => {
    global.fetch = originalFetch;
  });

  const matchMedia = window.matchMedia;

  beforeEach(() => {
    window.matchMedia = () => ({
      matches: false,
      addEventListener: jest.fn(),
      removeEventListener: jest.fn(),
      addListener: jest.fn(),
      removeListener: jest.fn(),
    });
  });

  afterEach(() => {
    window.matchMedia = matchMedia;
  });

  it('resolves web+graphie image refs from the injected map, dropping LOCALPATH', async () => {
    const itemData = embellishedFromFixture(perseusFixtures['perseus-classify-triangle']);
    const { instance, api } = await mountRenderer(itemData);

    const serializedItem = JSON.stringify(instance().item);
    expect(serializedItem).toContain('web+graphie:');
    expect(serializedItem).not.toContain(LOCALPATH_TOKEN);

    const result = api().checkAnswer();
    expect(result).not.toBeNull();
    expect(JSON.stringify(result.answerState)).not.toContain('data:');
  });

  it('renders each choice as a focusable control with an accessible name', async () => {
    const itemData = embellishedFromFixture(perseusFixtures['perseus-square-shape']);
    await mountRenderer(itemData);

    expect(screen.getAllByRole('group').length).toBeGreaterThan(0);
    const choices = screen.getAllByRole('listitem');
    expect(choices.length).toBeGreaterThanOrEqual(3);
    choices.forEach(choice => {
      const control = within(choice).getByRole('button');
      expect(control).toHaveAccessibleName();
      expect(control).not.toHaveAttribute('tabindex', '-1');
    });
  });

  it('opens the definition from the hint word', async () => {
    const WORD = 'polígono';
    const DEFINITION = 'Figura con lados rectos.';
    const RENDERING_ERROR = 'Rendering Error!';
    const item = perseusItem('/shape.png');
    item.hints = [
      {
        content: 'Un cuadrilátero es un [[☃ definition 1]] con 4 lados.',
        images: {},
        widgets: {
          'definition 1': {
            type: 'definition',
            options: { togglePrompt: WORD, definition: DEFINITION },
          },
        },
      },
    ];
    const { api } = await mountRenderer({
      perseusItemString: JSON.stringify(item),
      packageFiles: {},
      sourceId: 'definition-hint',
    });

    api().takeHint();
    const button = await screen.findByRole('button', { name: WORD });
    expect(button).toHaveAttribute('aria-label', WORD);
    expect(button).toHaveTextContent(new RegExp(`^${WORD}$`));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await fireEvent.click(button);
    expect(await screen.findByRole('dialog')).toHaveTextContent(DEFINITION);
    expect(
      screen.queryByRole('img', { name: RENDERING_ERROR, hidden: true }),
    ).not.toBeInTheDocument();
  });

  it.each(sandboxFixtures)(
    'reveals a hint, solves, and restores an answer in read-only mode for $category',
    async fixture => {
      const { api, instance, container, setShowAnswer, setAnswerState } = await mountRenderer(
        { perseusItemString: fixture.item, packageFiles: fixture.files, sourceId: fixture.id },
        { interactive: false, lang: fixture.lang },
      );
      await waitFor(() => expect(api().checkAnswer()).not.toBeNull(), { timeout: 5000 });
      const blank = api().checkAnswer().answerState.userInput;
      expect(api().checkAnswer().correct).toBe(false);
      expect(instance().itemRenderer.props.apiOptions.readOnly).toBe(true);
      expect(renderedHintBodies(container)).toHaveLength(0);
      api().takeHint();
      await waitFor(() => expect(renderedHintBodies(container)).toHaveLength(1), {
        timeout: 5000,
      });

      setShowAnswer(true);
      await waitFor(() => expect(api().checkAnswer()?.correct).toBe(true), { timeout: 5000 });
      expect(renderedHintBodies(container)).toHaveLength(1);

      const solved = api().checkAnswer().answerState.userInput;
      setShowAnswer(false);
      await waitFor(() => expect(api().checkAnswer()?.answerState.userInput).toEqual(blank), {
        timeout: 5000,
      });
      expect(renderedHintBodies(container)).toHaveLength(1);
      setAnswerState({ userInput: solved });
      await waitFor(() => {
        expect(api().checkAnswer().answerState.userInput).toEqual(solved);
        expect(api().checkAnswer().correct).toBe(true);
      });
    },
    20000,
  );

  it('selects both correct dropdown values when mounted in solution mode', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Dropdown');
    const item = JSON.parse(fixture.item);
    const dropdowns = Object.entries(item.question.widgets).filter(
      ([, widget]) => widget.type === 'dropdown',
    );
    item.question.content = dropdowns.map(([id]) => `[[☃ ${id}]]`).join('\n\n');
    item.hints = [];
    const { api } = await mountRenderer(
      { perseusItemString: JSON.stringify(item), packageFiles: {}, sourceId: fixture.id },
      { showCorrectAnswer: true },
    );
    const expected = Object.fromEntries(
      dropdowns.map(([id, widget]) => [
        id,
        { value: widget.options.choices.findIndex(choice => choice.correct) + 1 },
      ]),
    );
    await waitFor(
      () => {
        const result = api().checkAnswer();
        expect(result?.answerState.userInput).toEqual(expected);
        expect(result.correct).toBe(true);
      },
      { timeout: 5000 },
    );
  });

  it('selects every authored marker answer when showing the label-image solution', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Label image');
    const [[id, widget]] = Object.entries(JSON.parse(fixture.item).question.widgets);
    const { api, setShowAnswer } = await mountRenderer({
      perseusItemString: fixture.item,
      packageFiles: fixture.files,
      sourceId: fixture.id,
    });
    await waitFor(() => expect(api().checkAnswer()?.correct).toBe(false), { timeout: 5000 });
    setShowAnswer(true);
    await waitFor(
      () => {
        const result = api().checkAnswer();
        expect(result.answerState.userInput[id].markers.map(marker => marker.selected)).toEqual(
          widget.options.markers.map(marker => marker.answers),
        );
        expect(result.correct).toBe(true);
      },
      { timeout: 5000 },
    );
  });

  it("does not render a saved attempt's hints in read-only mode", async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Dropdown');
    const totalHints = JSON.parse(fixture.item).hints.length;
    const { api, container, setAnswerState } = await mountRenderer(
      { perseusItemString: fixture.item, packageFiles: fixture.files, sourceId: fixture.id },
      { interactive: false, answerState: { hintsVisible: 1 } },
    );
    await waitFor(() => expect(api().checkAnswer()).not.toBeNull(), { timeout: 5000 });
    setAnswerState({ hintsVisible: 2 });
    await global.flushPromises();
    expect(api().availableHints.value).toBe(totalHints);
    expect(renderedHintBodies(container)).toHaveLength(0);
  });

  it.each(['ltr', 'rtl'])('lays the item out in the %s content direction', async direction => {
    const fixture = sandboxFixtures.find(item => item.category === 'Input number');
    const { container } = await mountRenderer(
      { perseusItemString: fixture.item, packageFiles: fixture.files, sourceId: fixture.id },
      { contentDirection: direction },
    );
    expect(container.querySelector('.perseus-root')).toHaveAttribute('dir', direction);
  });

  it.each([
    [
      'brackets the equation of rtl content in left-to-right marks',
      'rtl',
      ['أكمل المعادلة: ', expect.stringMatching(/^7\+.*=10/), ''],
    ],
    [
      'renders ltr content with no left-to-right mark',
      'ltr',
      [expect.stringMatching(/^أكمل المعادلة: 7\+.*=10/)],
    ],
  ])('%s', async (_, direction, segments) => {
    const fixture = sandboxFixtures.find(item => item.category === 'Right-to-left');
    const { container } = await mountRenderer(
      { perseusItemString: fixture.item, packageFiles: fixture.files, sourceId: fixture.id },
      { contentDirection: direction },
    );
    const question = container.querySelector('.perseus-renderer > .paragraph');
    expect(question.textContent.split(LEFT_TO_RIGHT_MARK)).toEqual(segments);
  });

  it('blocks physical keys in a read-only math field', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Input number');
    const { api, container } = await mountRenderer(
      { perseusItemString: fixture.item, packageFiles: fixture.files, sourceId: fixture.id },
      { interactive: false },
    );
    await waitFor(() => expect(api().checkAnswer()).not.toBeNull(), { timeout: 5000 });
    const input = container.querySelector('.keypad-input');
    const before = api().checkAnswer().answerState;
    const onKeyUp = jest.fn();
    input.addEventListener('keyup', onKeyUp);
    await fireEvent.keyUp(input, { key: '8', code: 'Digit8', keyCode: 56, cancelable: true });
    expect(onKeyUp).not.toHaveBeenCalled();
    expect(api().checkAnswer().answerState).toEqual(before);
  });

  it('types each key into the focused field when moving into a group and back', async () => {
    const { outside, nested, userInput } = await mountNestedFieldItem('group');
    const outsideValue = () => userInput()[OUTSIDE_ID].currentValue;
    outside.focus();
    await typeKey(outside, '1');
    nested.focus();
    await typeKey(nested, '7');
    expect(outsideValue()).toBe('1');
    expect(userInput()['group 1'][NESTED_ID].currentValue).toBe('7');
    await fireEvent.click(screen.getByRole('button', { name: '9' }));
    expect(outsideValue()).toBe('1');

    outside.focus();
    await typeKey(outside, '2');
    await fireEvent.click(screen.getByRole('button', { name: '3' }));
    const four = screen.getByRole('button', { name: '4' });
    four.focus();
    await fireEvent.click(four);
    expect(outsideValue()).toBe('1234');
  });

  it('saves a typed ٪, − and π as clicking their keypad keys saves them', async () => {
    const item = widgetItem({
      'numeric-input 1': numericInput(1),
      'numeric-input 2': numericInput(2),
    });
    const { api, container } = await mountRenderer({
      perseusItemString: JSON.stringify(item),
      packageFiles: {},
      sourceId: 'numeric-input',
    });
    await waitFor(() => expect(api().checkAnswer()).not.toBeNull(), { timeout: 5000 });
    const [typed, clicked] = container.querySelectorAll('.keypad-input');
    const currentValue = id => api().checkAnswer().answerState.userInput[id].currentValue;

    typed.focus();
    await typeKey(typed, '5');
    await typeKey(typed, '٪', 'Digit5');
    expect(currentValue('numeric-input 1')).toBe('5\\%');

    await typeKey(typed, 'Backspace', 'Backspace');
    await typeKey(typed, 'Backspace', 'Backspace');
    await typeKey(typed, '−', 'Minus');
    await typeKey(typed, 'π', 'KeyP');
    clicked.focus();
    const { negative$, pi$ } = numericKeypadStrings;
    await fireEvent.click(screen.getByRole('button', { name: negative$() }));
    await fireEvent.click(screen.getByRole('button', { name: pi$() }));
    expect(currentValue('numeric-input 1')).not.toBe('');
    expect(currentValue('numeric-input 1')).toBe(currentValue('numeric-input 2'));
  });

  // perseus-core 28.2.0 lists `de` in `localesThatUseColon`.
  it('saves a typed : as clicking the divide key saves it on content whose divide key shows :', async () => {
    const item = widgetItem({
      'expression 1': expression('6:2'),
      'expression 2': expression('6:2'),
    });
    const { api, container } = await mountRenderer(
      { perseusItemString: JSON.stringify(item), packageFiles: {}, sourceId: 'expression' },
      { lang: { id: 'de' } },
    );
    await waitFor(() => expect(api().checkAnswer()).not.toBeNull(), { timeout: 5000 });
    const [typed, clicked] = container.querySelectorAll('.keypad-input');
    const userInput = () => api().checkAnswer().answerState.userInput;

    typed.focus();
    await typeKey(typed, ':', 'Period');
    clicked.focus();
    await fireEvent.click(screen.getByRole('button', { name: numericKeypadStrings.divide$() }));
    expect(userInput()['expression 1']).not.toBe('');
    expect(userInput()['expression 1']).toEqual(userInput()['expression 2']);
  });

  it.each(['explanation', 'graded-group hint'])(
    'keeps keys typed in a field inside the %s out of the field outside it',
    async name => {
      const { outside, nested, userInput } = await mountNestedFieldItem(name);
      outside.focus();
      await typeKey(outside, '1');
      nested.focus();
      await typeKey(nested, '7');
      expect(userInput()[OUTSIDE_ID].currentValue).toBe('1');
    },
  );

  it('does not report programmatic changes as learner interaction by default', async () => {
    const itemData = embellishedItemData({ packageFiles: {}, sourceId: 'radio' });
    const rendered = await mountRenderer(itemData);
    const onInteraction = jest.fn();
    rendered.instance().$on('interaction', onInteraction);
    rendered.setShowAnswer(true);

    await waitFor(() => expect(rendered.api().checkAnswer()?.correct).toBe(true));
    expect(onInteraction).not.toHaveBeenCalled();
  });

  it('reports committed programmatic answers when opted in', async () => {
    const itemData = embellishedItemData({ packageFiles: {}, sourceId: 'radio' });
    const onInteraction = jest.fn();
    const rendered = await mountRenderer(
      { ...itemData, emitProgrammaticInteractions: true },
      { showCorrectAnswer: true, onInteraction },
    );
    await waitFor(() =>
      expect(onInteraction).toHaveBeenLastCalledWith(expect.objectContaining({ correct: true })),
    );
    onInteraction.mockClear();
    const userInput = { 'radio 1': { selectedChoiceIds: [] } };
    rendered.setAnswerState({ userInput });
    await waitFor(() =>
      expect(onInteraction).toHaveBeenLastCalledWith(
        expect.objectContaining({
          correct: false,
          answerState: expect.objectContaining({ userInput }),
        }),
      ),
    );
  });

  it.each([0, 1])('preserves external focus when restoring a hint from %i', async initialCount => {
    const fixture = sandboxFixtures.find(item => item.category === 'Input number');
    const rendered = await mountRenderer(
      { perseusItemString: fixture.item, packageFiles: fixture.files, sourceId: fixture.id },
      { answerState: { hintsVisible: initialCount } },
    );
    await waitFor(() =>
      expect(rendered.instance().itemRenderer.props.hintsVisible).toBe(initialCount),
    );
    if (initialCount === 0) rendered.setAnswerState({ hintsVisible: 1 });
    await waitFor(() => expect(renderedHintBodies(rendered.container)).toHaveLength(1));
    expect(screen.getByRole('button', { name: OUTSIDE_BUTTON })).toHaveFocus();
  });

  it('keeps a taken hint across solution toggles and attempt changes in read-only mode', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Dropdown');
    const { api, instance, container, setShowAnswer, setAnswerState } = await mountRenderer(
      { perseusItemString: fixture.item, packageFiles: fixture.files, sourceId: fixture.id },
      { interactive: false, showCorrectAnswer: true, answerState: { hintsVisible: 0 } },
    );
    await waitFor(() => expect(api().checkAnswer()?.correct).toBe(true));
    api().takeHint();
    await waitFor(() => expect(renderedHintBodies(container)).toHaveLength(1));
    for (const showAnswer of [false, true, false]) {
      setShowAnswer(showAnswer);
      await waitFor(() => {
        expect(instance().itemRenderer.props.reviewMode).toBe(showAnswer);
        expect(api().checkAnswer()?.correct).toBe(showAnswer);
        expect(renderedHintBodies(container)).toHaveLength(1);
      });
    }
    setAnswerState({ hintsVisible: 0 });
    await global.flushPromises();
    expect(api().checkAnswer().answerState.hintsVisible).toBe(1);
    expect(renderedHintBodies(container)).toHaveLength(1);
  });

  it('restores the blank attempt when a saved answer is cleared', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Dropdown');
    const [id] = Object.keys(JSON.parse(fixture.item).question.widgets);
    const { api, setAnswerState } = await mountRenderer({
      perseusItemString: fixture.item,
      packageFiles: {},
      sourceId: fixture.id,
    });
    await waitFor(() => expect(api().checkAnswer()?.answerState.hintsVisible).toBe(0));
    const blank = api().checkAnswer().answerState;
    for (const value of [1, 2]) {
      const attempt = { userInput: { [id]: { value } }, hintsVisible: value };
      setAnswerState(attempt);
      await waitFor(() => expect(api().checkAnswer().answerState).toMatchObject(attempt));
    }
    setAnswerState(null);
    await waitFor(() => expect(api().checkAnswer().answerState).toEqual(blank));
  });

  it('restores every saved dropdown when leaving solution mode', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Dropdown');
    const item = JSON.parse(fixture.item);
    const ids = Object.keys(item.question.widgets);
    item.question.content = ids.map(id => `[[☃ ${id}]]`).join('\n\n');
    item.question.images = {};
    item.hints = [{ content: 'Hint', images: {}, widgets: {} }];
    const savedInput = Object.fromEntries(ids.map((id, index) => [id, { value: index + 1 }]));
    const rendered = await mountRenderer(
      { perseusItemString: JSON.stringify(item), packageFiles: {}, sourceId: fixture.id },
      { showCorrectAnswer: true, answerState: { userInput: savedInput } },
    );
    await waitFor(() => {
      expect(rendered.api().checkAnswer()?.answerState.userInput).toEqual(savedInput);
    });
    const seed = rendered.instance().itemRenderer.props.problemNum;
    rendered.setShowAnswer(false);
    await waitFor(() => {
      expect(rendered.instance().itemRenderer.props.showSolutions).toBe('none');
      expect(rendered.api().checkAnswer()?.answerState.userInput).toEqual(savedInput);
    });
    expect(rendered.instance().itemRenderer.props.problemNum).toBe(seed);
    rendered.setAnswerState({ userInput: savedInput, hintsVisible: 1 });
    await waitFor(() => expect(rendered.instance().itemRenderer.props.hintsVisible).toBe(1));
    rendered.setShowAnswer(true);
    await waitFor(() => expect(rendered.instance().itemRenderer.props.showSolutions).toBe('all'));
    rendered.setShowAnswer(false);
    await waitFor(() => expect(rendered.instance().itemRenderer.props.showSolutions).toBe('none'));
    rendered.setAnswerState({ userInput: savedInput, hintsVisible: 0 });
    await waitFor(() => expect(rendered.instance().itemRenderer.props.hintsVisible).toBe(0));
    expect(rendered.instance().itemRenderer.props.problemNum).toBe(seed);
    expect(rendered.api().checkAnswer().answerState.userInput).toEqual(savedInput);
  });

  it('clears a solution requested before the first React commit and releases the keypad', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Input number');
    const rendered = await mountRenderer(
      { perseusItemString: fixture.item, packageFiles: {}, sourceId: fixture.id },
      { showAnswerOnStart: true },
    );
    await waitFor(() => expect(rendered.api().checkAnswer()?.correct).toBe(true));
    const { keypadAPI, keypadContextValue } = rendered.instance();
    const handler = jest.fn();
    keypadAPI.setKeyHandler(handler);
    keypadAPI.activate();
    rendered.setShowAnswer(false);
    await waitFor(() => expect(rendered.api().checkAnswer()?.correct).toBe(false));
    expect(keypadContextValue.keypadActive).toBe(false);
    const field = document.createElement('input');
    field.className = 'keypad-input';
    field.addEventListener('keyup', rendered.instance().handleMathFieldKey);
    await fireEvent.keyUp(field, { key: '7' });
    expect(handler).not.toHaveBeenCalled();
  });

  it('selects a restored radio choice in a language with its own digits', async () => {
    const itemData = embellishedItemData({ packageFiles: {}, sourceId: 'radio' });
    await mountRenderer(itemData, {
      lang: { id: 'fa' },
      answerState: { userInput: { 'radio 1': { selectedChoiceIds: ['radio-choice-1'] } } },
    });
    const [first, second] = screen.getAllByRole('listitem');
    await waitFor(() =>
      expect(within(second).getByRole('button')).toHaveAttribute('aria-pressed', 'true'),
    );
    expect(within(first).getByRole('button')).toHaveAttribute('aria-pressed', 'false');
  });

  it('shows restored label-image choices in a language with its own digits', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Label image');
    const item = JSON.parse(fixture.item);
    const [widget] = Object.values(item.question.widgets);
    const choices = ['12', '34', '56', '78'];
    widget.options.choices = choices;
    widget.options.markers.forEach((marker, index) => {
      marker.answers = [choices[(index + 1) % choices.length]];
    });
    const [id] = Object.keys(item.question.widgets);
    const markers = widget.options.markers.map((marker, index) => ({
      label: marker.label,
      selected: [choices[index]],
    }));
    await mountRenderer(
      {
        perseusItemString: JSON.stringify(item),
        packageFiles: fixture.files,
        sourceId: fixture.id,
      },
      { lang: { id: 'fa' }, answerState: { userInput: { [id]: { markers } } } },
    );
    await waitFor(() => expect(screen.getAllByRole('combobox')).toHaveLength(markers.length), {
      timeout: 5000,
    });
    screen.getAllByRole('combobox').forEach((marker, index) => {
      expect(marker).toHaveTextContent(choices[index]);
    });
  });

  it('restores the initial graph when leaving a solution shown at mount', async () => {
    const fixture = sandboxFixtures.find(item => item.category === 'Grapher');
    const itemData = { perseusItemString: fixture.item, packageFiles: {}, sourceId: fixture.id };
    const [widgetId] = Object.keys(JSON.parse(fixture.item).question.widgets);
    const initialInput = { [widgetId]: { type: 'absolute_value', coords: null, asymptote: null } };

    const rendered = await mountRenderer(itemData, { showCorrectAnswer: true });
    await waitFor(() => expect(rendered.api().checkAnswer()?.correct).toBe(true), {
      timeout: 5000,
    });
    rendered.setShowAnswer(false);
    await rendered.instance().$nextTick();
    expect(rendered.instance().showCorrectAnswer).toBe(false);
    await waitFor(
      () => {
        expect(rendered.instance().itemRenderer.props.showSolutions).toBe('none');
        expect(rendered.api().checkAnswer()?.answerState.userInput).toEqual(initialInput);
        expect(rendered.api().checkAnswer().correct).toBe(false);
      },
      { timeout: 5000 },
    );
  }, 15000);

  describe('PerseusRendererIndex drawing applied graph input', () => {
    function mountGraph(options, item = graphItem()) {
      return mountRenderer(
        { perseusItemString: JSON.stringify(item), packageFiles: {}, sourceId: 'graph' },
        { lang: { id: 'en' }, ...options },
      );
    }

    const waitForPoints = coords => waitFor(() => expectPointsDrawn(coords), { timeout: 5000 });

    it('draws the saved answer in a report and returns to it after showing the solution', async () => {
      const saved = linearAnswer(SAVED_COORDS);
      const { setAnswerState, setShowAnswer } = await mountGraph({
        interactive: false,
        answerState: saved,
      });
      await waitForPoints(SAVED_COORDS);

      setAnswerState(null);
      setShowAnswer(true);
      await waitForPoints(CORRECT_COORDS);

      setAnswerState(saved);
      setShowAnswer(false);
      await waitForPoints(SAVED_COORDS);
    }, 15000);

    it('draws a later attempt and the starting points once the attempt is cleared', async () => {
      const { setAnswerState } = await mountGraph({
        interactive: false,
        answerState: linearAnswer(SAVED_COORDS),
      });
      await waitForPoints(SAVED_COORDS);

      setAnswerState(linearAnswer(OTHER_COORDS));
      await waitForPoints(OTHER_COORDS);

      setAnswerState(null);
      await waitForPoints(START_COORDS);
    }, 15000);

    it('keeps a restored learner answer draggable and scored as saved', async () => {
      const saved = linearAnswer(SAVED_COORDS);
      const { api } = await mountGraph({ answerState: saved });
      await waitForPoints(SAVED_COORDS);

      expect(pointHandle(SAVED_COORDS[0], 1)).toHaveAttribute('aria-disabled', 'false');
      expect(api().checkAnswer().answerState.userInput).toEqual(saved.userInput);
    }, 15000);

    it.each([undefined, START_COORDS])(
      'keeps a keyboard-moved point focused when its answer is fed back (startCoords %j)',
      async startCoords => {
        const { api, setAnswerState } = await mountGraph(
          { answerState: linearAnswer(SAVED_COORDS) },
          graphItem({ startCoords }),
        );
        await waitForPoints(SAVED_COORDS);
        const handle = pointHandle(SAVED_COORDS[0], 1);
        handle.focus();
        await fireEvent.keyDown(handle, { key: 'ArrowRight', code: 'ArrowRight' });
        const moved = [SAVED_COORDS[0][0] + 0.5, SAVED_COORDS[0][1]];
        await waitFor(() => expect(pointHandle(moved, 1)).toBe(handle));

        setAnswerState(api().checkAnswer().answerState);
        await global.flushPromises();

        expect(pointHandle(moved, 1)).toHaveFocus();
      },
      15000,
    );

    it('draws an attempt saved in the serialized-state format', async () => {
      await mountGraph({
        interactive: false,
        answerState: {
          question: { [GRAPH_ID]: { graph: { type: 'linear', coords: SAVED_COORDS } } },
        },
      });
      await waitForPoints(SAVED_COORDS);
    }, 15000);

    it('draws a later attempt after revealing its hint', async () => {
      const { container, setAnswerState } = await mountGraph(
        { answerState: linearAnswer(SAVED_COORDS) },
        graphItem({ hints: [{ content: 'Hint one', images: {}, widgets: {} }] }),
      );
      await waitForPoints(SAVED_COORDS);

      setAnswerState({ ...linearAnswer(OTHER_COORDS), hintsVisible: 1 });
      await waitFor(
        () => {
          expect(renderedHintBodies(container)).toHaveLength(1);
          expectPointsDrawn(OTHER_COORDS);
        },
        { timeout: 5000 },
      );
    }, 15000);

    it('draws the saved answer of a graph inside a group', async () => {
      await mountGraph(
        {
          interactive: false,
          answerState: {
            userInput: { 'group 1': linearAnswer(SAVED_COORDS).userInput },
            hintsVisible: 0,
          },
        },
        widgetItem({
          'group 1': {
            type: 'group',
            graded: true,
            options: widgetItem({ [GRAPH_ID]: graphWidget() }).question,
            version: { major: 0, minor: 0 },
          },
        }),
      );
      await waitForPoints(SAVED_COORDS);
    }, 15000);

    it('draws each applied plotter answer', async () => {
      const PLOTTER_ID = 'plotter 1';
      const plotterAnswer = bars => ({ userInput: { [PLOTTER_ID]: bars }, hintsVisible: 0 });
      const saved = plotterAnswer([2, 8]);
      const { container, setAnswerState, setShowAnswer } = await mountGraph(
        { interactive: false, answerState: saved },
        widgetItem({
          [PLOTTER_ID]: {
            type: 'plotter',
            graded: true,
            static: false,
            alignment: 'default',
            options: {
              type: 'bar',
              labels: ['x', 'y'],
              categories: ['A', 'B'],
              scaleY: 1,
              maxY: 10,
              snapsPerLine: 1,
              correct: [3, 7],
              starting: [1, 1],
              plotDimensions: [380, 300],
              labelInterval: 1,
            },
            version: { major: 0, minor: 0 },
          },
        }),
      );
      const waitForBars = assertBars =>
        waitFor(() => assertBars(barHeights(container)), { timeout: 5000 });
      const waitForRatio = ratio =>
        waitForBars(([first, second]) => expect(second / first).toBeCloseTo(ratio));

      await waitForRatio(4);

      setAnswerState(null);
      setShowAnswer(true);
      await waitForRatio(7 / 3);

      setAnswerState(saved);
      setShowAnswer(false);
      await waitForRatio(4);

      setAnswerState(plotterAnswer([5, 5]));
      await waitForRatio(1);
      const fiveHeights = barHeights(container);

      setAnswerState(null);
      await waitForBars(heights =>
        heights.forEach((height, i) => expect(height).toBeCloseTo(fiveHeights[i] / 5)),
      );
    }, 15000);
  });
});

import { render, screen, waitFor } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import client from 'kolibri/client';
import urls from 'kolibri/urls';
import router from 'kolibri/router';
import useUser from 'kolibri/composables/useUser';
import { createTranslator } from 'kolibri/utils/i18n';
import { coreStrings } from 'kolibri/uiText/commonCoreStrings';
import trackInputModality from 'kolibri-design-system/lib/styles/trackInputModality';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import classesRoutes from '../../../routes/classesRoutes';
import store from '../../../store';
import { ClassesPageNames, PageNames } from '../../../constants';
import { showExam } from '../../../modules/examViewer/handlers';
import ExamPage from '../index.vue';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/utils/appError');

const CLASS_ID = 'class-id';
const EXAM_ID = 'exam-id';
const QUESTION = { item: 'exercise-id:question-id', exercise_id: 'exercise-id', question_id: 'q' };
const { previousQuestion$, nextQuestion$, question$ } = createTranslator(
  ExamPage.name,
  ExamPage.$trs,
);
const EXAM_VIEWER_META = classesRoutes.find(
  route => route.name === ClassesPageNames.EXAM_VIEWER,
).meta;
const PREVIOUS_QUIZ = { id: 'previous-quiz', title: 'Previous quiz' };

function makeRouter() {
  return new VueRouter({
    routes: [
      { name: PageNames.HOME, path: '/' },
      {
        name: ClassesPageNames.EXAM_VIEWER,
        path: '/classes/:classId/exam/:examId/:questionNumber',
        meta: EXAM_VIEWER_META,
      },
      {
        name: ClassesPageNames.EXAM_REPORT_VIEWER,
        path: '/classes/:classId/examReport/:examId/:tryIndex/:questionNumber/:questionInteraction',
      },
      { name: ClassesPageNames.CLASS_ASSIGNMENTS, path: '/classes/:classId' },
    ],
  });
}

async function renderExamPage(examId) {
  const router = makeRouter();
  await router.push({
    name: ClassesPageNames.EXAM_VIEWER,
    params: { classId: CLASS_ID, examId, questionNumber: 0 },
  });
  store.commit('examViewer/SET_STATE', { exam: PREVIOUS_QUIZ, questions: [] });
  render(ExamPage, { store, routes: router });
}

describe('ExamPage', () => {
  beforeEach(() => {
    store.commit('examViewer/SET_STATE', {
      exam: {
        id: EXAM_ID,
        title: 'Quiz',
        question_count: 1,
        question_sources: [{ section_id: 's', section_title: '', questions: [QUESTION] }],
      },
      questions: [QUESTION],
      contentNodeMap: { 'exercise-id': { id: 'exercise-id', kind: 'exercise' } },
      questionNumber: 0,
    });
  });

  afterEach(() => {
    client.__reset();
    store.commit('examViewer/RESET_STATE');
  });

  it('opens the quiz report when the coach has ended the quiz', async () => {
    client.mockRejectedValue({ response: { status: 403 } });
    const router = makeRouter();
    await router.push({
      name: ClassesPageNames.EXAM_VIEWER,
      params: { classId: CLASS_ID, examId: EXAM_ID, questionNumber: 0 },
    });

    render(ExamPage, { store, routes: router });

    await waitFor(() =>
      expect(router.currentRoute.path).toBe(`/classes/${CLASS_ID}/examReport/${EXAM_ID}/0/0/0`),
    );
  });

  it('keeps focus on Next when it moves to the next question', async () => {
    store.commit('examViewer/SET_STATE', {
      exam: {
        id: EXAM_ID,
        title: 'Quiz',
        question_count: 2,
        question_sources: [{ section_id: 's', section_title: '', questions: [QUESTION, QUESTION] }],
      },
      questions: [QUESTION, QUESTION],
      contentNodeMap: {},
      questionNumber: 0,
    });
    pageLoading.value = false;
    const router = makeRouter();
    await router.push({
      name: ClassesPageNames.EXAM_VIEWER,
      params: { classId: CLASS_ID, examId: EXAM_ID, questionNumber: 0 },
    });
    render(ExamPage, { store, routes: router });
    const next = await screen.findByRole('button', { name: nextQuestion$() });

    next.focus();
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(router.currentRoute.params.questionNumber).toBe(1));
    await global.flushPromises();

    expect(next).toHaveFocus();
  });

  describe('while the page loads', () => {
    beforeEach(() => {
      pageLoading.value = true;
    });

    it('renders no heading for the previous quiz while the next one loads', async () => {
      await renderExamPage('next-quiz');
      expect(screen.queryByRole('heading', { name: PREVIOUS_QUIZ.title })).not.toBeInTheDocument();
    });

    it('renders the h1 for the stored quiz when it is the one opened', async () => {
      await renderExamPage(PREVIOUS_QUIZ.id);
      expect(
        screen.getByRole('heading', { level: 1, name: PREVIOUS_QUIZ.title }),
      ).toBeInTheDocument();
    });
  });
});

const { questionNumberLabel$ } = coreStrings;
const heldEnter = () =>
  new KeyboardEvent('keydown', { key: 'Enter', repeat: true, bubbles: true, cancelable: true });
describe('quiz question navigation', () => {
  let vueRouter;

  const originalWidth = window.innerWidth;

  beforeAll(() => {
    window.innerWidth = 1440;
    window.dispatchEvent(new Event('resize'));
    trackInputModality();
    document.dispatchEvent(new Event('DOMContentLoaded'));
    vueRouter = router.initRoutes([
      { name: PageNames.HOME, path: '/' },
      {
        name: ClassesPageNames.EXAM_VIEWER,
        path: '/classes/:classId/exam/:examId/:questionNumber',
        meta: EXAM_VIEWER_META,
        handler(to, from) {
          showExam(store, to.params, from.params.examId === to.params.examId, to);
        },
      },
      { name: ClassesPageNames.CLASS_ASSIGNMENTS, path: '/classes/:classId' },
    ]);
  });

  afterAll(() => {
    window.innerWidth = originalWidth;
    window.dispatchEvent(new Event('resize'));
  });

  let contentNodes;
  let responseDelay;

  beforeEach(() => {
    contentNodes = [];
    responseDelay = 0;
    useUser().setSession({ session: { user_id: 'learner' } });
    urls.__echoUrls();
    client.mockImplementation(async ({ url: path }) => {
      let data;
      if (path.startsWith('/kolibri:core:exam_detail/')) {
        data = {
          id: path.split('/').pop(),
          title: 'Quiz',
          data_model_version: 3,
          learners_see_fixed_order: true,
          question_count: 3,
          question_sources: [
            {
              section_title: 'Section 1',
              learners_see_fixed_order: true,
              questions: [1, 2, 3].map(question_id => ({ exercise_id: 'exercise', question_id })),
            },
          ],
        };
      } else if (path.startsWith('/kolibri:kolibri.plugins.learn:learnerclassroom_detail/')) {
        data = { id: 'class-id' };
      } else if (path === '/kolibri:core:contentnode_list') {
        data = contentNodes;
      } else if (path === '/kolibri:core:trackprogress_list') {
        data = {};
      } else {
        throw new Error(`Unexpected request to ${path}`);
      }
      await new Promise(resolve => setTimeout(resolve, responseDelay));
      return { data };
    });
  });

  let quizId = 0;

  async function renderQuiz(questionNumber) {
    await router.push({
      name: ClassesPageNames.EXAM_VIEWER,
      params: { classId: 'class-id', examId: `quiz-${++quizId}`, questionNumber },
    });
    render(ExamPage, {
      store,
      router: vueRouter,
      // eslint-disable-next-line kolibri/tests-no-stubs
      stubs: { ContentViewer: { render: h => h('div'), methods: { checkAnswer: () => null } } },
    });
    await expectQuestion(questionNumber + 1);
  }

  async function expectQuestion(num) {
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: question$({ num, total: 3 }) })).toBeVisible();
    });
  }

  async function activate(button, key = '{Enter}') {
    button.focus();
    await userEvent.keyboard(key);
  }

  it.each([
    [false, 1, 1, previousQuestion$, nextQuestion$, '{Enter}'],
    [false, 1, 3, nextQuestion$, previousQuestion$, '[Space]'],
    [true, 1, 3, nextQuestion$, previousQuestion$, '{Enter}'],
    [false, 0, 2, nextQuestion$, nextQuestion$, '{Enter}'],
  ])(
    'with exercise available %s, moves from index %i to question %i and preserves focus',
    async (available, from, to, used, focused, key) => {
      if (available) {
        contentNodes = [{ id: 'exercise', kind: 'exercise', title: 'Exercise' }];
      }
      await renderQuiz(from);
      const button = screen.getByRole('button', { name: used() });
      const setAttribute = button.setAttribute.bind(button);
      const disable = jest.spyOn(button, 'setAttribute').mockImplementation((name, value) => {
        setAttribute(name, value);
        if (name === 'disabled') {
          button.blur();
        }
      });
      try {
        await activate(button, key);
        await expectQuestion(to);
      } finally {
        disable.mockRestore();
      }
      expect(screen.getByRole('button', { name: focused() })).toHaveFocus();
    },
  );

  it.each([
    [nextQuestion$, previousQuestion$, 3],
    [previousQuestion$, nextQuestion$, 1],
  ])(
    'keeps keyboard modality and Enter activation when focus is handed off after the keyboard window',
    async (used, focused, to) => {
      await renderQuiz(1);
      responseDelay = 400;
      await activate(screen.getByRole('button', { name: used() }));
      await expectQuestion(to);
      expect(screen.getByRole('button', { name: focused() })).toHaveFocus();
      expect(document.body).toHaveAttribute('modality', 'keyboard');
      await userEvent.keyboard('{Enter}');
      await expectQuestion(2);
    },
  );

  it.each([
    [nextQuestion$, previousQuestion$, 3],
    [previousQuestion$, nextQuestion$, 1],
  ])(
    'ignores a held Enter on the button focus is handed to, without AbortController',
    async (used, focused, to) => {
      const { AbortController } = global;
      delete global.AbortController;
      try {
        const user = userEvent.setup();
        await renderQuiz(1);
        screen.getByRole('button', { name: used() }).focus();
        await user.keyboard('{Enter>}');
        await expectQuestion(to);
        const target = screen.getByRole('button', { name: focused() });
        expect(target).toHaveFocus();
        expect(target.dispatchEvent(heldEnter())).toBe(false);
        await user.keyboard('{/Enter}');
        expect(target.dispatchEvent(heldEnter())).toBe(true);
        await user.keyboard('{Enter}');
        await expectQuestion(2);
      } finally {
        global.AbortController = AbortController;
      }
    },
  );

  it('keeps the activated question entry focused and current', async () => {
    await renderQuiz(0);
    const entry = screen.getByRole('button', {
      name: questionNumberLabel$({ questionNumber: 2 }),
    });
    await activate(entry);
    await expectQuestion(2);
    expect(entry).toHaveFocus();
    expect(entry).toBeEnabled();
    expect(entry).toHaveAttribute('aria-current', 'step');
  });
});

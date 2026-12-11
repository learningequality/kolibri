import { render, screen, waitFor } from '@testing-library/vue';
import userEvent from '@testing-library/user-event';
import VueRouter from 'vue-router';
import client from 'kolibri/client';
import { createTranslator } from 'kolibri/utils/i18n';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import classesRoutes from '../../../routes/classesRoutes';
import store from '../../../store';
import { ClassesPageNames, PageNames } from '../../../constants';
import ExamPage from '../index.vue';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri/utils/appError');

const CLASS_ID = 'class-id';
const EXAM_ID = 'exam-id';
const QUESTION = { item: 'exercise-id:question-id', exercise_id: 'exercise-id', question_id: 'q' };
const { nextQuestion$ } = createTranslator(ExamPage.name, ExamPage.$trs);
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

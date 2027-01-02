import VueRouter from 'vue-router';
import examRoutes from '../examRoutes';
import { PageNames } from '../../constants';

jest.mock('../../store', () => ({
  state: {},
  dispatch: jest.fn(),
  commit: jest.fn(),
}));
jest.mock('kolibri-common/composables/usePageLoading', () => ({
  pageLoading: { value: false },
}));
jest.mock('../../modules/examReportDetail/handlers', () => ({
  generateExamReportDetailHandler: jest.fn(),
}));

const classId = 'a'.repeat(32);
const quizId = 'b'.repeat(32);
const router = new VueRouter({ routes: examRoutes });

describe('examRoutes direct-load resolution', () => {
  it('resolves /preview directly to QUIZ_PREVIEW, not the summary', () => {
    const { route } = router.resolve(`/${classId}/quizzes/${quizId}/preview`);
    expect(route.name).toBe(PageNames.QUIZ_PREVIEW);
  });

  it('resolves a tab URL to EXAM_SUMMARY with the tabId param', () => {
    const { route } = router.resolve(`/${classId}/quizzes/${quizId}/tabLearners`);
    expect(route.name).toBe(PageNames.EXAM_SUMMARY);
    expect(route.params.tabId).toBe('tabLearners');
  });

  it('resolves the quiz root to EXAM_SUMMARY without a tabId', () => {
    const { route } = router.resolve(`/${classId}/quizzes/${quizId}`);
    expect(route.name).toBe(PageNames.EXAM_SUMMARY);
    expect(route.params.tabId).toBeUndefined();
  });
});

describe('examRoutes QUIZ_QUESTION_REPORT', () => {
  it('has a URL that reopens the report when no learner is selected', () => {
    const { route } = router.resolve({
      name: PageNames.QUIZ_QUESTION_REPORT,
      params: { classId, quizId, questionId: 'question-1', interactionIndex: 0 },
    });
    expect(router.resolve(route.fullPath).route.name).toBe(PageNames.QUIZ_QUESTION_REPORT);
  });

  it('keeps the learner in the URL when one is selected', () => {
    const learnerId = 'b'.repeat(32);
    const { route } = router.resolve({
      name: PageNames.QUIZ_QUESTION_REPORT,
      params: {
        classId,
        quizId,
        questionId: 'question-1',
        learnerId,
        interactionIndex: 0,
      },
    });
    expect(router.resolve(route.fullPath).route.params.learnerId).toBe(learnerId);
  });
});

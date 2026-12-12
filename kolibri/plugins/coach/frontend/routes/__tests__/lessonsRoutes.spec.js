import VueRouter from 'vue-router';
import routes from '../lessonsRoutes';
import { PageNames } from '../../constants';

jest.mock('../../store', () => ({
  state: {},
  dispatch: jest.fn(),
  commit: jest.fn(),
}));
jest.mock('kolibri-common/composables/usePageLoading', () => ({
  pageLoading: { value: false },
}));
jest.mock('../../composables/useLessons', () => ({
  useLessons: jest.fn(() => ({ showLessonsRootPage: jest.fn() })),
}));
jest.mock('../../modules/lessonResources/handlers', () => ({
  showLessonResourceContentPreview: jest.fn(),
}));
jest.mock('../../modules/resourceDetail/handlers', () => ({
  generateResourceHandler: jest.fn(),
}));
jest.mock('../../modules/exerciseDetail/handlers', () => ({
  exerciseRootRedirectHandler: jest.fn(),
  exerciseDetailHandler: jest.fn(),
}));
jest.mock('../../modules/questionList/handlers', () => ({
  generateQuestionListHandler: jest.fn(),
}));
jest.mock('../../modules/questionDetail/handlers', () => ({
  generateQuestionDetailHandler: jest.fn(),
  questionRootRedirectHandler: jest.fn(),
}));

const classId = 'a'.repeat(32);
const exerciseId = 'c'.repeat(32);
const lessonId = 'b'.repeat(32);
const router = new VueRouter({ routes });

describe('lessonsRoutes direct-load resolution', () => {
  it('resolves /edit directly to LESSON_EDIT_DETAILS, not the summary', () => {
    const { route } = router.resolve(`/${classId}/lessons/${lessonId}/edit`);
    expect(route.name).toBe(PageNames.LESSON_EDIT_DETAILS);
  });

  it('resolves a tab URL to LESSON_SUMMARY with the tabId param', () => {
    const { route } = router.resolve(`/${classId}/lessons/${lessonId}/tabLearners`);
    expect(route.name).toBe(PageNames.LESSON_SUMMARY);
    expect(route.params.tabId).toBe('tabLearners');
  });

  it('resolves the lesson root to LESSON_SUMMARY without a tabId', () => {
    const { route } = router.resolve(`/${classId}/lessons/${lessonId}`);
    expect(route.name).toBe(PageNames.LESSON_SUMMARY);
    expect(route.params.tabId).toBeUndefined();
  });
});

describe('lessonsRoutes LESSON_EXERCISE_QUESTION_REPORT', () => {
  it('has a URL that reopens the report when no learner is selected', () => {
    const { route } = router.resolve({
      name: PageNames.LESSON_EXERCISE_QUESTION_REPORT,
      params: {
        classId,
        lessonId,
        exerciseId,
        questionId: 'question-1',
        interactionIndex: 0,
      },
    });
    expect(router.resolve(route.fullPath).route.name).toBe(
      PageNames.LESSON_EXERCISE_QUESTION_REPORT,
    );
  });
});

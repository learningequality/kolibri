import VueRouter from 'vue-router';
import useFacilities from 'kolibri-common/composables/useFacilities';
import routes from '../index';
import baseRoutes from '../baseRoutes';
import { PageNames } from '../../constants';
import { ClassesPageNames } from '../../../../learn/frontend/constants';

jest.mock('kolibri-plugin-data', () => ({ courses_exist: true }));
jest.mock('kolibri-common/composables/useFacilities');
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

jest.mock('../../modules/examReportDetail/handlers', () => ({
  generateExamReportDetailHandler: jest.fn(),
}));

// Kolibri's router assigns component names to otherwise unnamed routes.
const namedRoutes = routes.map(route => ({
  ...route,
  name: route.name || route.component?.name,
}));
const router = new VueRouter({ routes: namedRoutes });
const id = '0123456789abcdef0123456789abcdef';
const pathCases = [
  ['/:classId/home', PageNames.HOME_PAGE],
  ['/:classId/home/activity', 'HomeActivityPage'],
  ['/:classId/learners/devices', ClassesPageNames.CLASS_LEARNERS_LIST_VIEWER],
  ['/:facility_id/classes', 'CoachClassListPage'],
  ['/:classId/lessons', PageNames.LESSONS_ROOT],
  ['/:classId/quizzes', PageNames.EXAMS_ROOT],
  ['/:classId/learners', PageNames.LEARNERS_ROOT],
  ['/:classId/passwords', PageNames.LEARNER_PASSWORDS],
  ['/:classId/groups', PageNames.GROUPS_ROOT],
  ['/:classId/courses', PageNames.COURSES_ROOT],
  ['/:classId/lessons/:lessonId', PageNames.LESSON_SUMMARY],
  ['/:classId/quizzes/:quizId', PageNames.EXAM_SUMMARY],
  ['/:classId/quizzes/:quizId/edit/0', PageNames.EXAM_CREATION_ROOT],
  ['/:classId/quizzes/new/edit/0', PageNames.EXAM_CREATION_ROOT],
  ['/:classId/quizzes/new/edit/0/details/edit', PageNames.QUIZ_SECTION_EDITOR],
  ['/:classId/quizzes/new/edit/0/select-resources/index', PageNames.QUIZ_SELECT_RESOURCES_INDEX],
  ['/:classId/groups/:groupId', PageNames.GROUP_SUMMARY],
  ['/:classId/lessons/:lessonId/resource/preview/:contentId', PageNames.RESOURCE_CONTENT_PREVIEW],
  [
    '/:classId/lessons/:lessonId/resources/:resourceId/learners',
    PageNames.LESSON_RESOURCE_LEARNERS_REPORT,
  ],
  ['/:classId/attendance/:attendanceId', PageNames.ATTENDANCE_EDIT],
  ['/:classId/courses/:courseSessionId/units', PageNames.COURSE_SUMMARY_UNITS],
  ['/:classId/courses/:courseSessionId/learners/:learnerId', PageNames.COURSE_SUMMARY_LEARNER],
  [
    '/:classId/courses/:courseSessionId/objectives/:objectiveId',
    PageNames.COURSE_SUMMARY_OBJECTIVE,
  ],
  [
    '/:classId/courses/:courseSessionId/units/:unitContentnodeId/lessons',
    PageNames.UNIT_DETAIL_LESSONS,
  ],
  [
    '/:classId/courses/assign-course/:courseId/course-details',
    PageNames.COURSES_ASSIGN_COURSE_DETAILS,
  ],
  ['/:classId/courses/assign-course/:courseId/preview', PageNames.COURSES_ASSIGN_COURSE_PREVIEW],
  [
    '/:classId/courses/:courseSessionId/assign-course/:courseId/course-details',
    PageNames.COURSE_SUMMARY_ASSIGN_COURSE_DETAILS,
  ],
  [
    '/:classId/courses/:courseSessionId/assign-course/:courseId/preview',
    PageNames.COURSE_SUMMARY_ASSIGN_COURSE_PREVIEW,
  ],
  ...['', '/:groupId'].flatMap(group => [
    [
      `/:classId/groups${group}/quizzes/:quizId/questions/0/learners/interactions/0`,
      PageNames.QUIZ_QUESTION_REPORT,
    ],
    [
      `/:classId/groups${group}/lessons/:lessonId/exercises/:exerciseId/questions/question_1/learners/interactions/0`,
      PageNames.LESSON_EXERCISE_QUESTION_REPORT,
    ],
    [
      `/:classId/groups${group}/quizzes/:quizId/questions/question_1/learners/:learnerId/interactions/0`,
      PageNames.QUIZ_QUESTION_REPORT,
    ],
    [
      `/:classId/groups${group}/lessons/:lessonId/exercises/:exerciseId/questions/question_1/learners/:learnerId/interactions/0`,
      PageNames.LESSON_EXERCISE_QUESTION_REPORT,
    ],
    [
      `/:classId/groups${group}/quizzes/:quizId/learners/:learnerId/try/0/questions/1/interactions/0`,
      PageNames.QUIZ_LEARNER_REPORT,
    ],
  ]),
  [
    '/:classId/lessons/:lessonId/exercises/:exerciseId/learners/:learnerId/try/0/questions/question_1/interactions/0',
    PageNames.LESSON_EXERCISE_LEARNER_REPORT,
  ],
];

function resolvePath(template, invalidParam, invalidId) {
  return template.replace(/:(\w+)/g, (_, param) => (param === invalidParam ? invalidId : id));
}

describe('coach route matching', () => {
  it('generates a quiz creation URL with the new sentinel', () => {
    const { route } = router.resolve({
      name: PageNames.EXAM_CREATION_ROOT,
      params: { classId: id, quizId: 'new', sectionIndex: 0 },
    });
    expect(route.path).toBe(`/${id}/quizzes/new/edit/0`);
    expect(router.resolve(route.path).route.name).toBe(PageNames.EXAM_CREATION_ROOT);
  });

  it('opens practice quiz selection while creating a quiz', () => {
    const { route } = router.resolve(`/${id}/quizzes/new/edit/0/select-quiz`);
    expect(route.name).toBe(PageNames.QUIZ_SELECT_RESOURCES_INDEX);
    expect(route.params.quizId).toBe('new');
    expect(route.query.selectPracticeQuiz).toBe(true);
  });

  it.each(['', '/preview', '/tabLearners'])(
    'rejects the new sentinel outside quiz creation at /quizzes/new%s',
    suffix => {
      const path = `/${id}/quizzes/new${suffix}`;
      const { route } = router.resolve(path);
      expect(route.path).toBe('/');
      expect(route.redirectedFrom).toBe(path);
    },
  );

  it.each([
    [false, 'CoachClassListPage'],
    [true, 'AllFacilitiesPage'],
  ])('redirects the root for multi-facility admin %s to %s', (isAdmin, name) => {
    useFacilities.mockReturnValue({ userIsMultiFacilityAdmin: { value: isAdmin } });
    const next = jest.fn();
    routes.find(route => route.path === '/').beforeEnter({}, {}, next);
    expect(next).toHaveBeenCalledWith({ name, replace: true });
  });

  it('redirects unmatched URLs through the catch-all to the root', () => {
    expect(routes[routes.length - 1]).toEqual({ path: '*', redirect: '/' });
    const { route } = router.resolve('/unmatched/coach/url');
    expect(route.path).toBe('/');
    expect(route.redirectedFrom).toBe('/unmatched/coach/url');
  });

  describe.each(pathCases)('%s', (template, name) => {
    it('resolves compact UUIDs to the named route', () => {
      expect(name).toBeDefined();
      expect(router.resolve(resolvePath(template)).route.name).toBe(name);
    });

    const params = template.match(/:\w+/g).map(param => param.slice(1));
    describe.each(params)('%s', param => {
      it('redirects a malformed ID through the catch-all', () => {
        const path = resolvePath(template, param, 'abc');
        const { route } = router.resolve(path);
        expect(route.path).toBe('/');
        expect(route.redirectedFrom).toBe(path);
      });
    });
  });

  it.each(Object.values(baseRoutes))('restricts the class ID in base route $name', route => {
    const baseRouter = new VueRouter({ routes: [route] });
    const path = route.path.replace(/:classId(?:\([^)]*\))?\?/, id);
    expect(baseRouter.resolve(path).route.name).toBe(route.name);
    expect(baseRouter.resolve(path.replace(id, 'abc')).route.matched).toHaveLength(0);
  });

  it.each([
    ['/home', PageNames.HOME_PAGE],
    ['/lessons', PageNames.LESSONS_ROOT],
    ['/quizzes', PageNames.EXAMS_ROOT],
    ['/learners', PageNames.LEARNERS_ROOT],
    ['/passwords', PageNames.LEARNER_PASSWORDS],
    ['/groups', PageNames.GROUPS_ROOT],
    ['/courses', PageNames.COURSES_ROOT],
    ['/classes', 'CoachClassListPage'],
  ])('preserves optional IDs in %s', (path, name) => {
    const { route } = router.resolve(path);
    expect(route.name).toBe(name);
    expect(route.redirectedFrom).toBeUndefined();
  });
});

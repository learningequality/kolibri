import { render, screen } from '@testing-library/vue';
import router from 'kolibri/router';
import { clearError, error } from 'kolibri/utils/appError';
import ContentNodeResource from 'kolibri-common/apiResources/ContentNodeResource';
import { navigate, flushNavigation } from '../../__tests__/utils/navigation';
import notFound from '../../__tests__/utils/notFound';
import pending from '../../__tests__/utils/pending';
import { LearnerCourseResource } from '../../apiResources';
import { PageNames } from '../../constants';
import CourseRootPage from '../CourseRootPage.vue';
import CourseUnitView from '../CourseUnitView/index.vue';
import CourseWelcomePage from '../CourseWelcomePage.vue';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('kolibri-common/apiResources/ContentNodeResource');
jest.mock('../../apiResources', () => ({
  LearnerCourseResource: { getResumeData: jest.fn(), retrieve: jest.fn() },
}));
jest.mock('../../composables/useContentNodeProgress');
jest.mock('../../composables/useBookmarks');
jest.mock('../CourseUnitView/useCourseContentProgressTracking');

const NEUTRAL = 'NEUTRAL';

const resumeData = {
  a: { started: true, active_test: { unit_id: 'a-unit', test_type: 'pre' } },
  b: { started: false },
};

function makeCourse(id) {
  return { id, title: `Course ${id}`, course_id: id, lesson_count: 1 };
}

describe('CourseRootPage', () => {
  let vueRouter;
  let courseResponses;
  let resumeResponses;
  let visited = [];

  beforeAll(() => {
    const view = { component: CourseUnitView, props: true };
    vueRouter = router.initRoutes([
      { name: NEUTRAL, path: '/neutral', component: { render: h => h('h1', NEUTRAL) } },
      {
        path: '/course',
        component: CourseRootPage,
        children: [
          {
            name: PageNames.COURSE_WELCOME,
            path: ':courseSessionId/welcome',
            component: CourseWelcomePage,
            props: true,
          },
          {
            name: PageNames.COURSE_CONTENT_TEST,
            path: ':courseId/u/:unitId/t/:testType',
            ...view,
          },
          {
            name: PageNames.COURSE_CONTENT__RESOURCE,
            path: ':courseId/u/:unitId/l/:lessonId/r/:resourceId',
            ...view,
          },
          {
            name: PageNames.COURSE_CONTENT__LESSON,
            path: ':courseId/u/:unitId/l/:lessonId',
            ...view,
          },
          { name: PageNames.COURSE_CONTENT__COURSE, path: ':courseId', ...view },
        ],
      },
    ]);
    router.afterEach(to => visited.push(to.path));
  });

  beforeEach(async () => {
    courseResponses = {};
    resumeResponses = {};
    LearnerCourseResource.retrieve.mockImplementation(
      id => courseResponses[id] || Promise.resolve(makeCourse(id)),
    );
    LearnerCourseResource.getResumeData.mockImplementation(
      id => resumeResponses[id] || Promise.resolve(resumeData[id]),
    );
    ContentNodeResource.list.mockImplementation(({ parent }) =>
      Promise.resolve([{ id: `${parent}-unit`, title: `Unit ${parent}` }]),
    );
    ContentNodeResource.fetchTree.mockImplementation(({ id }) =>
      Promise.resolve({ id, title: id, children: { results: [] } }),
    );
    await navigate({ name: NEUTRAL });
    clearError();
    render({ render: h => h('router-view') }, { router: vueRouter });
    visited = [];
  });

  function openCourse(courseId) {
    return navigate({ name: PageNames.COURSE_CONTENT__COURSE, params: { courseId } });
  }

  function openLesson(lessonId) {
    return navigate({
      name: PageNames.COURSE_CONTENT__LESSON,
      params: { courseId: 'a', unitId: 'a-unit', lessonId },
    });
  }

  function openWelcome(courseSessionId) {
    return navigate({ name: PageNames.COURSE_WELCOME, params: { courseSessionId } });
  }

  it('opens a second course on its own resume data', async () => {
    await openCourse('a');
    expect(router.currentRoute.path).toBe('/course/a/u/a-unit/t/pre');
    visited = [];

    await openCourse('b');

    expect(visited).toEqual(['/course/b', '/course/b/welcome']);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Course b');
  });

  it('ignores resume data of the first course that lands while the second one loads', async () => {
    const resume = pending();
    const course = pending();
    resumeResponses.a = resume.promise;
    courseResponses.b = course.promise;
    await openCourse('a');
    await openCourse('b');

    resume.resolve(resumeData.a);
    await flushNavigation();
    expect(router.currentRoute.path).toBe('/course/b');

    course.resolve(makeCourse('b'));
    await flushNavigation();
    expect(visited).toEqual(['/course/a', '/course/b', '/course/b/welcome']);
  });

  it('ignores resume data of a page that was left once its course reopens at another lesson', async () => {
    const resume = pending();
    const started = { started: true, resume_position: { unit_id: 'a-unit' } };
    ContentNodeResource.fetchTree.mockImplementation(({ id }) =>
      Promise.resolve({
        id,
        title: id,
        children: {
          results: ['l1', 'l2'].map((lessonId, index) => ({
            id: lessonId,
            title: lessonId,
            modality: 'LESSON',
            children: {
              results: [{ id: `${lessonId}-r`, parent: lessonId, title: lessonId, lft: index }],
            },
          })),
        },
      }),
    );
    resumeResponses.a = resume.promise;
    await openLesson('l1');
    await navigate({ name: NEUTRAL });
    resumeResponses.a = Promise.resolve(started);
    await openLesson('l2');
    expect(router.currentRoute.path).toBe('/course/a/u/a-unit/l/l2/r/l2-r');

    resume.resolve(started);
    await flushNavigation();

    expect(router.currentRoute.path).toBe('/course/a/u/a-unit/l/l2/r/l2-r');
  });

  it('opens the welcome page of a second course from that of the first', async () => {
    await openWelcome('a');
    await openWelcome('b');

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Course b');
  });

  it('ignores the failure of a first welcome page that lands after the second one opens', async () => {
    const course = pending();
    courseResponses.a = course.promise;
    await openWelcome('a');
    await openWelcome('b');

    course.reject(notFound());
    await flushNavigation();

    expect(error.value).toBeNull();
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Course b');
  });
});

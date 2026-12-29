import client from 'kolibri/client';
import urls from 'kolibri/urls';
import router from 'kolibri/router';
import { clearError, error, handleError } from 'kolibri/utils/appError';
import { pageLoading } from 'kolibri-common/composables/usePageLoading';
import { flushNavigation, navigate } from '../../__tests__/utils/navigation';
import pending from '../../__tests__/utils/pending';
import { inClasses } from '../../composables/useCoreLearn';
import { ClassesPageNames } from '../../constants';
import store from '../../store';
import classesRoutes from '../classesRoutes';

jest.mock('kolibri/client');
jest.mock('kolibri/urls');
jest.mock('../../views/ExamPage/index.vue', () => ({ render: () => null }));
jest.mock('../../views/CourseRootPage.vue', () => ({ render: () => null }));
jest.mock('../../views/CourseUnitView/index.vue', () => ({ render: () => null }));
jest.mock('../../views/CourseWelcomePage', () => ({ render: () => null }));
jest.mock('../../views/LearnExamReportViewer', () => ({ render: () => null }));
jest.mock('../../views/classes/AllClassesPage', () => ({ render: () => null }));
jest.mock('../../views/classes/ClassAssignmentsPage', () => ({ render: () => null }));
jest.mock('../../views/classes/LessonPlaylistPage', () => ({ render: () => null }));

const NEUTRAL = 'NEUTRAL';
const LESSON = { id: 'lesson-1', title: 'Fractions', resources: [{ contentnode_id: 'node-1' }] };
const EXAM = {
  id: 'exam-1',
  title: 'Quiz',
  data_model_version: 3,
  question_count: 1,
  question_sources: [{ questions: [{ exercise_id: 'exercise-1', question_id: 'question-1' }] }],
};

const pages = [
  [ClassesPageNames.ALL_CLASSES, {}, 'learnerclassroom_list', []],
  [
    ClassesPageNames.CLASS_ASSIGNMENTS,
    { classId: 'class-1' },
    'learnerclassroom_detail',
    { id: 'class-1', lessons: [] },
  ],
  [
    ClassesPageNames.LESSON_PLAYLIST,
    { classId: 'class-1', lessonId: LESSON.id },
    'learnerlesson_detail',
    LESSON,
  ],
];

describe('class routes', () => {
  beforeAll(() => {
    inClasses.value = true;
    router.initRoutes([{ name: NEUTRAL, path: '/neutral' }, ...classesRoutes]);
  });

  beforeEach(async () => {
    urls.__echoUrls();
    await navigate({ name: NEUTRAL });
    store.commit('SET_PAGE_NAME', NEUTRAL);
    store.commit('lessonPlaylist/SET_CURRENT_LESSON', {});
  });

  afterEach(() => {
    client.__reset();
    clearError();
  });

  describe.each(pages)('%s', (name, params, urlName, data) => {
    let request;

    beforeEach(async () => {
      request = pending();
      client.mockImplementation(({ url }) =>
        url.includes(urlName) ? request.promise : Promise.resolve({ data: [] }),
      );
      await navigate({ name, params });
    });

    it('finishes loading when its request succeeds', async () => {
      expect(pageLoading.value).toBe(true);
      request.resolve({ data });
      await flushNavigation();
      expect(store.state.pageName).toBe(name);
      expect(pageLoading.value).toBe(false);
    });

    it('reports a failed request', async () => {
      request.reject('failed');
      await flushNavigation();
      expect(error.value).toBe('failed');
      expect(pageLoading.value).toBe(false);
    });

    it('leaves the next page alone when its request fails after it is left', async () => {
      await navigate({ name: NEUTRAL });
      request.reject('failed');
      await flushNavigation();
      expect(error.value).toBeNull();
      expect(pageLoading.value).toBe(true);
    });

    it('leaves the next page alone when its request succeeds after it is left', async () => {
      await navigate({ name: NEUTRAL });
      request.resolve({ data });
      await flushNavigation();
      expect(store.state.pageName).toBe(NEUTRAL);
      expect(pageLoading.value).toBe(true);
    });
  });

  it('keeps the next page loading when the lesson resources arrive after it is left', async () => {
    const contentNodes = pending();
    client.mockImplementation(({ url }) => {
      if (url.includes('learnerlesson_detail')) {
        return Promise.resolve({ data: LESSON });
      }
      return url.includes('contentnode_') ? contentNodes.promise : Promise.resolve({ data: [] });
    });
    await navigate({
      name: ClassesPageNames.LESSON_PLAYLIST,
      params: { classId: 'class-1', lessonId: LESSON.id },
    });
    expect(store.state.lessonPlaylist.currentLesson.title).toBe(LESSON.title);
    await navigate({ name: NEUTRAL });
    contentNodes.resolve({ data: [] });
    await flushNavigation();
    expect(pageLoading.value).toBe(true);
  });

  describe('the quiz report', () => {
    const params = {
      classId: 'class-1',
      examId: 'exam-1',
      tryIndex: '0',
      questionNumber: '0',
      questionInteraction: '0',
    };
    let request;

    beforeEach(async () => {
      request = pending();
      client.mockImplementation(({ url }) =>
        url.includes('exam_detail') ? request.promise : Promise.resolve({ data: [] }),
      );
      await navigate({ name: ClassesPageNames.EXAM_REPORT_VIEWER, params });
      expect(pageLoading.value).toBe(true);
    });

    afterEach(() => {
      store.commit('examReportViewer/RESET_STATE');
    });

    it('goes to the class when its request fails', async () => {
      request.reject('failed');
      await flushNavigation();
      expect(router.currentRoute.name).toBe(ClassesPageNames.CLASS_ASSIGNMENTS);
      expect(router.currentRoute.params.classId).toBe(params.classId);
    });

    it('shows when its request succeeds', async () => {
      request.resolve({ data: EXAM });
      await flushNavigation();
      expect(store.state.examReportViewer.exam.id).toBe(EXAM.id);
      expect(pageLoading.value).toBe(false);
    });

    it('leaves the next page alone when its request fails after it is left', async () => {
      await navigate({ name: NEUTRAL });
      request.reject('failed');
      await flushNavigation();
      expect(router.currentRoute.name).toBe(NEUTRAL);
      expect(pageLoading.value).toBe(true);
    });

    it('leaves the next page alone when its request succeeds after it is left', async () => {
      await navigate({ name: NEUTRAL });
      handleError('next page failed');
      request.resolve({ data: EXAM });
      await flushNavigation();
      expect(store.state.examReportViewer.exam.id).toBeUndefined();
      expect(error.value).toBe('next page failed');
      expect(pageLoading.value).toBe(true);
    });
  });
});

import { render, screen } from '@testing-library/vue';
import '@testing-library/jest-dom';
import VueRouter from 'vue-router';
import useUser, { useUserMock } from 'kolibri/composables/useUser'; // eslint-disable-line import-x/named
import { emulatePrintMedia } from 'testUtils'; // eslint-disable-line
import { coachStrings } from '../../../common/commonCoachStrings';
import { learnerProgressTranslators } from '../../../common/status/statusStrings';
import { STATUSES } from '../../../../modules/classSummary/constants';
import makeStore from '../../../../__tests__/utils/makeStore';
import store from '../../../../store';
import GroupLessonExerciseLearnersPage from '../GroupLessonExerciseLearnersPage.vue';

jest.mock('kolibri-common/composables/usePageLoading');
jest.mock('kolibri/composables/useUser');
jest.mock('../../../../composables/fetchClassSyncStatus', () => ({
  fetchClassSyncStatus: jest.fn(() => Promise.resolve([])),
}));
jest.mock('kolibri/urls');
jest.mock('kolibri/router', () => ({
  getRoute: jest.fn((name, params, query) => ({ name, params, query })),
  getReactiveRoute: jest.fn(() => ({ params: {} })),
}));

const CLASS_ID = 'class-id';
const CLASS_NAME = 'Class A';
const GROUP_ID = 'group-id';
const LESSON_ID = 'lesson-id';
const EXERCISE_ID = 'exercise-id';

const LEARNER_1 = { id: 'learner-1', name: 'Learner One' };
const LEARNER_2 = { id: 'learner-2', name: 'Learner Two' };

const ROUTE_NAME = 'GROUP_LESSON_EXERCISE_LEARNERS_REPORT';

const routes = [
  {
    path: '/class/:classId/groups/:groupId/lessons/:lessonId/exercises/:exerciseId',
    name: ROUTE_NAME,
  },
  {
    path: '/class/:classId/groups/:groupId/lessons/:lessonId',
    name: 'GROUP_LESSON_SUMMARY',
  },
  {
    path: '/class/:classId/groups/:groupId/lessons/:lessonId/exercises/:exerciseId/learners',
    name: 'GROUP_LESSON_EXERCISE_LEARNER_REPORT',
  },
  {
    path: '/class/:classId/groups/:groupId/lessons/:lessonId/exercises/:exerciseId/questions',
    name: 'GROUP_LESSON_EXERCISE_QUESTIONS_REPORT',
  },
  {
    path: '/class/:classId/groups/:groupId/lessons/:lessonId/exercises/:exerciseId/learners/:learnerId',
    name: 'LESSON_EXERCISE_LEARNER_PAGE_ROOT',
  },
];

function renderComponent() {
  store.replaceState(makeStore().state);
  store.state.classSummary = {
    ...store.state.classSummary,
    id: CLASS_ID,
    name: CLASS_NAME,
    groupMap: {
      [GROUP_ID]: {
        id: GROUP_ID,
        name: 'Group One',
        member_ids: [LEARNER_1.id, LEARNER_2.id],
      },
    },
    lessonMap: {
      [LESSON_ID]: {
        id: LESSON_ID,
        title: 'Lesson One',
        groups: [GROUP_ID],
        assignments: [GROUP_ID],
        learner_ids: [],
      },
    },
    learnerMap: {
      [LEARNER_1.id]: LEARNER_1,
      [LEARNER_2.id]: LEARNER_2,
    },
    contentMap: {
      [EXERCISE_ID]: {
        title: 'Exercise One',
      },
    },
    contentLearnerStatusMap: {
      [EXERCISE_ID]: {
        [LEARNER_1.id]: {
          learner_id: LEARNER_1.id,
          content_id: EXERCISE_ID,
          status: STATUSES.completed,
          last_activity: new Date('2026-01-01T10:00:00Z'),
          time_spent: 120,
        },
        [LEARNER_2.id]: {
          learner_id: LEARNER_2.id,
          content_id: EXERCISE_ID,
          status: STATUSES.started,
          last_activity: new Date('2026-01-01T11:00:00Z'),
          time_spent: 60,
        },
      },
    },
  };
  store.state.resourceDetail.resource = {
    id: EXERCISE_ID,
    title: 'Exercise One',
    learning_activities: [],
    assessmentmetadata: {
      number_of_assessments: 5,
    },
  };

  const router = new VueRouter({
    routes: routes.map(route => ({ ...route })),
  });
  router.push({
    name: ROUTE_NAME,
    params: {
      classId: CLASS_ID,
      groupId: GROUP_ID,
      lessonId: LESSON_ID,
      exerciseId: EXERCISE_ID,
    },
  });

  return render(GroupLessonExerciseLearnersPage, {
    store,
    router,
  });
}

describe('GroupLessonExerciseLearnersPage', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    useUser.mockImplementation(() => useUserMock({ isCoach: true }));
  });

  describe('on screen', () => {
    it('shows the print and export buttons', () => {
      renderComponent();
      expect(
        screen.getByRole('button', { name: coachStrings.printReportAction$() }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole('button', { name: coachStrings.exportCSVAction$() }),
      ).toBeInTheDocument();
    });
  });

  describe('when printing', () => {
    emulatePrintMedia(beforeEach, afterEach);

    it('shows the status summary and hides the print and export buttons', () => {
      renderComponent();
      expect(
        screen.getByText(
          learnerProgressTranslators.completed.$tr('ratioShort', { count: 1, total: 2 }),
        ),
      ).toBeVisible();
      expect(
        screen.queryByRole('button', { name: coachStrings.printReportAction$() }),
      ).not.toBeInTheDocument();
      expect(
        screen.queryByRole('button', { name: coachStrings.exportCSVAction$() }),
      ).not.toBeInTheDocument();
    });
  });
});
